#!/usr/bin/env python3
"""Hilfsdienst auf dem Server (nicht im Container): Festplatten, Container, Ausschalten.

Läuft als root über systemd (siehe install.sh) und nimmt über einen Unix-Socket nur die
unten festgelegten Aktionen an. Braucht nur die Python-Standardbibliothek.
Eine Anfrage und eine Antwort sind je eine Zeile JSON.
"""
import json
import os
import re
import socketserver
import subprocess
import threading
from pathlib import Path
from typing import Any

SOCKET_PATH = Path(os.environ.get("AGENT_SOCKET", "/run/homeserver-agent/agent.sock"))
# Gruppe, die den Socket benutzen darf (compose.yaml: group_add des Dienstes "app")
SOCKET_GROUP = int(os.environ.get("AGENT_GROUP", "970"))
STATE_FILE = Path(os.environ.get("AGENT_STATE", "/var/lib/homeserver-agent/stopped.json"))
# Als dieser Benutzer wird die homeserver-App gebaut
COMPOSE_USER = os.environ.get("COMPOSE_USER", "serveradmin")
COMPOSE_FILE = os.environ.get("COMPOSE_FILE", "/home/serveradmin/docker/homeserver/compose.yaml")
# Nur Platten, die hier (oder gar nicht) eingebunden sind, dürfen bedient werden
MOUNT_ROOTS = ("/mnt/", "/media/")
NO_FILESYSTEM = {None, "swap", "LVM2_member", "crypto_LUKS", "linux_raid_member", "zfs_member"}

lock = threading.Lock()
startup = {"running": False, "message": ""}


class AgentError(Exception):
    """Fehler mit einer Meldung für die Webseite."""


def run(*command: str, check: bool = True, timeout: int = 120) -> str:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode != 0:
        lines = (result.stderr or result.stdout).strip().splitlines()
        raise AgentError(f"{command[0]}: {lines[-1] if lines else 'fehlgeschlagen'}")
    return result.stdout


def walk(node: dict[str, Any]):
    yield node
    for child in node.get("children") or []:
        yield from walk(child)


def mounts_of(node: dict[str, Any]) -> list[str]:
    return [point for point in node.get("mountpoints") or [] if point]


def volumes() -> list[dict[str, Any]]:
    """Alle Dateisysteme auf Platten, die nicht zum System gehören."""
    tree = json.loads(run("lsblk", "--json", "--bytes", "--output",
                          "NAME,PATH,TYPE,UUID,LABEL,FSTYPE,SIZE,MOUNTPOINTS"))
    result = []
    for disk in tree["blockdevices"]:
        if disk["type"] != "disk":
            continue
        nodes = list(walk(disk))
        # Ist irgendetwas davon außerhalb von /mnt und /media eingebunden, ist es die Systemplatte
        if any(not point.startswith(MOUNT_ROOTS) for node in nodes for point in mounts_of(node)):
            continue
        for node in nodes:
            if node.get("uuid") and node.get("fstype") not in NO_FILESYSTEM:
                points = mounts_of(node)
                result.append({"uuid": node["uuid"], "path": node["path"], "fstype": node["fstype"],
                               "label": node.get("label") or "", "size": int(node.get("size") or 0),
                               "mountpoint": points[0] if points else None})
    return result


def find_volume(uuid: Any) -> dict[str, Any]:
    for volume in volumes():
        if volume["uuid"] == uuid:
            return volume
    raise AgentError("Diese Festplatte gibt es nicht (mehr).")


def fstab_target(uuid: str) -> str | None:
    out = run("findmnt", "--fstab", "--noheadings", "--output", "TARGET", "--source", f"UUID={uuid}", check=False)
    return out.strip() or None


def containers(*filters: str) -> list[dict[str, Any]]:
    ids = run("docker", "ps", "--all", "--quiet", *filters).split()
    return json.loads(run("docker", "inspect", *ids)) if ids else []


def uses(container: dict[str, Any], mountpoint: str) -> bool:
    """Bindet der Container die Platte ein, direkt oder über den ganzen Ordner /mnt bzw. /media?"""
    for mount in container.get("Mounts") or []:
        source = mount.get("Source", "")
        if source == mountpoint or source.startswith(mountpoint + "/"):
            return True
        if source.startswith(("/mnt", "/media")) and mountpoint.startswith(source.rstrip("/") + "/"):
            return True
    return False


def name_of(container: dict[str, Any]) -> str:
    return container["Name"].lstrip("/")


def load_state() -> dict[str, list[str]]:
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(state: dict[str, list[str]]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state))


def busy(mountpoints: list[str]) -> list[str]:
    """Was gerade läuft und beim Auswerfen abbrechen würde."""
    found = []
    for point in mountpoints:
        work = Path(point) / "youtube_arbeit"
        if work.is_dir() and any(work.iterdir()):
            found.append("Ein YouTube-Download läuft (oder wurde abgebrochen).")
            break
    if mountpoints and run("pgrep", "-x", "makemkvcon", check=False).strip():
        found.append("MakeMKV liest gerade eine Disc.")
    return found


def eject_volume(volume: dict[str, Any]) -> None:
    """Stoppt die Container der Platte, merkt sie sich und hängt die Platte aus."""
    point = volume["mountpoint"]
    names = [name_of(c) for c in containers() if c["State"]["Running"] and uses(c, point)]
    if names:
        run("docker", "stop", *names)
    try:
        run("sync")
        run("umount", point)
    except AgentError:
        if names:
            run("docker", "start", *names, check=False)
        raise AgentError(f"{point} wird noch benutzt und bleibt eingebunden.")
    state = load_state()
    state[volume["uuid"]] = sorted(set(state.get(volume["uuid"], []) + names))
    save_state(state)


def mount_volume(volume: dict[str, Any]) -> None:
    point = volume["mountpoint"]
    if point is None:
        point = fstab_target(volume["uuid"])
        if point:
            run("mount", point)
        else:
            # Neue Platte ohne Eintrag in /etc/fstab: unter /mnt/<Name> einbinden, nie formatieren
            name = re.sub(r"[^A-Za-z0-9_-]", "_", volume["label"]) or volume["uuid"]
            point = f"/mnt/{name}"
            if os.path.ismount(point):
                point = f"/mnt/{name}-{volume['uuid'][:8]}"
            os.makedirs(point, exist_ok=True)
            options = "uid=1000,gid=1000,umask=022" if volume["fstype"] in ("exfat", "vfat", "ntfs") else "defaults"
            run("mount", "-o", options, volume["path"], point)
    restore(volume["uuid"], point, restart_running=volume["mountpoint"] is None)


def restore(uuid: str, point: str, restart_running: bool) -> None:
    """Startet die gemerkten Container und startet laufende neu, damit sie die Platte sehen."""
    existing = {name_of(c): c for c in containers()}
    state = load_state()
    remembered = [name for name in state.pop(uuid, []) if name in existing]
    running = [name for name, c in existing.items() if c["State"]["Running"] and uses(c, point)]
    if running and restart_running:
        run("docker", "restart", *running)
    if remembered:
        run("docker", "start", *remembered)
    save_state(state)


def shutdown(force: bool) -> dict[str, Any]:
    mounted = [v for v in volumes() if v["mountpoint"]]
    running = busy([v["mountpoint"] for v in mounted])
    if running and not force:
        return {"busy": running}
    for volume in mounted:
        eject_volume(volume)
    # Kurz warten, damit die Webseite die Antwort noch bekommt
    threading.Timer(3, run, ("systemctl", "poweroff")).start()
    return {"ok": True}


def start_everything() -> None:
    """Bindet alle Platten ein, startet gestoppte Container und baut die homeserver-App."""
    problems = []
    try:
        for volume in volumes():
            remembered = volume["uuid"] in load_state()
            if remembered or (not volume["mountpoint"] and fstab_target(volume["uuid"])):
                startup["message"] = f"Binde {volume['label'] or volume['path']} ein"
                try:
                    mount_volume(volume)
                except AgentError as error:
                    problems.append(str(error))
        startup["message"] = "Starte Container"
        waiting = {name for names in load_state().values() for name in names}
        for container in containers("--filter", "status=exited", "--filter", "status=created"):
            policy = container["HostConfig"]["RestartPolicy"]["Name"]
            if policy in ("always", "unless-stopped") and name_of(container) not in waiting:
                try:
                    run("docker", "start", name_of(container))
                except AgentError as error:
                    problems.append(f"{name_of(container)}: {error}")
        startup["message"] = "Baue die homeserver-App (kann einige Minuten dauern)"
        run("runuser", "-u", COMPOSE_USER, "--", "docker", "compose", "-f", COMPOSE_FILE, "up", "-d", "--build",
            timeout=1800)
    except (AgentError, subprocess.TimeoutExpired, OSError, ValueError) as error:
        problems.append(str(error))
    startup.update(running=False, message="Fertig" if not problems else "Fertig mit Fehlern: " + "; ".join(problems))


def handle(request: dict[str, Any]) -> dict[str, Any]:
    action, force = request.get("action"), request.get("force") is True
    if action == "status":
        return dict(startup)
    if action == "list":
        return {"volumes": volumes()}
    if not lock.acquire(blocking=False):
        raise AgentError("Es läuft schon eine andere Aktion.")
    try:
        if startup["running"]:
            raise AgentError("Der Server fährt gerade hoch.")
        if action == "mount":
            mount_volume(find_volume(request.get("uuid")))
        elif action == "eject":
            volume = find_volume(request.get("uuid"))
            if not volume["mountpoint"]:
                raise AgentError("Die Festplatte ist nicht eingebunden.")
            running = busy([volume["mountpoint"]])
            if running and not force:
                return {"busy": running}
            eject_volume(volume)
        elif action == "shutdown":
            return shutdown(force)
        elif action == "startup":
            startup.update(running=True, message="Startet")
            threading.Thread(target=start_everything, daemon=True).start()
        else:
            raise AgentError("Unbekannte Aktion")
        return {"ok": True}
    finally:
        lock.release()


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            answer = handle(json.loads(self.rfile.readline(4096)))
        except AgentError as error:
            answer = {"error": str(error)}
        except Exception as error:  # der Dienst soll weiterlaufen
            print(f"Fehler: {error!r}", flush=True)
            answer = {"error": "Unerwarteter Fehler, siehe: journalctl -u homeserver-agent"}
        self.wfile.write(json.dumps(answer).encode() + b"\n")


def restore_after_boot() -> None:
    """Nach dem Start: Container von schon eingebundenen Platten wieder anwerfen."""
    for volume in volumes():
        if volume["mountpoint"] and volume["uuid"] in load_state():
            restore(volume["uuid"], volume["mountpoint"], restart_running=False)


def main() -> None:
    SOCKET_PATH.parent.mkdir(parents=True, exist_ok=True)
    SOCKET_PATH.unlink(missing_ok=True)
    with socketserver.ThreadingUnixStreamServer(str(SOCKET_PATH), Handler) as server:
        os.chown(SOCKET_PATH, -1, SOCKET_GROUP)
        os.chmod(SOCKET_PATH, 0o660)
        try:
            restore_after_boot()
        except (AgentError, subprocess.TimeoutExpired, OSError, ValueError) as error:
            print(f"Container nicht wiederhergestellt: {error}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()

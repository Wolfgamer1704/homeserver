"""Tests of the helper on the server (with faked system commands) and of its web routes."""
import json
import socketserver
import threading

import pytest

from agent import homeserver_agent as agent
from python import config, permissions, system_control
from python.login import app

LSBLK = {"blockdevices": [
    {"name": "sda", "type": "disk", "path": "/dev/sda", "children": [
        {"name": "sda2", "type": "part", "path": "/dev/sda2", "uuid": "boot", "fstype": "ext4", "mountpoints": ["/boot"]},
        {"name": "sda3", "type": "part", "path": "/dev/sda3", "uuid": "pv", "fstype": "LVM2_member", "children": [
            {"name": "root", "type": "lvm", "path": "/dev/mapper/root", "uuid": "root", "fstype": "ext4",
             "mountpoints": ["/"]}]}]},
    {"name": "sdb", "type": "disk", "path": "/dev/sdb", "children": [
        {"name": "sdb1", "type": "part", "path": "/dev/sdb1", "uuid": "0139-8D25", "fstype": "exfat",
         "label": "Seagate", "size": 4000000000000, "mountpoints": ["/mnt/daten"]}]},
    {"name": "sdc", "type": "disk", "path": "/dev/sdc", "uuid": "NEW1", "fstype": "ntfs", "label": "../x y",
     "size": 1000, "mountpoints": [None]},
    {"name": "sr0", "type": "rom", "path": "/dev/sr0", "uuid": "dvd", "fstype": "udf", "mountpoints": [None]},
]}


def container(name, running, source="/mnt/daten/filme", policy="unless-stopped"):
    return {"Name": f"/{name}", "State": {"Running": running}, "Mounts": [{"Source": source}],
            "HostConfig": {"RestartPolicy": {"Name": policy}}}


@pytest.fixture
def server(work_dir, monkeypatch):
    """Records every command; `state` holds the containers and failing commands."""
    state = {"calls": [], "containers": [container("jellyfin", True), container("db", True, "/var/lib/x")],
             "fail": set(), "makemkv": False}

    def run(*command, check=True, timeout=120):
        state["calls"].append(command)
        if command[0] in state["fail"]:
            raise agent.AgentError("kaputt")
        if command[0] == "lsblk":
            return json.dumps(LSBLK)
        if command[0] == "pgrep":
            return "42\n" if state["makemkv"] else ""
        if command[:2] == ("docker", "ps"):
            wanted = "--filter" in command
            return " ".join(c["Name"] for c in state["containers"] if not (wanted and c["State"]["Running"]))
        if command[:2] == ("docker", "inspect"):
            return json.dumps([c for c in state["containers"] if c["Name"] in command])
        return ""

    class NoTimer:
        def __init__(self, delay, function, args):
            state["timer"] = args

        def start(self):
            pass

    monkeypatch.setattr(agent, "run", run)
    monkeypatch.setattr(agent, "STATE_FILE", work_dir / "stopped.json")
    monkeypatch.setattr(agent.threading, "Timer", NoTimer)
    return state


def commands(server, *first):
    return [c for c in server["calls"] if c[: len(first)] == first]


def test_system_disk_and_dvd_are_never_listed(server):
    assert [v["uuid"] for v in agent.volumes()] == ["0139-8D25", "NEW1"]
    with pytest.raises(agent.AgentError):
        agent.handle({"action": "eject", "uuid": "root"})
    assert not commands(server, "umount")


def test_eject_stops_only_containers_of_the_disk(server):
    assert agent.handle({"action": "eject", "uuid": "0139-8D25"}) == {"ok": True}
    assert commands(server, "docker", "stop") == [("docker", "stop", "jellyfin")]
    assert commands(server, "umount") == [("umount", "/mnt/daten")]
    assert agent.load_state() == {"0139-8D25": ["jellyfin"]}


def test_failed_unmount_starts_the_containers_again(server):
    server["fail"] = {"umount"}
    with pytest.raises(agent.AgentError, match="bleibt eingebunden"):
        agent.handle({"action": "eject", "uuid": "0139-8D25"})
    assert commands(server, "docker", "start") == [("docker", "start", "jellyfin")]


def test_running_rip_asks_first(server):
    server["makemkv"] = True
    for request in ({"action": "eject", "uuid": "0139-8D25"}, {"action": "shutdown"}):
        assert "MakeMKV" in agent.handle(request)["busy"][0]
    assert not commands(server, "umount") and "timer" not in server
    assert agent.handle({"action": "shutdown", "force": True}) == {"ok": True}
    assert server["timer"] == ("systemctl", "poweroff")


def test_failed_eject_never_powers_off(server):
    server["fail"] = {"umount"}
    with pytest.raises(agent.AgentError):
        agent.handle({"action": "shutdown"})
    assert "timer" not in server


def test_new_disk_is_mounted_below_mnt(server, monkeypatch):
    made = []
    monkeypatch.setattr(agent.os, "makedirs", lambda path, exist_ok: made.append(path))
    agent.handle({"action": "mount", "uuid": "NEW1"})
    assert made == ["/mnt/___x_y"]
    assert commands(server, "mount") == [("mount", "-o", "uid=1000,gid=1000,umask=022", "/dev/sdc", "/mnt/___x_y")]


def test_startup_starts_stopped_containers_and_builds(server):
    server["containers"] = [container("alt", False, "/srv"), container("einmal", False, "/srv", "no")]
    agent.start_everything()
    assert commands(server, "docker", "start") == [("docker", "start", "alt")]
    assert not commands(server, "docker", "restart")
    assert commands(server, "runuser")[0][-3:] == ("up", "-d", "--build")
    assert agent.startup == {"running": False, "message": "Fertig"}


@pytest.fixture
def web(monkeypatch):
    sent = []
    monkeypatch.setattr(permissions, "allowed_services",
                        lambda name: set(permissions.SERVICES) if name == "Nico" else {"disks"})
    monkeypatch.setattr(system_control, "allowed_services", permissions.allowed_services)
    monkeypatch.setattr(system_control, "ask_agent", lambda request: sent.append(request) or {"ok": True})

    def client(name):
        test_client = app.test_client()
        with test_client.session_transaction() as session:
            session["username"] = name
        return test_client

    return client, sent


def test_routes_check_login_right_and_json(web):
    client, sent = web
    assert app.test_client().post("/api/system/shutdown", json={}).status_code == 401
    assert client("anna").post("/api/system/shutdown", json={}).status_code == 403
    assert client("anna").post("/api/system/startup", json={}).status_code == 403
    assert client("Nico").post("/api/system/shutdown", data="x").status_code == 400
    assert sent == []
    assert client("anna").post("/api/system/disks/eject", json={"uuid": "u", "action": "shutdown"}).status_code == 200
    assert sent == [{"action": "eject", "uuid": "u", "force": False}]


def test_socket_round_trip_and_missing_agent(server, work_dir, monkeypatch):
    monkeypatch.chdir(work_dir)  # Unix socket paths must be short
    monkeypatch.setattr(config, "AGENT_SOCKET", "a.sock")
    with pytest.raises(system_control.AgentUnavailable):
        system_control.ask_agent({"action": "list"})
    with socketserver.ThreadingUnixStreamServer("a.sock", agent.Handler) as running:
        threading.Thread(target=running.serve_forever, daemon=True).start()
        assert system_control.ask_agent({"action": "list"})["volumes"][0]["label"] == "Seagate"
        assert "error" in system_control.ask_agent({"action": "format"})
        running.shutdown()


@pytest.mark.parametrize("source, expected", [("/mnt/daten", True), ("/mnt/daten/filme", True), ("/mnt", True),
                                              ("/mnt/daten2", False), ("/var/lib/x", False)])
def test_which_containers_hold_the_disk(source, expected):
    assert agent.uses(container("x", True, source), "/mnt/daten") is expected

"""Lädt YouTube-Videos mit yt-dlp als MKV in die Jellyfin-Ordner filme und serien."""
import os
import queue
import re
import shutil
import threading
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yt_dlp

# /mnt/daten im Container (siehe compose.yaml, Dienst "downloader")
MEDIA_DIR = Path(os.environ.get("MEDIA_DIR", "/media"))
# Halbfertige Dateien liegen auf der Platte, aber außerhalb der Jellyfin-Bibliotheken
WORK_NAME = "youtube_arbeit"
# Cookies eines volljährigen YouTube-Kontos, nur für Admins (siehe README). Nie ins Git-Repo!
COOKIES_FILE = Path(os.environ.get("COOKIES_FILE", "/cookies/cookies.txt"))
AGE_ERROR = re.compile(r"confirm your age|age[- ]restricted|inappropriate for some users", re.IGNORECASE)
MAX_PLAYLIST = 200
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
EPISODE = re.compile(r"S(\d+)E(\d+)(?:-E?(\d+))?", re.IGNORECASE)
SEASON_FOLDER = re.compile(r"(?:season|staffel)\s*0*(\d+)$", re.IGNORECASE)
LANGUAGE_CODE = re.compile(r"^[A-Za-z0-9-]{1,20}$")


class DownloadError(Exception):
    """Fehler mit einer Meldung, die der Benutzer sehen darf."""


def check_url(url: Any) -> str:
    """Nur YouTube-Adressen, damit der Server nicht beliebige Adressen abruft."""
    if isinstance(url, str):
        parsed = urlparse(url.strip())
        if parsed.scheme in ("http", "https") and parsed.hostname in YOUTUBE_HOSTS:
            return url.strip()
    raise DownloadError("Bitte einen YouTube-Link eingeben.")


def check_name(name: Any) -> str:
    """Ordnername ohne Zeichen, die exFAT nicht erlaubt."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name if isinstance(name, str) else "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned or len(cleaned) > 100:
        raise DownloadError("Bitte einen Namen mit 1 bis 100 Zeichen eingeben.")
    return cleaned


def library(kind: str) -> Path:
    folder = MEDIA_DIR / ("serien" if kind == "serie" else "filme")
    if not folder.is_dir():
        raise DownloadError("Die Festplatte ist nicht eingebunden.")
    return folder


def season_folder(series: Path, season: int) -> Path:
    """Vorhandener Staffelordner ("Season 01" oder "Staffel 1"), sonst "Season NN"."""
    if series.is_dir():
        for child in series.iterdir():
            match = SEASON_FOLDER.match(child.name)
            if child.is_dir() and match and int(match.group(1)) == season:
                return child
    return series / f"Season {season:02d}"


def used_episodes(series: Path, season: int) -> set[int]:
    used: set[int] = set()
    folder = season_folder(series, season)
    if folder.is_dir():
        for file in folder.iterdir():
            match = EPISODE.search(file.name)
            if match and int(match.group(1)) == season:
                first = int(match.group(2))
                used.update(range(first, int(match.group(3) or first) + 1))
    return used


def list_series() -> list[dict[str, Any]]:
    """Alle Serienordner mit ihren Staffeln und der jeweils nächsten freien Folge."""
    result = []
    for series in sorted(library("serie").iterdir(), key=lambda p: p.name.lower()):
        if not series.is_dir() or series.name.startswith("."):
            continue
        seasons = {int(m.group(1)) for c in series.iterdir() if c.is_dir() and (m := SEASON_FOLDER.match(c.name))}
        result.append({
            "name": series.name,
            "seasons": [{"number": n, "next_episode": max(used_episodes(series, n), default=0) + 1}
                        for n in sorted(seasons)],
        })
    return result


def run_ydl(url: str, options: dict[str, Any], download: bool) -> dict[str, Any]:
    """Einziger Zugriff auf yt-dlp (die Tests ersetzen ihn)."""
    base = {"quiet": True, "no_warnings": True, "noprogress": True, "cachedir": False}
    with yt_dlp.YoutubeDL({**base, **options}) as ydl:
        return ydl.extract_info(url, download=download)


def fetch(url: str, options: dict[str, Any], download: bool, cookies: bool) -> dict[str, Any]:
    """Erst ohne Konto. Nur bei einer Alterssperre und mit cookies=True ein zweiter Versuch mit Cookies.

    So wird das Konto so selten wie möglich benutzt.
    """
    try:
        return run_ydl(url, options, download)
    except yt_dlp.utils.DownloadError as error:
        if not (cookies and AGE_ERROR.search(str(error)) and COOKIES_FILE.is_file()):
            raise
    # yt-dlp schreibt in die Cookie-Datei zurück, deshalb bekommt es eine eigene Kopie
    copy = Path.home() / f".cookies-{uuid.uuid4().hex}.txt"
    original = None
    try:
        copy.touch(mode=0o600)
        original = COOKIES_FILE.read_bytes()
        copy.write_bytes(original)
        return run_ydl(url, {**options, "cookiefile": str(copy)}, download)
    finally:
        if original is not None:
            save_cookies(copy, original)
        copy.unlink(missing_ok=True)


cookies_lock = threading.Lock()


def save_cookies(updated: Path, original: bytes) -> None:
    """Übernimmt von YouTube erneuerte Cookies in die Cookie-Datei.

    Nicht, wenn die Anmeldung darin fehlt oder die Datei inzwischen geändert wurde
    (neuer Export oder ein anderer Download war schneller).
    """
    try:
        content = updated.read_bytes()
        with cookies_lock:
            if content == original or b"LOGIN_INFO" not in content or COOKIES_FILE.read_bytes() != original:
                return
            write_cookie_file(content)
    except OSError as error:
        # Der Download soll deshalb nicht fehlschlagen
        print(f"Cookies konnten nicht gespeichert werden: {error}")


def write_cookie_file(content: bytes) -> None:
    """Erst daneben schreiben, dann ersetzen: so bleibt nie eine halbe Datei zurück."""
    new = COOKIES_FILE.with_name(COOKIES_FILE.name + ".neu")
    new.touch(mode=0o600)
    new.write_bytes(content)
    new.replace(COOKIES_FILE)


def youtube_lines(text: str) -> list[str]:
    """Die Cookie-Zeilen von youtube.com aus einer Datei im Netscape-Format."""
    lines = []
    for line in text.splitlines():
        fields = line.split("\t")
        domain = fields[0].removeprefix("#HttpOnly_").lstrip(".")
        if len(fields) == 7 and (domain == "youtube.com" or domain.endswith(".youtube.com")):
            lines.append(line)
    return lines


def install_cookies(text: Any) -> None:
    """Prüft eine hochgeladene cookies.txt und richtet sie ein. Cookies anderer Seiten werden verworfen."""
    lines = youtube_lines(text) if isinstance(text, str) else []
    if not any(line.split("\t")[5] == "LOGIN_INFO" for line in lines):
        raise DownloadError("Das ist keine cookies.txt (Netscape-Format) mit einer YouTube-Anmeldung.")
    content = "\n".join(["# Netscape HTTP Cookie File", *lines, ""]).encode()
    try:
        with cookies_lock:
            write_cookie_file(content)
    except OSError:
        raise DownloadError("Die Datei konnte nicht gespeichert werden. Gehört der Cookie-Ordner dem Benutzer 1000?")


def cookies_saved_at() -> int | None:
    """Zeitpunkt der letzten Änderung (Unix-Zeit), None ohne Cookie-Datei."""
    return int(COOKIES_FILE.stat().st_mtime) if COOKIES_FILE.is_file() else None


def playlist_entries(url: str, cookies: bool = False) -> tuple[str, list[dict[str, str]]]:
    info = fetch(url, {"extract_flat": "in_playlist", "noplaylist": False}, False, cookies)
    entries = [{"url": e.get("url") or e.get("webpage_url"), "title": e.get("title") or "Video"}
               for e in info.get("entries") or [] if e]
    if not entries:
        raise DownloadError("In diesem Link wurde keine Playlist gefunden.")
    if len(entries) > MAX_PLAYLIST:
        raise DownloadError(f"Höchstens {MAX_PLAYLIST} Videos auf einmal.")
    return info.get("title") or "Playlist", entries


def audio_languages(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Sprachen der reinen Tonspuren; die Originalsprache steht vorne."""
    found: dict[str, bool] = {}
    for fmt in info.get("formats") or []:
        code = fmt.get("language")
        if code and fmt.get("vcodec") == "none" and fmt.get("acodec") != "none":
            original = (fmt.get("language_preference") or 0) >= 10
            found[code] = found.get(code, False) or original
    return [{"code": c, "original": o} for c, o in sorted(found.items(), key=lambda i: (not i[1], i[0]))]


def describe(url: str, playlist: bool, cookies: bool = False) -> dict[str, Any]:
    """Details für die Auswahl. Bei Playlists gelten Qualität und Sprachen des ersten Videos."""
    title, entries = playlist_entries(url, cookies) if playlist else (None, None)
    info = fetch(entries[0]["url"] if entries else url, {"noplaylist": True}, False, cookies)
    heights = sorted({f["height"] for f in info.get("formats") or []
                      if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
    return {
        "title": title or info.get("title"),
        "duration": None if entries else info.get("duration"),
        "heights": heights,
        "languages": audio_languages(info),
        "videos": [e["title"] for e in entries] if entries else [info.get("title")],
    }


def format_selector(height: int | None, languages: list[str]) -> str:
    limit = f"[height<=?{height}]" if height else ""
    fallback = f"bv*{limit}+ba/b{limit}/bv*+ba/b"
    if not languages:
        return fallback
    audio = "+".join(f"ba[language={code}]" for code in languages)
    return f"bv*{limit}[acodec=none]+{audio}/{fallback}"


@dataclass
class Job:
    owner: str
    url: str
    kind: str
    name: str
    season: int
    episode: int
    height: int | None
    languages: list[str]
    playlist: bool
    cookies: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "wartet"  # wartet, läuft, fertig, fehler
    step: str = "Wartet"
    percent: float = 0.0
    eta: int | None = None
    current: int = 0
    total: int = 1
    title: str = ""
    error: str = ""
    notes: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        data = asdict(self)
        del data["owner"], data["url"], data["cookies"]
        return data


def target_path(job: Job, index: int, title: str) -> Path:
    root = library(job.kind) / job.name
    if job.kind == "serie":
        number = job.episode + index
        return season_folder(root, job.season) / f"{job.name} S{job.season:02d}E{number:02d}.mkv"
    if not job.playlist:
        return root / f"{job.name}.mkv"
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title).strip(" .")[:100] or "Video"
    return root / f"{index + 1:02d} {safe}.mkv"


def download_one(job: Job, url: str, index: int, target: Path) -> None:
    """Lädt ein Video in den Arbeitsordner und verschiebt erst die fertige MKV in die Bibliothek."""
    info = fetch(url, {"noplaylist": True}, False, job.cookies)
    available = {lang["code"] for lang in audio_languages(info)}
    languages = [code for code in job.languages if code in available]
    missing = sorted(set(job.languages) - available)
    if missing:
        job.notes.append(f"{info.get('title')}: Sprache {', '.join(missing)} fehlt")

    streams = 1 + max(1, len(languages))
    finished: set[str] = set()

    def progress(data: dict[str, Any]) -> None:
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        part = 0.0
        if data["status"] == "finished":
            finished.add(data.get("filename", ""))
        elif total:
            part = data.get("downloaded_bytes", 0) / total
        done = min(1.0, (len(finished) + part) / streams)
        # 95 % für das Laden, der Rest für das Zusammenfügen
        job.percent = max(job.percent, round((index + done * 0.95) / job.total * 100, 1))
        job.eta = data.get("eta")
        job.step = "Lädt herunter"

    def processing(data: dict[str, Any]) -> None:
        if data["status"] == "started":
            job.step, job.eta = "Erstellt die MKV-Datei", None

    work = MEDIA_DIR / WORK_NAME / job.id
    work.mkdir(parents=True, exist_ok=True)
    try:
        fetch(url, {
            "noplaylist": True,
            "format": format_selector(job.height, languages),
            "allow_multiple_audio_streams": True,
            "merge_output_format": "mkv",
            "outtmpl": str(work / "video.%(ext)s"),
            "progress_hooks": [progress],
            "postprocessor_hooks": [processing],
            # Sonst stünde der YouTube-Titel in der Datei statt des gewählten Namens
            "postprocessor_args": {"metadata": ["-metadata", f"title={target.stem}"]},
            "postprocessors": [
                {"key": "FFmpegVideoRemuxer", "preferedformat": "mkv"},
                {"key": "FFmpegMetadata", "add_metadata": True},
            ],
        }, True, job.cookies)
        result = work / "video.mkv"
        if not result.is_file():
            raise DownloadError("Es ist keine MKV-Datei entstanden.")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise DownloadError(f"{target.name} gibt es schon.")
        result.rename(target)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_job(job: Job) -> None:
    job.status, job.step = "läuft", "Liest die Videodaten"
    try:
        if job.playlist:
            _, entries = playlist_entries(job.url, job.cookies)
        else:
            entries = [{"url": job.url, "title": job.name}]
        job.total = len(entries)
        targets = [target_path(job, i, e["title"]) for i, e in enumerate(entries)]
        # Vor dem ersten Byte prüfen, damit nichts überschrieben wird
        if job.kind == "serie":
            wanted = set(range(job.episode, job.episode + job.total))
            taken = sorted(wanted & used_episodes(library("serie") / job.name, job.season))
            if taken:
                raise DownloadError(f"Folge {', '.join(map(str, taken))} gibt es schon.")
        existing = [t.name for t in targets if t.exists()]
        if existing:
            raise DownloadError(f"{existing[0]} gibt es schon.")

        failed = 0
        for index, (entry, target) in enumerate(zip(entries, targets)):
            job.current, job.title = index + 1, entry["title"]
            try:
                download_one(job, entry["url"], index, target)
            except (yt_dlp.utils.DownloadError, DownloadError, OSError) as error:
                failed += 1
                job.notes.append(f"{entry['title']}: {clean_error(error, job.cookies)}")
        if failed:
            raise DownloadError(f"{failed} von {job.total} Videos sind fehlgeschlagen.")
        job.status, job.step, job.percent, job.eta = "fertig", "Fertig", 100.0, None
    except Exception as error:  # der Arbeits-Thread darf nicht sterben
        job.status, job.step, job.error, job.eta = "fehler", "Fehlgeschlagen", clean_error(error, job.cookies), None


def clean_error(error: Exception, cookies: bool = False) -> str:
    if AGE_ERROR.search(str(error)):
        if cookies:
            return "Altersbeschränkt: Die YouTube-Cookies fehlen oder sind abgelaufen."
        return "Dieses Video ist altersbeschränkt und kann nicht geladen werden."
    return re.sub(r"\x1b\[[0-9;]*m", "", str(error)).removeprefix("ERROR: ")[:300]


class JobQueue:
    """Ein Download nach dem anderen, damit der Server nicht überlastet wird."""

    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self._queue: queue.Queue[Job] = queue.Queue()
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None

    def add(self, job: Job) -> None:
        with self._lock:
            self.jobs[job.id] = job
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, daemon=True)
                self._worker.start()
        self._queue.put(job)

    def of(self, owner: str) -> list[dict[str, Any]]:
        with self._lock:
            return [job.public() for job in self.jobs.values() if job.owner == owner][-10:]

    def _work(self) -> None:
        while True:
            run_job(self._queue.get())
            self._queue.task_done()


def create_job(owner: str, data: dict[str, Any], cookies: bool = False) -> Job:
    """Prüft die Eingaben aus dem Browser."""
    kind = data.get("kind")
    if kind not in ("film", "serie"):
        raise DownloadError("Bitte Filme oder Serien wählen.")
    library(kind)
    season, episode = data.get("season", 1), data.get("episode", 1)
    if kind == "serie" and not all(type(n) is int and 0 < n <= 999 for n in (season, episode)):
        raise DownloadError("Staffel und Folge müssen Zahlen ab 1 sein.")
    height = data.get("height")
    languages = data.get("languages", [])
    if height is not None and type(height) is not int:
        raise DownloadError("Ungültige Qualität.")
    if not isinstance(languages, list) or not all(isinstance(c, str) and LANGUAGE_CODE.match(c) for c in languages):
        raise DownloadError("Ungültige Sprache.")
    return Job(owner=owner, url=check_url(data.get("url")), kind=kind, name=check_name(data.get("name")),
               season=season, episode=episode, height=height, languages=languages[:10],
               playlist=data.get("playlist") is True, cookies=cookies)

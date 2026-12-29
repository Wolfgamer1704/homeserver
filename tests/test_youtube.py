"""Tests of the YouTube download. yt-dlp downloads from a local web server, never from YouTube."""
import copy
import functools
import http.server
import shutil
import subprocess
import threading

import pytest
import yt_dlp

from python import downloader_app, permissions, youtube_service as service

LINK = "https://www.youtube.com/watch?v=abc"


@pytest.fixture
def media(work_dir, monkeypatch):
    (work_dir / "filme").mkdir()
    (work_dir / "serien").mkdir()
    monkeypatch.setattr(service, "MEDIA_DIR", work_dir)
    return work_dir


@pytest.fixture
def fake_youtube(work_dir, monkeypatch):
    """Video and two audio files, offered with the fields yt-dlp delivers for YouTube."""
    source = work_dir / "source"
    source.mkdir()
    ffmpeg = ["ffmpeg", "-v", "error", "-f", "lavfi"]
    subprocess.run([*ffmpeg, "-i", "testsrc=size=320x240:duration=2", "-pix_fmt", "yuv420p", source / "v.mp4"], check=True)
    for code, tone in (("de", 300), ("en", 600)):
        subprocess.run([*ffmpeg, "-i", f"sine=frequency={tone}:duration=2", source / f"{code}.m4a"], check=True)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(source)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    formats = [{"format_id": "v", "url": f"{base}/v.mp4", "ext": "mp4", "vcodec": "h264", "acodec": "none", "height": 240}]
    formats += [{"format_id": code, "url": f"{base}/{code}.m4a", "ext": "m4a", "vcodec": "none", "acodec": "aac",
                 "language": code, "language_preference": 10 if code == "en" else -1} for code in ("de", "en")]
    info = {"id": "abc", "title": "Test: Video?", "duration": 2, "formats": formats,
            "extractor": "test", "extractor_key": "Test", "webpage_url": LINK}

    def run(url, options, download):
        if options.get("extract_flat"):
            return {"title": "Liste", "entries": [{"url": LINK, "title": "Teil/1"}, {"url": LINK, "title": "Teil 2"}]}
        with yt_dlp.YoutubeDL({"quiet": True, "noprogress": True, "cachedir": False, **options}) as ydl:
            return ydl.process_ie_result(copy.deepcopy(info), download=download)

    monkeypatch.setattr(service, "run_ydl", run)
    yield
    server.shutdown()


def job(**changes):
    data = {"url": LINK, "kind": "film", "name": "Mein Video", "height": 240, "languages": ["de", "en"], **changes}
    return service.create_job("anna", data)


def audio_of(file):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                          "stream_tags=language", "-of", "csv=p=0", file], capture_output=True, text=True, check=True)
    return out.stdout.split()


def test_film_is_one_mkv_with_both_languages(media, fake_youtube):
    download = job()
    service.run_job(download)
    assert download.status == "fertig", (download.error, download.notes)
    assert download.percent == 100
    assert audio_of(media / "filme" / "Mein Video" / "Mein Video.mkv") == ["deu", "eng"]
    assert not any((media / service.WORK_NAME).iterdir())
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=title", "-of", "csv=p=0",
                          media / "filme" / "Mein Video" / "Mein Video.mkv"], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "Mein Video"


def test_single_language(media, fake_youtube):
    download = job(languages=["en"])
    service.run_job(download)
    assert audio_of(media / "filme" / "Mein Video" / "Mein Video.mkv") == ["eng"], download.notes


def test_playlist_into_series_continues_numbering(media, fake_youtube):
    season = media / "serien" / "Muppets" / "Staffel 1"
    season.mkdir(parents=True)
    (season / "Muppets S01E01-E02.mp4").write_bytes(b"old")
    assert service.list_series() == [{"name": "Muppets", "seasons": [{"number": 1, "next_episode": 3}]}]
    download = job(kind="serie", name="Muppets", season=1, episode=3, playlist=True)
    service.run_job(download)
    assert download.status == "fertig", (download.error, download.notes)
    assert sorted(p.name for p in season.iterdir())[1:] == ["Muppets S01E03.mkv", "Muppets S01E04.mkv"]


def test_nothing_is_overwritten(media, fake_youtube):
    season = media / "serien" / "Muppets" / "Season 01"
    season.mkdir(parents=True)
    (season / "Muppets S01E04.mp4").write_bytes(b"old")
    download = job(kind="serie", name="Muppets", season=1, episode=3, playlist=True)
    service.run_job(download)
    assert download.status == "fehler" and "gibt es schon" in download.error
    assert [p.name for p in season.iterdir()] == ["Muppets S01E04.mp4"]


def test_details_list_quality_and_languages(media, fake_youtube):
    info = service.describe(LINK, False)
    assert info["heights"] == [240]
    assert info["languages"] == [{"code": "en", "original": True}, {"code": "de", "original": False}]


@pytest.mark.parametrize("changes", [{"url": "http://127.0.0.1/x"}, {"url": "file:///etc/passwd"}, {"name": ".."},
                                     {"languages": ["de]+bv"]}, {"kind": "x"}, {"kind": "serie", "season": "1"}])
def test_bad_input_is_refused(media, changes):
    with pytest.raises(service.DownloadError):
        job(**changes)


def test_name_cannot_leave_the_library(media):
    assert job(name="../../etc").name == "etc"


def test_missing_disk(work_dir, monkeypatch):
    monkeypatch.setattr(service, "MEDIA_DIR", work_dir / "nothing")
    with pytest.raises(service.DownloadError, match="Festplatte"):
        service.list_series()


def test_api_needs_login_and_json(monkeypatch):
    monkeypatch.setattr(permissions, "allowed_services", lambda name: {"youtube"})
    client = downloader_app.app.test_client()
    assert client.get("/api/youtube/jobs").status_code == 401
    with client.session_transaction() as session:
        session["username"] = "anna"
    assert client.get("/api/youtube/jobs").get_json() == {"jobs": []}
    assert client.post("/api/youtube/download", data="kind=film").status_code == 400
    monkeypatch.setattr(permissions, "allowed_services", lambda name: set())
    assert client.get("/api/youtube/jobs").status_code == 403


AGE_MESSAGE = "ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate for some users."


@pytest.fixture
def age_restricted(work_dir, monkeypatch):
    """yt-dlp refuses without cookies. Returns the cookie files yt-dlp was given."""
    given = []

    def run(url, options, download):
        cookiefile = options.get("cookiefile")
        if cookiefile is None:
            raise yt_dlp.utils.DownloadError(AGE_MESSAGE)
        with open(cookiefile, encoding="utf-8") as file:
            given.append((cookiefile, file.read()))
        return {"title": "18+", "formats": []}

    monkeypatch.setattr(service, "run_ydl", run)
    monkeypatch.setattr(service, "COOKIES_FILE", work_dir / "cookies.txt")
    monkeypatch.setenv("HOME", str(work_dir))
    return given


def test_cookies_are_used_as_a_copy_and_removed(age_restricted, work_dir):
    (work_dir / "cookies.txt").write_text("secret")
    assert service.describe(LINK, False, cookies=True)["title"] == "18+"
    (path, content), = age_restricted
    assert content == "secret" and path != str(work_dir / "cookies.txt")
    assert [p.name for p in work_dir.iterdir()] == ["cookies.txt"]


def test_others_never_get_the_cookies(age_restricted, work_dir):
    (work_dir / "cookies.txt").write_text("secret")
    with pytest.raises(yt_dlp.utils.DownloadError) as error:
        service.describe(LINK, False)
    assert age_restricted == []
    assert service.clean_error(error.value) == "Dieses Video ist altersbeschränkt und kann nicht geladen werden."


def test_admin_without_cookie_file_gets_a_hint(age_restricted):
    with pytest.raises(yt_dlp.utils.DownloadError) as error:
        service.describe(LINK, False, cookies=True)
    assert "Cookies fehlen" in service.clean_error(error.value, cookies=True)


@pytest.mark.parametrize("name, expected", [("Nico", True), ("anna", False)])
def test_only_admins_download_with_cookies(media, monkeypatch, name, expected):
    queued = []
    monkeypatch.setattr(permissions, "allowed_services", lambda user: {"youtube"})
    monkeypatch.setattr(downloader_app.jobs, "add", queued.append)
    client = downloader_app.app.test_client()
    with client.session_transaction() as session:
        session["username"] = name
    body = {"url": LINK, "kind": "film", "name": "x", "cookies": True}
    assert "cookies" not in client.post("/api/youtube/download", json=body).get_json()
    assert queued[0].cookies is expected


@pytest.mark.parametrize("new_content, replaced_meanwhile, expected", [
    ("LOGIN_INFO renewed", False, "LOGIN_INFO renewed"),
    ("logged out", False, "LOGIN_INFO old"),
    ("LOGIN_INFO renewed", True, "LOGIN_INFO new export"),
])
def test_renewed_cookies_are_saved(work_dir, monkeypatch, new_content, replaced_meanwhile, expected):
    cookie_file = work_dir / "cookies.txt"
    cookie_file.write_text("LOGIN_INFO old")

    def run(url, options, download):
        if "cookiefile" not in options:
            raise yt_dlp.utils.DownloadError(AGE_MESSAGE)
        with open(options["cookiefile"], "w", encoding="utf-8") as file:
            file.write(new_content)
        if replaced_meanwhile:
            cookie_file.write_text("LOGIN_INFO new export")
        return {}

    monkeypatch.setattr(service, "run_ydl", run)
    monkeypatch.setattr(service, "COOKIES_FILE", cookie_file)
    monkeypatch.setenv("HOME", str(work_dir))
    service.fetch(LINK, {}, False, True)
    assert cookie_file.read_text() == expected
    assert [p.name for p in work_dir.iterdir()] == ["cookies.txt"]


GOOD_COOKIES = "\n".join([
    "# Netscape HTTP Cookie File",
    ".youtube.com\tTRUE\t/\tTRUE\t0\tLOGIN_INFO\tdummy",
    "#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tdummy",
    ".example.com\tTRUE\t/\tTRUE\t0\tother\tdummy",
])


def logged_in(name, monkeypatch):
    monkeypatch.setattr(permissions, "allowed_services", lambda user: {"youtube"})
    client = downloader_app.app.test_client()
    with client.session_transaction() as session:
        session["username"] = name
    return client


def test_admin_uploads_cookies(work_dir, monkeypatch):
    monkeypatch.setattr(service, "COOKIES_FILE", work_dir / "cookies.txt")
    client = logged_in("Nico", monkeypatch)
    assert client.get("/api/youtube/cookies").get_json() == {"saved_at": None}
    response = client.post("/api/youtube/cookies", json={"content": GOOD_COOKIES})
    assert response.status_code == 200 and response.get_json()["saved_at"]
    saved = (work_dir / "cookies.txt").read_text()
    assert "LOGIN_INFO" in saved and "#HttpOnly_.youtube.com" in saved and "example.com" not in saved
    assert [p.name for p in work_dir.iterdir()] == ["cookies.txt"]


@pytest.mark.parametrize("content", ["hello", "", None, GOOD_COOKIES.replace("LOGIN_INFO", "X"),
                                     GOOD_COOKIES.replace(".youtube.com", ".evilyoutube.com")])
def test_wrong_file_keeps_the_old_cookies(work_dir, monkeypatch, content):
    monkeypatch.setattr(service, "COOKIES_FILE", work_dir / "cookies.txt")
    (work_dir / "cookies.txt").write_text("old")
    response = logged_in("admin", monkeypatch).post("/api/youtube/cookies", json={"content": content})
    assert response.status_code == 400
    assert (work_dir / "cookies.txt").read_text() == "old"


def test_others_cannot_touch_the_cookies(work_dir, monkeypatch):
    monkeypatch.setattr(service, "COOKIES_FILE", work_dir / "cookies.txt")
    client = logged_in("anna", monkeypatch)
    assert client.get("/api/youtube/cookies").status_code == 403
    assert client.post("/api/youtube/cookies", json={"content": GOOD_COOKIES}).status_code == 403
    assert not (work_dir / "cookies.txt").exists()

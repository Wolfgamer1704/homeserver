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

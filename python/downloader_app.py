"""Eigener Dienst für die YouTube-Downloads (compose.yaml: "downloader").

Er läuft getrennt von der Web-App, damit diese auch ohne die Festplatte erreichbar bleibt.
Die Anmeldung kommt aus demselben Session-Cookie, dafür brauchen beide denselben SECRET_KEY.
"""
import os
from typing import Any

import flask
import yt_dlp

from python import youtube_service as service
from python.permissions import admin_required, denied, is_admin
from python.session import current_username, login_required

app = flask.Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or os.environ.get("LOGIN_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("SECRET_KEY fehlt in der .env")
app.config["SESSION_COOKIE_SECURE"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
jobs = service.JobQueue()


@app.before_request
def check_permission():
    return denied("youtube")


def body() -> dict[str, Any]:
    # Nur JSON annehmen: fremde Seiten können das nicht ohne Weiteres schicken
    data = flask.request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


@app.errorhandler(service.DownloadError)
def show_error(error: Exception):
    return flask.jsonify(error=str(error)), 400


@app.errorhandler(yt_dlp.utils.DownloadError)
def show_youtube_error(error: Exception):
    return flask.jsonify(error=service.clean_error(error, is_admin(flask.session.get("username", "")))), 502


@app.get("/")
def health():
    return "ok"


@app.get("/api/youtube/series")
@login_required
def series():
    return flask.jsonify(series=service.list_series())


# Cookie-Datei des YouTube-Kontos: nur Admins. Der Inhalt wird nie wieder ausgeliefert.
@app.get("/api/youtube/cookies")
@admin_required
def cookie_status():
    return flask.jsonify(saved_at=service.cookies_saved_at())


@app.post("/api/youtube/cookies")
@admin_required
def upload_cookies():
    service.install_cookies(body().get("content"))
    return flask.jsonify(saved_at=service.cookies_saved_at())


@app.post("/api/youtube/info")
@login_required
def info():
    data = body()
    return flask.jsonify(service.describe(service.check_url(data.get("url")), data.get("playlist") is True,
                                          is_admin(current_username())))


@app.post("/api/youtube/download")
@login_required
def download():
    job = service.create_job(current_username(), body(), is_admin(current_username()))
    jobs.add(job)
    return flask.jsonify(job.public()), 202


@app.get("/api/youtube/jobs")
@login_required
def job_list():
    return flask.jsonify(jobs=jobs.of(current_username()))

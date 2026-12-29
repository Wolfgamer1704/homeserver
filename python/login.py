"""Hauptdatei der Web-App: Login, Seitenauslieferung und Profildaten.

Wird im Container von waitress gestartet (siehe Dockerfile), lokal mit
"python -m python.login".
"""
import psycopg
import flask
import os
import secrets
from typing import Any
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from pathlib import Path
from python import util
from python.home import home_routes
from python.links import links_routes
from python.messenger import messenger_routes
from python.permissions import denied, permission_routes
from python.system_control import system_routes
from python import config


app = flask.Flask(__name__)
# Signiert die Session-Cookies; ohne SECRET_KEY sind nach einem Neustart alle abgemeldet
app.secret_key = os.environ.get("SECRET_KEY") or os.environ.get("LOGIN_SECRET_KEY") or secrets.token_hex(32)
# Cookie nur über HTTPS senden
app.config["SESSION_COOKIE_SECURE"] = True
# Cookie wird bei Anfragen von fremden Seiten nicht mitgeschickt (Schutz vor CSRF)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Größte erlaubte Anfrage: ein Chat darf höchstens 100 MB groß sein, plus etwas Platz für Formulardaten
app.config["MAX_CONTENT_LENGTH"] = config.DEFAULT_LIMITS.max_bytes + config.MEBIBYTE
HTML_DIR = Path(__file__).resolve().parent.parent / "html"
hasher = PasswordHasher()

# Routen aus home.py einbinden (Passwort ändern)
app.register_blueprint(home_routes)
# Routen des Messengers und der Icon-Links
app.register_blueprint(messenger_routes)
app.register_blueprint(links_routes)
app.register_blueprint(permission_routes)
app.register_blueprint(system_routes)

@app.post("/api/login")
def login():
    """Prüft Benutzername und Passwort und startet die Session."""
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    profile_name = data.get("profilename")
    password = data.get("password")
    failed = flask.jsonify(error="Falsche Login-Daten"), 401

    if not isinstance(profile_name, str) or not isinstance(password, str):
        return failed

    # Gespeicherten Passwort-Hash des Benutzers holen
    with psycopg.connect(util.get_url()) as connection:
        row = connection.execute(
            "SELECT passwort FROM users WHERE profilename = %s", (profile_name,)
        ).fetchone()

    if row is None:
        return failed

    try:
        hasher.verify(row[0], password)
    except (VerifyMismatchError, InvalidHashError):
        return failed

    # Alte Session verwerfen und den Benutzer neu anmelden
    flask.session.clear()
    flask.session["username"] = profile_name
    return flask.jsonify(success=True), 200

@app.get("/")
def login_site():
    """Liefert die Login-Seite aus."""
    return flask.send_from_directory(HTML_DIR, "login.html")

@app.get("/home")
def home():
    """Liefert die Home-Seite aus, ohne Login geht es zurück zur Login-Seite."""
    if "username" not in flask.session:
        return flask.redirect("/")
    return flask.send_from_directory(HTML_DIR, "home.html")

@app.get("/youtube")
def youtube_site():
    """Seite für YouTube-Downloads; die /api/youtube-Aufrufe beantwortet der Dienst "downloader"."""
    if "username" not in flask.session:
        return flask.redirect("/")
    return denied("youtube") or flask.send_from_directory(HTML_DIR, "youtube.html")

@app.get("/css/<path:filename>")
def css_files(filename: str):
    """Liefert die CSS-Dateien aus html/css aus."""
    return flask.send_from_directory(HTML_DIR / "css", filename)

@app.get("/js/<path:filename>")
def js_files(filename: str):
    """Liefert die aus TypeScript kompilierten JavaScript-Dateien aus html/js aus.

    Der Dateityp wird fest gesetzt: Auf manchen Windows-Rechnern steht .js in der Registry als
    text/plain, und der Browser fuehrt Module-Skripte mit diesem Typ stillschweigend nicht aus.
    """
    return flask.send_from_directory(HTML_DIR / "js", filename, mimetype="text/javascript")



@app.get("/api/profile_settings")
def get_profile_settings():
    """Gibt Vorname, Nachname und Profilname des angemeldeten Benutzers zurück."""
    if "username" not in flask.session:
        return flask.jsonify(error="Nicht angemeldet"), 401
    with psycopg.connect(util.get_url()) as connection:
        row = connection.execute(
            "select vorname, nachname, profilename from users where profilename = %s", (flask.session["username"], )
        ).fetchone()

    if row is None:
        return flask.jsonify(error="Something went wrong"), 404
    firstname, secondname, profilename = row
    return flask.jsonify(vorname=firstname, nachname=secondname, profilename=profilename)

# Nur beim direkten Start ohne Docker
if __name__ == "__main__":
    app.run(port=5000)

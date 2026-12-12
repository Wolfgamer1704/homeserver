
import psycopg
import flask
import os
import secrets
from typing import Any
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from pathlib import Path
from python import util


app = flask.Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_SECURE"] = True
HTML_DIR = Path(__file__).resolve().parent.parent / "html"
hasher = PasswordHasher()

@app.post("/api/login")
def login():
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    profile_name = data.get("profilename")
    password = data.get("password")
    failed = flask.jsonify(error="Falsche Login-Daten"), 401

    if not isinstance(profile_name, str) or not isinstance(password, str):
        return failed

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

    flask.session.clear()
    flask.session["username"] = profile_name
    return flask.jsonify(success=True), 200

@app.get("/")
def login_site():
    return flask.send_from_directory(HTML_DIR, "login.html")

@app.get("/home")
def home():
    if "username" not in flask.session:
        return flask.redirect("/")
    return flask.send_from_directory(HTML_DIR, "home.html")

@app.get("/css/<path:filename>")
def css_files(filename: str):
    return flask.send_from_directory(HTML_DIR / "css", filename)



@app.get("/api/profile_settings")
def get_profile_settings():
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

if __name__ == "__main__":
    app.run(port=5000)
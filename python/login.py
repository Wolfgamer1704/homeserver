import os
from urllib.parse import quote
from dotenv import load_dotenv
import psycopg
import flask
import secrets
from typing import Any
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from pathlib import Path

load_dotenv()
DB_USER = "homeserver_login_user"
DB_PASSWORD = os.environ["homeserver_login_password"]
DB_HOST = "localhost"
DB_PORT = 5432
DB_NAME = "homeserver_dev_login"

app = flask.Flask(__name__)
app.secret_key = secrets.token_hex(32)
app.config["SESSION_COOKIE_SECURE"] = True
HTML_DIR = Path(__file__).resolve().parent.parent / "html"
hasher = PasswordHasher()

def get_url() -> str:
    """Baut die Verbindungs-URL für PostgreSQL zusammen."""
    password = quote(DB_PASSWORD, safe="")
    return f"postgresql://{DB_USER}:{password}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

@app.post("/api/login")
def login():
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    profile_name = data.get("profilename")
    password = data.get("password")
    failed = flask.jsonify(error="Falsche Login-Daten"), 401

    if not isinstance(profile_name, str) or not isinstance(password, str):
        return failed

    with psycopg.connect(get_url()) as connection:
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
    return flask.send_from_directory(
        r"C:\Users\FTester\Documents\GitHub\homeserver\html\css", filename
    )
    

if __name__ == "__main__":
    app.run(port=5000)
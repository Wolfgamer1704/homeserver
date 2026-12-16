from pathlib import Path
import flask
import secrets
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
import psycopg
from python import util


app = flask.Flask(__name__)
app.secret_key = secrets.token_hex(32)
app.config["SESSION_COOKIE_SECURE"] = True
HTML_DIR = Path(__file__).resolve().parent.parent / "html"

# @app.post("/api/setup_home")
# def setup_home():
#     data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    
@app.post("/api/change_password")
def change_password():
    data: dict[str, Any] = flask.request.get_json(silent=True) or {} #type: ignore
    password: str = data.get("password") #type: ignore
    new_password: str = data.get("new")#type: ignore
    repeat_password: str = data.get("repeat")#type: ignore
    failed = flask.jsonify(error="Falsche Login-Daten"), 401

    hasher = PasswordHasher()
    print(flask.session["username"])

    if not isinstance(flask.session["username"], str) or not isinstance(password, str) or not isinstance(new_password, str) or not isinstance(repeat_password, str):#type: ignore
        return failed
    with psycopg.connect(util.get_url()) as connection:
        row = connection.execute(
            "SELECT passwort FROM users WHERE profilename = %s", (flask.session["username"],)
        ).fetchone()

    if row is None:
        return failed

    try:
        hasher.verify(row[0], password)
        hasher.verify(new_password, repeat_password)
    except (VerifyMismatchError, InvalidHashError):
        return failed

    with psycopg.connect(util.get_url()) as conn:
        change = conn.execute(
            "UPDATE users WHERE profilename = %s AND password = %s SET password = %s", (flask.session["username"], hasher.hash(password), hasher.hash(new_password))
        )

    return flask.jsonify(change.statusmessage, succsses=True)
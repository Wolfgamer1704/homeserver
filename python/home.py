import os
from dotenv import load_dotenv
from pathlib import Path
import flask
import secrets
from typing import Any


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

@app.post("/api/setup_home")
def setup_home():
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    
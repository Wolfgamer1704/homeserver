from pathlib import Path
import flask
import secrets

import psycopg
from python import util


app = flask.Flask(__name__)
app.secret_key = secrets.token_hex(32)
app.config["SESSION_COOKIE_SECURE"] = True
HTML_DIR = Path(__file__).resolve().parent.parent / "html"

# @app.post("/api/setup_home")
# def setup_home():
#     data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    

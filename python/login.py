import os
from urllib.parse import quote
from dotenv import load_dotenv
import psycopg
import flask
from flask_cors import CORS

load_dotenv()
DB_USER = "homeserver_login_user"
DB_PASSWORD = os.environ["homeserver_login_password"]
DB_HOST = "localhost"
DB_PORT = 5432
DB_NAME = "homeserver_dev_login"

app = flask.Flask(__name__)
CORS(app, origins=["http://127.0.0.1:5500"])

def get_url() -> str:
    """Baut die Verbindungs-URL für PostgreSQL zusammen."""
    password = quote(DB_PASSWORD, safe="")
    return f"postgresql://{DB_USER}:{password}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

@app.post("/api/login")
def login():
    data: dict[str, str] = flask.request.get_json(silent=True) or {}
    profile_name = data.get("profilename")
    password = data.get("password")
    url = get_url()
    with psycopg.connect(url) as connection:
        userdata_cursor = connection.execute(
            "SELECT profilename, passwort from users where profilename = %s", (profile_name,),
        )
    userdata_raw = userdata_cursor.fetchall()
    
    if(len(userdata_raw) == 0):
        print(list(userdata_raw))
        return flask.jsonify(success=True), 200

    for username, passwort in userdata_raw:
        if username == profile_name and passwort == password:
            return flask.jsonify(success=True), 200
    return flask.jsonify(error="Falsche Login daten"), 404
        
    

if __name__ == "__main__":
    app.run(port=5500)
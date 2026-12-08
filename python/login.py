import os
from urllib.parse import quote
from dotenv import load_dotenv
import psycopg
import flask
import secrets

load_dotenv()
DB_USER = "homeserver_login_user"
DB_PASSWORD = os.environ["homeserver_login_password"]
DB_HOST = "localhost"
DB_PORT = 5432
DB_NAME = "homeserver_dev_login"

app = flask.Flask(__name__)
app.secret_key = secrets.token_hex(32)
# app.secret_key = os.environ["LOGIN_SECRET_KEY"]

def get_url() -> str:
    """Baut die Verbindungs-URL für PostgreSQL zusammen."""
    password = quote(DB_PASSWORD, safe="")
    return f"postgresql://{DB_USER}:{password}@{DB_HOST}:{DB_PORT}/{DB_NAME}"


@app.get("/")
def login_site():
    return flask.send_from_directory(r"C:\Users\FTester\Documents\GitHub\homeserver\html", "login.html")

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
        print(userdata_raw)
        return flask.jsonify(error="Login Daten nicht gefunden"), 401

    for username, passwort in userdata_raw:
        if username == profile_name and passwort == password:
            flask.session.clear()
            flask.session["username"] = username
            return flask.jsonify(success=True), 200
    print(userdata_raw)
    return flask.jsonify(error="Falsche Login daten"), 401


@app.post("/api/confirm_login")
def confirm_login():
    if inter_login_confirm():
       return flask.jsonify(succsses=True), 200
    print(flask.session["username"])
    return flask.jsonify(error="Falsche Login Daten"), 401

def inter_login_confirm():
    if "username" in flask.session:
        return True
    return False

@app.get("/home")
def home():
    if inter_login_confirm():
        return flask.send_from_directory(r"C:\Users\FTester\Documents\GitHub\homeserver\html", "home.html")
    else:
        return flask.jsonify(error="Etwas ist beim laden von Home schiefgelaufen"), 401

def hash():
    pass
        
    

if __name__ == "__main__":
    app.run(port=5000)
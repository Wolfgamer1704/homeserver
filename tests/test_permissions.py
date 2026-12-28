"""Tests of the rights per user against a real PostgreSQL database."""
import psycopg
import pytest

from python import permissions, util
from python.login import app
from python.migrate import main as run_migrations


@pytest.fixture(autouse=True)
def users():
    run_migrations()
    with psycopg.connect(util.get_url()) as connection:
        connection.execute("TRUNCATE chats, users, service_permissions RESTART IDENTITY CASCADE")
        for name in ("admin", "Nico", "anna"):
            connection.execute("INSERT INTO users (profilename, passwort) VALUES (%s, 'x')", (name,))


def client_of(name):
    client = app.test_client()
    with client.session_transaction() as session:
        session["username"] = name
    return client


def set_right(service, allowed, user="anna", by="Nico"):
    return client_of(by).post(f"/api/permissions/{service}", json={"username": user, "allowed": allowed})


def test_new_user_gets_filebrowser_and_jellyfin_only():
    data = client_of("anna").get("/api/links").get_json()
    assert data["services"] == ["filebrowser", "jellyfin"] and data["admin"] is False
    assert "makemkv" not in data["links"]


@pytest.mark.parametrize("admin", ["admin", "Nico"])
def test_admins_may_always_use_everything(admin):
    data = client_of(admin).get("/api/links").get_json()
    assert data["services"] == sorted(permissions.SERVICES) and data["admin"] is True
    assert set_right("jellyfin", False, user="Nico", by=admin).status_code == 400


def test_admin_grants_and_revokes():
    anna = client_of("anna")
    assert anna.get("/api/chats").status_code == 403
    assert anna.get("/messenger").headers["Location"] == "/home"
    assert anna.get("/youtube").headers["Location"] == "/home"
    assert set_right("messenger", True).status_code == 200
    assert set_right("youtube", True).status_code == 200
    assert anna.get("/api/chats").status_code == 200
    assert anna.get("/youtube").status_code == 200
    assert set_right("messenger", False).status_code == 200
    assert anna.get("/api/chats").status_code == 403
    assert set_right("jellyfin", False).status_code == 200
    assert "jellyfin" not in anna.get("/api/links").get_json()["links"]


def test_only_admins_manage_rights():
    assert client_of("anna").get("/api/permissions/youtube").status_code == 403
    assert set_right("youtube", True, by="anna").status_code == 403
    assert app.test_client().get("/api/permissions/youtube").status_code == 401
    users = client_of("admin").get("/api/permissions/youtube").get_json()["users"]
    assert {"name": "anna", "allowed": False, "admin": False} in users


@pytest.mark.parametrize("body", [{}, {"username": "anna", "allowed": "yes"}, {"username": "nobody", "allowed": True}])
def test_bad_input(body):
    assert client_of("Nico").post("/api/permissions/youtube", json=body).status_code in (400, 404)
    assert client_of("Nico").get("/api/permissions/nothing").status_code == 404

"""Funktionen der Home-Seite (nach dem Login).

Enthält die Schnittstelle zum Ändern des Passworts. Die Routen werden als
Blueprint gesammelt und in login.py in die eigentliche App eingebunden.
"""
from typing import Any

import flask
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from python import util


# Sammelt die Routen dieser Datei; login.py registriert sie in der App
home_routes = flask.Blueprint("home_routes", __name__)
hasher = PasswordHasher()

# @home_routes.post("/api/setup_home")
# def setup_home():
#     data: dict[str, Any] = flask.request.get_json(silent=True) or {}


@home_routes.post("/api/change_password")
def change_password():
    """Ändert das Passwort des angemeldeten Benutzers."""
    print("Change password wird geöffnet")
    username = flask.session.get("username")
    if username is None:
        return flask.jsonify(error="Nicht angemeldet"), 401

    # Die Feldnamen müssen zu denen in home.html passen
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    password = data.get("password")
    new_password = data.get("new_password")
    repeat_password = data.get("repeat_password")
    failed = flask.jsonify(error="Falsche Login-Daten"), 401

    if not isinstance(password, str) or not isinstance(new_password, str) or not isinstance(repeat_password, str):
        return failed

    # Neues Passwort darf nicht leer sein und muss zweimal gleich eingegeben werden
    if not new_password or new_password != repeat_password:
        return failed

    with psycopg.connect(util.get_url()) as connection:
        row = connection.execute(
            "SELECT passwort FROM users WHERE profilename = %s", (username,)
        ).fetchone()

        if row is None:
            return failed

        # Aktuelles Passwort gegen den gespeicherten Hash prüfen
        try:
            hasher.verify(row[0], password)
        except (VerifyMismatchError, InvalidHashError):
            return failed

        # Nur der Hash wird gespeichert, nie das Passwort selbst
        connection.execute(
            "UPDATE users SET passwort = %s WHERE profilename = %s",
            (hasher.hash(new_password), username),
        )

    return flask.jsonify(success=True), 200

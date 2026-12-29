"""Rights per user for the icons of the home page.

The users in ADMIN_USERS may always use everything and change the rights of all others.
"""
import functools
from typing import Any, Callable

import flask
import psycopg

from python import config, util
from python.session import current_username, login_required

SERVICES = ("filebrowser", "messenger", "jellyfin", "youtube", "makemkv", "disks", "shutdown", "startup")
# What a user may use as long as nobody changed it
DEFAULT_ALLOWED = frozenset({"filebrowser", "jellyfin"})

permission_routes = flask.Blueprint("permission_routes", __name__)


def is_admin(username: str) -> bool:
    return username in config.ADMIN_USERS


def allowed_services(username: str) -> set[str]:
    if is_admin(username):
        return set(SERVICES)
    with psycopg.connect(util.get_url()) as connection:
        rows = connection.execute(
            "SELECT service, allowed FROM service_permissions WHERE username = %s", (username,)
        ).fetchall()
    stored = dict(rows)
    return {name for name in SERVICES if stored.get(name, name in DEFAULT_ALLOWED)}


def denied(service: str) -> Any:
    """For before_request: stops a logged in user without the right, else returns None.

    Requests without login pass, the routes answer them themselves.
    """
    username = flask.session.get("username")
    if username is None or service in allowed_services(username):
        return None
    if flask.request.path.startswith("/api/"):
        return flask.jsonify(error="Dafür hast du keine Berechtigung"), 403
    return flask.redirect("/home")


def admin_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(view)
    @login_required
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not is_admin(current_username()):
            return flask.jsonify(error="Dafür hast du keine Berechtigung"), 403
        return view(*args, **kwargs)

    return wrapper


@permission_routes.get("/api/permissions/<service>")
@admin_required
def read_permissions(service: str):
    """All users with their right for this service."""
    if service not in SERVICES:
        return flask.jsonify(error="Unbekannter Dienst"), 404
    with psycopg.connect(util.get_url()) as connection:
        names = [row[0] for row in connection.execute("SELECT profilename FROM users ORDER BY profilename")]
    return flask.jsonify(users=[
        {"name": name, "allowed": service in allowed_services(name), "admin": is_admin(name)} for name in names
    ])


@permission_routes.post("/api/permissions/<service>")
@admin_required
def change_permission(service: str):
    data = flask.request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    username, allowed = data.get("username"), data.get("allowed")
    if service not in SERVICES or not isinstance(username, str) or type(allowed) is not bool:
        return flask.jsonify(error="Ungültige Eingabe"), 400
    if is_admin(username):
        return flask.jsonify(error=f"{username} darf immer alles"), 400
    with psycopg.connect(util.get_url()) as connection:
        if connection.execute("SELECT 1 FROM users WHERE profilename = %s", (username,)).fetchone() is None:
            return flask.jsonify(error="Diesen Benutzer gibt es nicht"), 404
        connection.execute(
            "INSERT INTO service_permissions (username, service, allowed) VALUES (%s, %s, %s) "
            "ON CONFLICT (username, service) DO UPDATE SET allowed = EXCLUDED.allowed",
            (username, service, allowed),
        )
    return flask.jsonify(success=True)

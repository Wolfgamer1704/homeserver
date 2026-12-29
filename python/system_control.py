"""Seite "Festplatten" und die Buttons Ausschalten und Hochfahren.

Die Arbeit macht der Hilfsdienst auf dem Server (agent/homeserver_agent.py).
"""
import json
import socket
from typing import Any

import flask

from python import config
from python.permissions import allowed_services, denied
from python.session import current_username, login_required

system_routes = flask.Blueprint("system_routes", __name__)
# Auswerfen wartet, bis die Container gestoppt sind
AGENT_TIMEOUT_SECONDS = 100


class AgentUnavailable(Exception):
    pass


def ask_agent(request: dict[str, Any]) -> dict[str, Any]:
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(AGENT_TIMEOUT_SECONDS)
            connection.connect(config.AGENT_SOCKET)
            connection.sendall(json.dumps(request).encode() + b"\n")
            with connection.makefile("rb") as answer:
                return json.loads(answer.readline())
    except (OSError, ValueError, AttributeError) as error:
        raise AgentUnavailable from error


def respond(request: dict[str, Any]):
    try:
        answer = ask_agent(request)
    except AgentUnavailable:
        return flask.jsonify(error="Der Hilfsdienst auf dem Server antwortet nicht (siehe README)."), 503
    if "error" in answer:
        return flask.jsonify(answer), 400
    return flask.jsonify(answer), 409 if "busy" in answer else 200


def forbidden(*services: str):
    """403, wenn der Benutzer keines dieser Rechte hat."""
    if allowed_services(current_username()).isdisjoint(services):
        return flask.jsonify(error="Dafür hast du keine Berechtigung"), 403
    return None


def action(service: str, request: dict[str, Any]):
    """Aktionen ändern etwas: nur mit Recht und nur als JSON (fremde Seiten können das nicht schicken)."""
    if not flask.request.is_json:
        return flask.jsonify(error="Ungültige Anfrage"), 400
    data = flask.request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    return forbidden(service) or respond({**request, "uuid": data.get("uuid"), "force": data.get("force") is True})


@system_routes.get("/disks")
def disks_page():
    if "username" not in flask.session:
        return flask.redirect("/")
    return denied("disks") or flask.send_from_directory(config.HTML_DIR, "disks.html")


@system_routes.get("/api/system/disks")
@login_required
def disks():
    return forbidden("disks") or respond({"action": "list"})


@system_routes.post("/api/system/disks/mount")
@login_required
def mount():
    return action("disks", {"action": "mount"})


@system_routes.post("/api/system/disks/eject")
@login_required
def eject():
    return action("disks", {"action": "eject"})


@system_routes.post("/api/system/shutdown")
@login_required
def shutdown():
    return action("shutdown", {"action": "shutdown"})


@system_routes.post("/api/system/startup")
@login_required
def start():
    return action("startup", {"action": "startup"})


@system_routes.get("/api/system/status")
@login_required
def status():
    return forbidden("startup") or respond({"action": "status"})

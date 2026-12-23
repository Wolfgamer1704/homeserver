"""Targets of the icons on the home page. The addresses are set in the .env file."""
import flask

from python import config
from python.session import current_username, login_required

links_routes = flask.Blueprint("links_routes", __name__)


@links_routes.get("/api/links")
@login_required
def links():
    """Addresses of the services, an empty text means: not configured yet.

    MakeMKV is only part of the answer for the users in MAKEMKV_USERS.
    """
    addresses = {"filebrowser": config.FILEBROWSER_URL, "jellyfin": config.JELLYFIN_URL}
    if current_username() in config.MAKEMKV_USERS:
        addresses["makemkv"] = config.MAKEMKV_URL
    return flask.jsonify(addresses)

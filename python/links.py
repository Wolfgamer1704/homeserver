"""Targets of the icons on the home page. The addresses are set in the .env file."""
import flask

from python import config
from python.session import login_required

links_routes = flask.Blueprint("links_routes", __name__)


@links_routes.get("/api/links")
@login_required
def links():
    """Addresses of Filebrowser and Jellyfin, an empty text means: not configured yet."""
    return flask.jsonify(filebrowser=config.FILEBROWSER_URL, jellyfin=config.JELLYFIN_URL)

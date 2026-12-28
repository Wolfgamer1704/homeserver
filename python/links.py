"""Icons of the home page and their targets. The addresses are set in the .env file."""
import flask

from python import config
from python.permissions import allowed_services, is_admin
from python.session import current_username, login_required

links_routes = flask.Blueprint("links_routes", __name__)


@links_routes.get("/api/links")
@login_required
def links():
    """The icons the user may use; "admin" allows to change the rights.

    An address is only part of the answer when the user may use the service.
    An empty text means: not configured yet.
    """
    username = current_username()
    allowed = allowed_services(username)
    addresses = {"filebrowser": config.FILEBROWSER_URL, "jellyfin": config.JELLYFIN_URL, "makemkv": config.MAKEMKV_URL}
    return flask.jsonify(
        services=sorted(allowed),
        admin=is_admin(username),
        links={name: url for name, url in addresses.items() if name in allowed},
    )

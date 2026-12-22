"""Helpers around the login session shared by all routes."""
import functools
from typing import Any, Callable

import flask


def current_username() -> str:
    """Profile name of the logged in user. Only call this inside a login_required route."""
    return flask.session["username"]


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    """Route decorator: answers 401 as JSON when nobody is logged in."""

    @functools.wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if "username" not in flask.session:
            return flask.jsonify(error="Nicht angemeldet"), 401
        return view(*args, **kwargs)

    return wrapper

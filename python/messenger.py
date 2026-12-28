"""HTTP routes of the messenger (page and JSON API). The rules live in chat_service.py."""
import mimetypes
from pathlib import Path
from typing import Any, Callable, Iterator

import flask

from python import chat_repository, config
from python.chat_service import ChatError, ChatService
from python.chat_storage import ChatStorage
from python.permissions import denied
from python.session import current_username, login_required

_STREAM_CHUNK_BYTES = 64 * 1024

messenger_routes = flask.Blueprint("messenger_routes", __name__)
service = ChatService(ChatStorage(config.MESSENGER_DIR))


@messenger_routes.before_request
def check_permission():
    return denied("messenger")


@messenger_routes.errorhandler(ChatError)
def handle_chat_error(error: ChatError):
    """Turns every ChatError into a JSON answer with the matching HTTP status."""
    return flask.jsonify(error=error.message, **error.extra), error.status


@messenger_routes.get("/messenger")
def messenger_page():
    """Delivers the messenger page, without login the user goes back to the login page."""
    if "username" not in flask.session:
        return flask.redirect("/")
    return flask.send_from_directory(config.HTML_DIR, "messenger.html")


@messenger_routes.get("/api/users")
@login_required
def users():
    """All users a chat can be started with."""
    return flask.jsonify(users=chat_repository.list_other_users(current_username()))


@messenger_routes.get("/api/chats")
@login_required
def chats():
    username = current_username()
    return flask.jsonify(chats=[service.describe(chat, username) for chat in service.list_chats(username)])


@messenger_routes.post("/api/chats")
@login_required
def create_chat():
    username = current_username()
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    chat = service.create_chat(username, data)
    return flask.jsonify(service.describe(chat, username)), 201


@messenger_routes.post("/api/chats/<int:chat_id>/unlock")
@login_required
def unlock_chat(chat_id: int):
    username = current_username()
    chat = service.chat_for_member(chat_id, username)
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    service.unlock(chat, username, data.get("verifier"))
    return flask.jsonify(success=True)


@messenger_routes.delete("/api/chats/<int:chat_id>")
@login_required
def delete_chat(chat_id: int):
    """Deletes the chat for both users, with all messages and shared files."""
    chat = service.chat_for_member(chat_id, current_username())
    service.delete_chat(chat)
    return flask.jsonify(success=True)


@messenger_routes.post("/api/chats/<int:chat_id>/password")
@login_required
def change_password(chat_id: int):
    """Sets a new chat password; the browser sends all messages encrypted again with the new key."""
    username = current_username()
    chat = service.chat_for_member(chat_id, username)
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    return flask.jsonify(service.describe(service.change_password(chat, username, data), username))


@messenger_routes.get("/api/chats/<int:chat_id>/messages")
@login_required
def read_messages(chat_id: int):
    """Messages newer than the `after` time. The browser asks for them every few seconds."""
    username = current_username()
    chat = service.chat_for_member(chat_id, username)
    messages = service.read_messages(chat, flask.request.args.get("after"))
    return flask.jsonify(messages=messages, chat=service.describe(chat, username))


@messenger_routes.post("/api/chats/<int:chat_id>/messages")
@login_required
def post_message(chat_id: int):
    username = current_username()
    chat = service.chat_for_member(chat_id, username)
    data: dict[str, Any] = flask.request.get_json(silent=True) or {}
    message = service.post_message(chat, username, data.get("payload"), data.get("salt"))
    return flask.jsonify(message=message, chat=service.describe(chat, username)), 201


@messenger_routes.post("/api/chats/<int:chat_id>/files")
@login_required
def upload_file(chat_id: int):
    username = current_username()
    chat = service.chat_for_member(chat_id, username)
    upload = flask.request.files.get("file")
    if upload is None:
        return flask.jsonify(error="Keine Datei gesendet"), 400
    message = service.upload_file(chat, username, upload.filename or "", upload.stream)
    return flask.jsonify(message=message, chat=service.describe(chat, username)), 201


@messenger_routes.get("/api/chats/<int:chat_id>/files/<stored_name>")
@login_required
def download_file(chat_id: int, stored_name: str):
    """Sends a shared file. When the other user downloads it, it is deleted afterwards."""
    username = current_username()
    chat = service.chat_for_member(chat_id, username)
    download = service.prepare_download(chat, username, stored_name)
    if not download.delete_after:
        return flask.send_file(
            download.path, as_attachment=True, download_name=download.display_name, conditional=False
        )
    return _file_response_then_delete(
        download.path, download.display_name, lambda: service.discard_file(chat, stored_name)
    )


def _file_response_then_delete(path: Path, display_name: str, delete: Callable[[], None]) -> flask.Response:
    """Streams a file and deletes it afterwards.

    flask.send_file cannot be used here: it never runs callbacks registered with call_on_close.
    The generator below runs its `finally` block when the last chunk was sent and also when the
    connection breaks off, so the file is gone after every download.
    """

    def stream() -> Iterator[bytes]:
        try:
            with open(path, "rb") as handle:
                while chunk := handle.read(_STREAM_CHUNK_BYTES):
                    yield chunk
        finally:
            delete()

    mimetype = mimetypes.guess_type(display_name)[0] or "application/octet-stream"
    response = flask.Response(stream(), mimetype=mimetype)
    response.headers.set("Content-Disposition", "attachment", filename=display_name)
    response.headers.set("Content-Length", str(path.stat().st_size))
    return response

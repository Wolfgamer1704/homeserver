"""Rules of the messenger: who may do what, password attempts and size limits.

The routes in messenger.py only translate HTTP to calls of this class. The server never sees
a chat password: the browser sends a verifier derived from it, and the server stores only a hash
of that verifier. Messages of a password chat arrive as cipher text and stay cipher text.
"""
import base64
import binascii
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from python import chat_repository
from python.chat_repository import ChatCreationError, ChatRecord
from python.chat_storage import (
    POLICY_CLEANUP,
    POLICY_LOCK,
    ChatChangedError,
    ChatFullError,
    ChatLine,
    ChatStorage,
    FileNotInChatError,
    KIND_FILE,
)
from python.config import MAX_REJECTED_PASSWORDS

_SALT_BYTES = 16
_VERIFIER_LENGTH = range(20, 201)
_BASE64_TEXT = re.compile(r"[A-Za-z0-9+/]+={0,2}")


class ChatError(Exception):
    """An error that is shown to the user. Carries the HTTP status and optional extra fields."""

    status = 400

    def __init__(self, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.message = message
        self.extra = extra


class BadRequest(ChatError):
    status = 400


class NotFound(ChatError):
    status = 404


class WrongPassword(ChatError):
    status = 401


class ChatDestroyed(ChatError):
    status = 410


class ChatFull(ChatError):
    status = 413


class Conflict(ChatError):
    status = 409


@dataclass(frozen=True)
class Download:
    """A shared file that is about to be sent."""

    path: Path
    display_name: str
    delete_after: bool  # True when the downloading user is not the sender


class ChatService:
    """All actions of the messenger. One instance works on one messenger directory."""

    def __init__(self, storage: ChatStorage) -> None:
        self._storage = storage
        self._hasher = PasswordHasher()
        # Makes "check the chat, then change it" one step for messages, password change and delete
        self._lock = threading.RLock()

    # ---------- chats ----------

    def create_chat(self, creator: str, data: dict[str, Any]) -> ChatRecord:
        """Creates a chat and its folder. `salt` and `verifier` are both set (password chat) or both missing."""
        partner = data.get("partner")
        policy = data.get("full_policy")
        salt = data.get("salt")
        verifier = data.get("verifier")

        if not isinstance(partner, str) or partner == creator or not chat_repository.user_exists(partner):
            raise BadRequest("Ungültiger Chatpartner")
        if policy not in (POLICY_LOCK, POLICY_CLEANUP):
            raise BadRequest("Ungültige Einstellung für volle Chats")
        if (salt is None) != (verifier is None):
            raise BadRequest("Salt und Prüfwert gehören zusammen")
        if salt is not None:
            self._check_salt(salt)
            self._check_verifier(verifier)

        verifier_hash = None if verifier is None else self._hasher.hash(verifier)
        try:
            chat = chat_repository.create_chat(creator, partner, policy, salt, verifier_hash)
        except ChatCreationError:
            raise ChatError("Der Chat konnte nicht angelegt werden, bitte noch einmal versuchen")
        try:
            self._storage.create_chat_folder(chat.folder_name)
        except (OSError, ValueError):
            # Without a folder the chat is useless, so the row is removed again
            chat_repository.delete_chat(chat.id)
            raise ChatError("Der Chat-Ordner konnte nicht angelegt werden")
        return chat

    def delete_chat(self, chat: ChatRecord) -> None:
        """Deletes the chat with all messages and shared files for both users. This cannot be undone."""
        with self._lock:
            chat = self._fresh(chat)
            try:
                trash = self._storage.trash_chat_folder(chat.folder_name)
            except OSError:
                raise ChatError("Der Chat konnte nicht gelöscht werden")
            try:
                chat_repository.delete_chat(chat.id)
            except Exception:
                self._storage.restore_chat_folder(trash, chat.folder_name)
                raise
            self._storage.purge(trash)

    def change_password(self, chat: ChatRecord, username: str, data: dict[str, Any]) -> ChatRecord:
        """Sets a new password. The browser has already encrypted every message again with the new key.

        `current_verifier` proves the old password (counted like at opening the chat; a chat without password
        needs none). `salt` and `verifier` belong to the new password. `messages` holds the new text of every
        message as {"time", "payload"}.
        """
        with self._lock:
            chat = self._fresh(chat)
            self._require_alive(chat)
            if chat.encrypted:
                self.unlock(chat, username, data.get("current_verifier"))
            salt, verifier = data.get("salt"), data.get("verifier")
            self._check_salt(salt)
            self._check_verifier(verifier)
            payloads = self._parse_payloads(data.get("messages"))
            old_salt, old_hash = chat.salt, chat.verifier_hash
            new_hash = self._hasher.hash(verifier)
            try:
                self._storage.rewrite_message_payloads(
                    chat.folder_name,
                    payloads,
                    commit=lambda: chat_repository.update_password(chat.id, salt, new_hash),
                    undo=lambda: chat_repository.update_password(chat.id, old_salt, old_hash),
                )
            except ChatChangedError:
                raise Conflict("Der Chat hat sich währenddessen geändert, bitte noch einmal versuchen")
            except ChatFullError:
                raise ChatFull("Der Chat wäre nach dem Verschlüsseln größer als erlaubt")
            chat_repository.reset_all_failed_attempts(chat.id)
            return self._fresh(chat)

    def list_chats(self, username: str) -> list[ChatRecord]:
        return chat_repository.list_chats(username)

    def chat_for_member(self, chat_id: int, username: str) -> ChatRecord:
        """The chat, or NotFound. A chat of other users is reported as missing, not as forbidden."""
        chat = chat_repository.get_chat(chat_id)
        if chat is None or not chat.is_member(username):
            raise NotFound("Chat nicht gefunden")
        return chat

    def describe(self, chat: ChatRecord, username: str) -> dict[str, Any]:
        """The chat as sent to the browser."""
        limits = self._storage.limits
        used = 0 if chat.destroyed else self._storage.used_bytes(chat.folder_name)
        return {
            "id": chat.id,
            "number": chat.number,
            "partner": chat.partner_of(username),
            "encrypted": chat.encrypted,
            "salt": chat.salt,
            "full_policy": chat.full_policy,
            "destroyed": chat.destroyed,
            "used_bytes": used,
            "max_bytes": limits.max_bytes,
            "cleanup_target_bytes": limits.cleanup_target_bytes,
            "warn": used >= limits.warn_bytes,
            "locked": chat.full_policy == POLICY_LOCK and used >= limits.max_bytes,
        }

    # ---------- password ----------

    def unlock(self, chat: ChatRecord, username: str, verifier: Any) -> None:
        """Checks the password verifier. The first rejected passwords only count, the next one destroys the chat."""
        self._require_alive(chat)
        if not chat.encrypted:
            return
        if isinstance(verifier, str) and self._verifier_matches(chat, verifier):
            chat_repository.reset_failed_attempts(chat.id, username)
            return
        failed = chat_repository.register_failed_attempt(chat.id, username)
        if failed > MAX_REJECTED_PASSWORDS:
            self._storage.corrupt_chat_text(chat.folder_name)
            chat_repository.mark_destroyed(chat.id)
            raise ChatDestroyed("Das Passwort war zu oft falsch. Der Chat wurde zerstört.")
        remaining = MAX_REJECTED_PASSWORDS - failed
        raise WrongPassword(
            "Falsches Passwort", failed_attempts=failed, rejections_left=remaining, last_chance=remaining == 0
        )

    # ---------- messages and files ----------

    def read_messages(self, chat: ChatRecord, after: str | None) -> list[dict[str, Any]]:
        self._require_alive(chat)
        lines = self._storage.read_lines(chat.folder_name, after)
        return [self._line_to_dict(chat, line) for line in lines]

    def post_message(self, chat: ChatRecord, username: str, payload: Any, salt: Any) -> dict[str, Any]:
        """Appends a message. `salt` is the salt of the password the browser encrypted with (None without password).

        It must be the salt of the chat right now: after a password change, a browser that still has the old
        key is refused, so no text that nobody can read ends up in the chat.
        """
        with self._lock:
            chat = self._fresh(chat)
            self._require_alive(chat)
            if salt != chat.salt:
                raise Conflict("Das Passwort dieses Chats wurde geändert. Bitte den Chat neu öffnen.")
            if not isinstance(payload, str) or payload == "":
                raise BadRequest("Die Nachricht ist leer")
            if chat.encrypted and not _BASE64_TEXT.fullmatch(payload):
                raise BadRequest("Nachrichten eines Passwort-Chats müssen verschlüsselt sein")
            try:
                line = self._storage.add_message(chat.folder_name, username, payload, chat.full_policy)
            except ChatFullError:
                raise ChatFull("Der Chat ist voll")
            return self._line_to_dict(chat, line)

    def upload_file(self, chat: ChatRecord, username: str, file_name: str, source: BinaryIO) -> dict[str, Any]:
        self._require_alive(chat)
        if not file_name:
            raise BadRequest("Die Datei hat keinen Namen")
        try:
            line = self._storage.add_file(chat.folder_name, username, file_name, source, chat.full_policy)
        except ChatFullError:
            raise ChatFull("Der Chat ist voll")
        return self._line_to_dict(chat, line)

    def prepare_download(self, chat: ChatRecord, username: str, stored_name: str) -> Download:
        """Finds a shared file. It is deleted after the download unless the sender downloads it."""
        self._require_alive(chat)
        line = self._storage.find_file_line(chat.folder_name, stored_name)
        if line is None:
            raise NotFound("Datei nicht gefunden")
        try:
            path = self._storage.file_path(chat.folder_name, stored_name)
        except FileNotInChatError:
            raise NotFound("Die Datei wurde schon heruntergeladen")
        return Download(path, line.original_file_name, delete_after=line.sender != username)

    def discard_file(self, chat: ChatRecord, stored_name: str) -> None:
        self._storage.delete_file(chat.folder_name, stored_name)

    # ---------- internals ----------

    def _line_to_dict(self, chat: ChatRecord, line: ChatLine) -> dict[str, Any]:
        result: dict[str, Any] = {"time": line.time, "sender": line.sender, "kind": line.kind}
        if line.kind == KIND_FILE:
            result["file_id"] = line.stored_file_name
            result["file_name"] = line.original_file_name
            result["available"] = self._storage.file_exists(chat.folder_name, line.stored_file_name)
        else:
            result["text"] = line.payload
        return result

    @staticmethod
    def _fresh(chat: ChatRecord) -> ChatRecord:
        """The chat as it is in the database now (it may have been changed or deleted since it was loaded)."""
        current = chat_repository.get_chat(chat.id)
        if current is None:
            raise NotFound("Chat nicht gefunden")
        return current

    @staticmethod
    def _parse_payloads(messages: Any) -> dict[str, str]:
        """Turns [{"time", "payload"}, ...] into {time: payload}. Every new text must be cipher text."""
        if not isinstance(messages, list):
            raise BadRequest("Nachrichten fehlen")
        payloads: dict[str, str] = {}
        for entry in messages:
            time = entry.get("time") if isinstance(entry, dict) else None
            payload = entry.get("payload") if isinstance(entry, dict) else None
            if not isinstance(time, str) or not isinstance(payload, str) or not _BASE64_TEXT.fullmatch(payload):
                raise BadRequest("Ungültige Nachricht")
            if time in payloads:
                raise BadRequest("Doppelte Nachricht")
            payloads[time] = payload
        return payloads

    @staticmethod
    def _require_alive(chat: ChatRecord) -> None:
        if chat.destroyed:
            raise ChatDestroyed("Dieser Chat wurde zerstört.")

    def _verifier_matches(self, chat: ChatRecord, verifier: str) -> bool:
        try:
            return self._hasher.verify(chat.verifier_hash, verifier)
        except (VerifyMismatchError, InvalidHashError):
            return False

    @staticmethod
    def _check_salt(salt: Any) -> None:
        try:
            decoded = base64.b64decode(salt, validate=True) if isinstance(salt, str) else b""
        except binascii.Error:
            decoded = b""
        if len(decoded) != _SALT_BYTES:
            raise BadRequest("Ungültiger Salt")

    @staticmethod
    def _check_verifier(verifier: Any) -> None:
        if not isinstance(verifier, str) or len(verifier) not in _VERIFIER_LENGTH or not _BASE64_TEXT.fullmatch(verifier):
            raise BadRequest("Ungültiger Prüfwert")

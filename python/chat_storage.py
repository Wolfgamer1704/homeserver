"""File system part of the messenger.

Every chat owns one folder below the messenger directory:

    <messenger dir>/<creator>_<recipient>_<number>/
        chat.txt     one line per message, see ChatLine
        <32 hex>     shared files, deleted after the other user has downloaded them

Uploads are first written to <messenger dir>/.uploads so that a half written file never
counts towards the size of a chat.
"""
import os
import re
import shutil
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import BinaryIO, Callable

from python.config import DEFAULT_LIMITS, ChatLimits

CHAT_FILE_NAME = "chat.txt"
UPLOAD_DIR_NAME = ".uploads"

KIND_MESSAGE = "m"
KIND_FILE = "f"

POLICY_LOCK = "lock"
POLICY_CLEANUP = "cleanup"

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"
_STORED_FILE_NAME = re.compile(r"[0-9a-f]{32}")
_ESCAPES = {"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r"}
_UNESCAPES = {"\\": "\\", "t": "\t", "n": "\n", "r": "\r"}
_TAIL_BYTES = 8192


class ChatFullError(Exception):
    """The new content does not fit into the chat (and the chat may not delete old content)."""


class ChatChangedError(Exception):
    """The chat got new or removed messages while the browser prepared a change. The browser must start again."""


class UnsafePathError(ValueError):
    """A folder name would leave the messenger directory."""


class FileNotInChatError(Exception):
    """The requested shared file does not exist (any more)."""


def escape_field(value: str) -> str:
    """Hides backslash, tab and line breaks so that a field never breaks the line format."""
    return "".join(_ESCAPES.get(char, char) for char in value)


def unescape_field(value: str) -> str:
    """Reverses escape_field."""
    return re.sub(r"\\(.)", lambda match: _UNESCAPES.get(match.group(1), match.group(0)), value)


@dataclass(frozen=True)
class ChatLine:
    """One line of chat.txt: time, sender, kind and payload separated by tabs.

    kind "m": payload is the message text (plain text, or base64 cipher text in a password chat).
    kind "f": payload is "<stored file name>|<original file name>".
    """

    time: str
    sender: str
    kind: str
    payload: str

    def to_text(self) -> str:
        """The line as written to chat.txt, without the trailing line break."""
        return "\t".join(escape_field(part) for part in (self.time, self.sender, self.kind, self.payload))

    @property
    def size_bytes(self) -> int:
        """Bytes the line needs in chat.txt, including the line break."""
        return len(self.to_text().encode("utf-8")) + 1

    @property
    def stored_file_name(self) -> str:
        """Name of the shared file inside the chat folder (file lines only)."""
        return self.payload.split("|", 1)[0]

    @property
    def original_file_name(self) -> str:
        """Name of the shared file as the sender had it (file lines only)."""
        return self.payload.split("|", 1)[1]


def parse_line(text: str) -> ChatLine | None:
    """Turns one line of chat.txt into a ChatLine, None if the line is damaged."""
    parts = text.split("\t")
    if len(parts) != 4:
        return None
    time, sender, kind, payload = (unescape_field(part) for part in parts)
    if kind not in (KIND_MESSAGE, KIND_FILE):
        return None
    if kind == KIND_FILE and "|" not in payload:
        return None
    return ChatLine(time, sender, kind, payload)


def _format_time(moment: datetime) -> str:
    return moment.strftime(_TIME_FORMAT)


class ChatStorage:
    """Reads and writes the chat folders. All changes are serialized with one lock."""

    def __init__(self, root: Path, limits: ChatLimits = DEFAULT_LIMITS) -> None:
        self._root = root.resolve()
        self._limits = limits
        self._lock = threading.RLock()
        self._upload_dir = self._root / UPLOAD_DIR_NAME
        self._upload_dir.mkdir(parents=True, exist_ok=True)

    @property
    def limits(self) -> ChatLimits:
        return self._limits

    # ---------- folders ----------

    def chat_dir(self, folder_name: str) -> Path:
        """Path of a chat folder. Refuses names that could point outside the messenger directory."""
        if folder_name in ("", ".", "..") or any(char in folder_name for char in "/\\\0"):
            raise UnsafePathError(folder_name)
        path = (self._root / folder_name).resolve()
        if path.parent != self._root:
            raise UnsafePathError(folder_name)
        return path

    def create_chat_folder(self, folder_name: str) -> None:
        """Creates the folder and an empty chat.txt. Fails if the folder already exists."""
        folder = self.chat_dir(folder_name)
        folder.mkdir()
        (folder / CHAT_FILE_NAME).touch()

    def remove_chat_folder(self, folder_name: str) -> None:
        """Removes a chat folder completely (used to undo a chat that could not be created)."""
        shutil.rmtree(self.chat_dir(folder_name), ignore_errors=True)

    def trash_chat_folder(self, folder_name: str) -> Path | None:
        """Moves a chat folder out of the way in one step (a rename). None if the folder does not exist.

        Deleting a chat is done in two parts, so that a failure never leaves a chat without its folder:
        trash the folder, delete the database row, then purge the trash (or restore the folder).
        """
        with self._lock:
            folder = self.chat_dir(folder_name)
            if not folder.is_dir():
                return None
            trash = self._root / f".deleted-{uuid.uuid4().hex}"
            os.replace(folder, trash)
            return trash

    def restore_chat_folder(self, trash: Path | None, folder_name: str) -> None:
        """Undoes trash_chat_folder."""
        if trash is not None:
            with self._lock:
                os.replace(trash, self.chat_dir(folder_name))

    def purge(self, trash: Path | None) -> None:
        """Deletes a trashed chat folder with everything in it."""
        if trash is not None:
            shutil.rmtree(trash, ignore_errors=True)

    def used_bytes(self, folder_name: str) -> int:
        """Size of the chat text plus all shared files of the chat."""
        folder = self.chat_dir(folder_name)
        return sum(entry.stat().st_size for entry in folder.iterdir() if entry.is_file())

    # ---------- reading ----------

    def read_lines(self, folder_name: str, after: str | None = None) -> list[ChatLine]:
        """All readable lines of the chat, optionally only those with a time after `after`."""
        path = self.chat_dir(folder_name) / CHAT_FILE_NAME
        lines: list[ChatLine] = []
        with open(path, encoding="utf-8", errors="replace", newline="\n") as handle:
            for raw in handle:
                line = parse_line(raw.rstrip("\n"))
                if line is not None and (after is None or line.time > after):
                    lines.append(line)
        return lines

    def file_exists(self, folder_name: str, stored_name: str) -> bool:
        """True while the shared file has not been deleted yet."""
        if not _STORED_FILE_NAME.fullmatch(stored_name):
            return False
        return (self.chat_dir(folder_name) / stored_name).is_file()

    def file_path(self, folder_name: str, stored_name: str) -> Path:
        """Path of a shared file. Only 32 hex characters are accepted as name."""
        if not self.file_exists(folder_name, stored_name):
            raise FileNotInChatError(stored_name)
        return self.chat_dir(folder_name) / stored_name

    def find_file_line(self, folder_name: str, stored_name: str) -> ChatLine | None:
        """The chat line that announced the shared file."""
        for line in self.read_lines(folder_name):
            if line.kind == KIND_FILE and line.stored_file_name == stored_name:
                return line
        return None

    # ---------- writing ----------

    def add_message(self, folder_name: str, sender: str, payload: str, policy: str) -> ChatLine:
        """Appends a message. Raises ChatFullError if it does not fit and the chat may not clean up."""
        with self._lock:
            line = self._new_line(folder_name, sender, KIND_MESSAGE, payload)
            self._make_room(folder_name, line.size_bytes, policy)
            self._append(folder_name, line)
            return line

    def add_file(self, folder_name: str, sender: str, original_name: str, source: BinaryIO, policy: str) -> ChatLine:
        """Stores an uploaded file in the chat folder and appends the line that announces it."""
        stored_name = uuid.uuid4().hex
        upload = self._upload_dir / stored_name
        with open(upload, "wb") as target:
            shutil.copyfileobj(source, target)
        try:
            with self._lock:
                line = self._new_line(folder_name, sender, KIND_FILE, f"{stored_name}|{original_name}")
                self._make_room(folder_name, upload.stat().st_size + line.size_bytes, policy)
                os.replace(upload, self.chat_dir(folder_name) / stored_name)
                self._append(folder_name, line)
                return line
        except BaseException:
            upload.unlink(missing_ok=True)
            raise

    def rewrite_message_payloads(
        self,
        folder_name: str,
        payloads: dict[str, str],
        commit: Callable[[], None],
        undo: Callable[[], None],
    ) -> None:
        """Replaces the text of every message by new text (used when the chat password changes).

        `payloads` maps the time of each message line to its new text. It must contain exactly the messages
        that are in the chat now, otherwise ChatChangedError is raised and nothing changes. Time, sender and
        shared files stay as they are. `commit` stores the matching change in the database; it runs before the
        new chat.txt replaces the old one, and `undo` takes it back if that last step fails.
        """
        with self._lock:
            lines = self.read_lines(folder_name)
            if {line.time for line in lines if line.kind == KIND_MESSAGE} != set(payloads):
                raise ChatChangedError()
            new_lines = [
                ChatLine(line.time, line.sender, line.kind, payloads[line.time]) if line.kind == KIND_MESSAGE else line
                for line in lines
            ]
            path = self.chat_dir(folder_name) / CHAT_FILE_NAME
            files_bytes = self.used_bytes(folder_name) - path.stat().st_size
            if files_bytes + sum(line.size_bytes for line in new_lines) > self._limits.max_bytes:
                raise ChatFullError()
            draft = path.with_name(CHAT_FILE_NAME + ".new")
            self._write_lines(draft, new_lines)
            try:
                commit()
                try:
                    os.replace(draft, path)
                except BaseException:
                    undo()
                    raise
            except BaseException:
                draft.unlink(missing_ok=True)
                raise

    def delete_file(self, folder_name: str, stored_name: str) -> None:
        """Deletes a shared file, does nothing if it is already gone."""
        if _STORED_FILE_NAME.fullmatch(stored_name):
            (self.chat_dir(folder_name) / stored_name).unlink(missing_ok=True)

    def corrupt_chat_text(self, folder_name: str) -> None:
        """Overwrites chat.txt with random bytes of the same size. This cannot be undone."""
        with self._lock:
            path = self.chat_dir(folder_name) / CHAT_FILE_NAME
            size = max(path.stat().st_size, 64)
            path.write_bytes(os.urandom(size))

    # ---------- internals ----------

    def _new_line(self, folder_name: str, sender: str, kind: str, payload: str) -> ChatLine:
        """Builds a line with a time that is later than the time of the last line."""
        now = datetime.now(timezone.utc)
        last = self._last_time(folder_name)
        if last is not None:
            latest = datetime.strptime(last, _TIME_FORMAT).replace(tzinfo=timezone.utc)
            if latest >= now:
                now = latest + timedelta(microseconds=1)
        return ChatLine(_format_time(now), sender, kind, payload)

    def _last_time(self, folder_name: str) -> str | None:
        """Time of the last readable line. Only the end of the file is read."""
        path = self.chat_dir(folder_name) / CHAT_FILE_NAME
        size = path.stat().st_size
        with open(path, "rb") as handle:
            handle.seek(max(0, size - _TAIL_BYTES))
            tail = handle.read().decode("utf-8", errors="replace")
        for raw in reversed(tail.split("\n")):
            line = parse_line(raw)
            if line is not None:
                return line.time
        return None

    def _append(self, folder_name: str, line: ChatLine) -> None:
        path = self.chat_dir(folder_name) / CHAT_FILE_NAME
        with open(path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(line.to_text() + "\n")

    def _make_room(self, folder_name: str, needed_bytes: int, policy: str) -> None:
        """Makes sure `needed_bytes` fit into the chat, deleting the oldest content if the chat may."""
        limits = self._limits
        if self.used_bytes(folder_name) + needed_bytes <= limits.max_bytes:
            return
        # Check before deleting anything: old content is never deleted for something that cannot fit anyway
        if policy != POLICY_CLEANUP or needed_bytes > limits.max_bytes:
            raise ChatFullError()
        target = min(limits.cleanup_target_bytes, limits.max_bytes - needed_bytes)
        self._delete_oldest_until(folder_name, target)
        if self.used_bytes(folder_name) + needed_bytes > limits.max_bytes:
            raise ChatFullError()

    def _delete_oldest_until(self, folder_name: str, target_bytes: int) -> None:
        """Deletes the oldest lines (and their shared files) until the chat is not larger than the target."""
        lines = self.read_lines(folder_name)
        used = self.used_bytes(folder_name)
        removed = 0
        while removed < len(lines) and used > target_bytes:
            line = lines[removed]
            used -= line.size_bytes
            if line.kind == KIND_FILE:
                used -= self._delete_file_counting(folder_name, line.stored_file_name)
            removed += 1
        self._rewrite(folder_name, lines[removed:])

    def _delete_file_counting(self, folder_name: str, stored_name: str) -> int:
        """Deletes a shared file and returns how many bytes that freed."""
        if not self.file_exists(folder_name, stored_name):
            return 0
        path = self.chat_dir(folder_name) / stored_name
        size = path.stat().st_size
        path.unlink(missing_ok=True)
        return size

    def _rewrite(self, folder_name: str, lines: list[ChatLine]) -> None:
        """Replaces chat.txt by the given lines. The new file is complete before it replaces the old one."""
        path = self.chat_dir(folder_name) / CHAT_FILE_NAME
        draft = path.with_name(CHAT_FILE_NAME + ".new")
        self._write_lines(draft, lines)
        os.replace(draft, path)

    @staticmethod
    def _write_lines(path: Path, lines: list[ChatLine]) -> None:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            for line in lines:
                handle.write(line.to_text() + "\n")

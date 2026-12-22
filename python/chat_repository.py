"""Database access of the messenger: chats, their password verifier and failed password attempts."""
from dataclasses import dataclass

import psycopg
from psycopg.errors import UniqueViolation

from python import util

_COLUMNS = "id, number, creator, recipient, folder_name, salt, verifier_hash, full_policy, destroyed"
# A second request may take the same chat number at the same moment; the unique key then rejects it
_CREATE_RETRIES = 5


class ChatCreationError(Exception):
    """No free chat number could be reserved."""


@dataclass(frozen=True)
class ChatRecord:
    """One row of the chats table."""

    id: int
    number: int
    creator: str
    recipient: str
    folder_name: str
    salt: str | None
    verifier_hash: str | None
    full_policy: str
    destroyed: bool

    @property
    def encrypted(self) -> bool:
        """True for a chat with password. Its messages are cipher text for the server."""
        return self.verifier_hash is not None

    def is_member(self, username: str) -> bool:
        return username in (self.creator, self.recipient)

    def partner_of(self, username: str) -> str:
        return self.recipient if username == self.creator else self.creator


def _to_record(row: tuple) -> ChatRecord:
    return ChatRecord(*row)


def list_other_users(username: str) -> list[str]:
    """Profile names of all users except the given one, sorted."""
    with psycopg.connect(util.get_url()) as connection:
        rows = connection.execute(
            "SELECT profilename FROM users WHERE profilename <> %s ORDER BY profilename", (username,)
        ).fetchall()
    return [row[0] for row in rows]


def user_exists(username: str) -> bool:
    with psycopg.connect(util.get_url()) as connection:
        row = connection.execute("SELECT 1 FROM users WHERE profilename = %s", (username,)).fetchone()
    return row is not None


def create_chat(
    creator: str, recipient: str, full_policy: str, salt: str | None, verifier_hash: str | None
) -> ChatRecord:
    """Creates the chat row with the next free number of the pair (0, 1, 2, ... in any direction)."""
    pair_key = "_".join(sorted((creator, recipient)))
    for _ in range(_CREATE_RETRIES):
        try:
            with psycopg.connect(util.get_url()) as connection:
                number = connection.execute(
                    "SELECT COALESCE(MAX(number) + 1, 0) FROM chats WHERE pair_key = %s", (pair_key,)
                ).fetchone()[0]
                row = connection.execute(
                    "INSERT INTO chats (pair_key, number, creator, recipient, folder_name, salt, verifier_hash, "
                    f"full_policy) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING {_COLUMNS}",
                    (pair_key, number, creator, recipient, f"{creator}_{recipient}_{number}",
                     salt, verifier_hash, full_policy),
                ).fetchone()
            return _to_record(row)
        except UniqueViolation:
            continue
    raise ChatCreationError()


def delete_chat(chat_id: int) -> None:
    with psycopg.connect(util.get_url()) as connection:
        connection.execute("DELETE FROM chats WHERE id = %s", (chat_id,))


def get_chat(chat_id: int) -> ChatRecord | None:
    with psycopg.connect(util.get_url()) as connection:
        row = connection.execute(f"SELECT {_COLUMNS} FROM chats WHERE id = %s", (chat_id,)).fetchone()
    return None if row is None else _to_record(row)


def list_chats(username: str) -> list[ChatRecord]:
    """All chats the user takes part in, oldest first."""
    with psycopg.connect(util.get_url()) as connection:
        rows = connection.execute(
            f"SELECT {_COLUMNS} FROM chats WHERE creator = %s OR recipient = %s ORDER BY id", (username, username)
        ).fetchall()
    return [_to_record(row) for row in rows]


def register_failed_attempt(chat_id: int, username: str) -> int:
    """Counts one more wrong password of this user in this chat and returns the new total."""
    with psycopg.connect(util.get_url()) as connection:
        return connection.execute(
            "INSERT INTO chat_failed_attempts (chat_id, username, failed_attempts) VALUES (%s, %s, 1) "
            "ON CONFLICT (chat_id, username) DO UPDATE "
            "SET failed_attempts = chat_failed_attempts.failed_attempts + 1 RETURNING failed_attempts",
            (chat_id, username),
        ).fetchone()[0]


def reset_failed_attempts(chat_id: int, username: str) -> None:
    with psycopg.connect(util.get_url()) as connection:
        connection.execute(
            "DELETE FROM chat_failed_attempts WHERE chat_id = %s AND username = %s", (chat_id, username)
        )


def reset_all_failed_attempts(chat_id: int) -> None:
    """Gives every user of the chat a clean start (used after the password was changed)."""
    with psycopg.connect(util.get_url()) as connection:
        connection.execute("DELETE FROM chat_failed_attempts WHERE chat_id = %s", (chat_id,))


def update_password(chat_id: int, salt: str | None, verifier_hash: str | None) -> None:
    """Stores the salt and the verifier hash of a new chat password (both None = chat without password)."""
    with psycopg.connect(util.get_url()) as connection:
        connection.execute(
            "UPDATE chats SET salt = %s, verifier_hash = %s WHERE id = %s", (salt, verifier_hash, chat_id)
        )


def mark_destroyed(chat_id: int) -> None:
    with psycopg.connect(util.get_url()) as connection:
        connection.execute("UPDATE chats SET destroyed = TRUE WHERE id = %s", (chat_id,))

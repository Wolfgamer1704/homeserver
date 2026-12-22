"""Messenger tables and the rule that profile names contain no underscore

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Chat folders are named <creator>_<recipient>_<number>, so "_" is not allowed in profile names.
    # NOT VALID: the rule applies to new and changed rows only. Users that already exist on the
    # server are not checked, so this migration cannot fail because of old data.
    op.execute(
        """
        ALTER TABLE users
        ADD CONSTRAINT users_profilename_no_underscore
        CHECK (position('_' in profilename) = 0) NOT VALID
        """
    )
    # No foreign keys to users on purpose: the real users table on the server may differ from init.sql.
    op.execute(
        """
        CREATE TABLE chats (
            id            SERIAL PRIMARY KEY,
            pair_key      TEXT NOT NULL,   -- both profile names sorted: one counter per pair, any direction
            number        INTEGER NOT NULL, -- 0 = first chat of the pair, 1 = second, ...
            creator       TEXT NOT NULL,
            recipient     TEXT NOT NULL,
            folder_name   TEXT NOT NULL UNIQUE, -- creator_recipient_number
            salt          TEXT,            -- base64 salt for the browser key derivation, NULL = plain text chat
            verifier_hash TEXT,            -- Argon2 hash of the password verifier, NULL = plain text chat
            full_policy   TEXT NOT NULL CHECK (full_policy IN ('lock', 'cleanup')),
            destroyed     BOOLEAN NOT NULL DEFAULT FALSE,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (pair_key, number),
            CHECK (creator <> recipient),
            CHECK ((salt IS NULL) = (verifier_hash IS NULL))
        )
        """
    )
    op.execute(
        """
        CREATE TABLE chat_failed_attempts (
            chat_id         INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
            username        TEXT NOT NULL,
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, username)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS chat_failed_attempts")
    op.execute("DROP TABLE IF EXISTS chats")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_profilename_no_underscore")

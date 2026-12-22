"""Tabelle users mit den Benutzern des Logins

Ersetzt init.sql. IF NOT EXISTS, damit die Migration auch auf einer Datenbank läuft,
in der die Tabelle schon von init.sql angelegt wurde (zum Beispiel auf dem Server).

Revision ID: 0001
Revises:
Create Date: 2026-12-21
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id          SERIAL PRIMARY KEY,
            profilename TEXT NOT NULL UNIQUE,
            passwort    TEXT NOT NULL, -- Argon2-Hash, nie Klartext
            vorname     TEXT,
            nachname    TEXT
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS users")

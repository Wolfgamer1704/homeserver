"""Which user may see and use which icon of the home page

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-28
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Only changed boxes are stored. Without a row the default in python/permissions.py applies.
    op.execute(
        """
        CREATE TABLE service_permissions (
            username TEXT NOT NULL,
            service  TEXT NOT NULL,
            allowed  BOOLEAN NOT NULL,
            PRIMARY KEY (username, service)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS service_permissions")

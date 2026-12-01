"""gateway module: authentication and rate-limit ownership skeleton.

Revision ID: 0001
Revises:
"""

from __future__ import annotations

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA IF NOT EXISTS gateway",
    """
    CREATE TABLE gateway.api_client (
        client_id text PRIMARY KEY,
        display_name text NOT NULL,
        role text NOT NULL CHECK (role IN ('viewer','supervisor','controller','QA','manager','admin')),
        enabled boolean NOT NULL DEFAULT true,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS gateway CASCADE")

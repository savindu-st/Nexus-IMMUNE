"""ops module: worker cursor and dead-letter placeholders.

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA IF NOT EXISTS ops",
    """
    CREATE TABLE ops.worker_cursor (
        consumer_id text NOT NULL,
        run_id text NOT NULL,
        last_offset bigint NOT NULL DEFAULT 0 CHECK (last_offset >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (consumer_id, run_id)
    )
    """,
    """
    CREATE TABLE ops.dead_letter (
        dead_letter_id bigint GENERATED ALWAYS AS IDENTITY,
        run_id text NOT NULL,
        event_offset bigint,
        reason_code text NOT NULL,
        payload_sha256 bytea NOT NULL CHECK (octet_length(payload_sha256) = 32),
        created_at timestamptz NOT NULL DEFAULT now(),
        resolved_at timestamptz,
        PRIMARY KEY (run_id, dead_letter_id)
    )
    """,
    """
    CREATE INDEX dead_letter_open_idx
        ON ops.dead_letter (run_id, created_at)
        WHERE resolved_at IS NULL
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS ops CASCADE")

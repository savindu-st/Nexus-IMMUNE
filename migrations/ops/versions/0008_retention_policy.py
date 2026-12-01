"""ops module: retention metadata placeholder (E10).

Raw events are retained for 90 days by default and archived before deletion. The policy row
is metadata; the archive-before-delete job lands with Phase 8. The check constraint already
forbids configuring ``event_log`` retention without archive-before-delete.

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

STATEMENTS = [
    """
    CREATE TABLE ops.retention_policy (
        dataset text PRIMARY KEY,
        retain_days integer NOT NULL CHECK (retain_days > 0),
        archive_before_delete boolean NOT NULL DEFAULT true,
        updated_at timestamptz NOT NULL DEFAULT now(),
        CHECK (dataset <> 'event_log' OR archive_before_delete)
    )
    """,
    """
    INSERT INTO ops.retention_policy (dataset, retain_days, archive_before_delete)
    VALUES ('raw_event', 90, true)
    ON CONFLICT (dataset) DO NOTHING
    """,
    "GRANT SELECT ON ops.retention_policy TO immune_app",
    "GRANT SELECT ON ops.retention_policy TO immune_readonly",
    "GRANT SELECT ON ops.retention_policy TO immune_audit",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ops.retention_policy")

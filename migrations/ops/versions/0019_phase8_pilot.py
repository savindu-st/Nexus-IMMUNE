"""Phase 8 pilot ledger: audit anchors, projection pointer and new drill types.

Revision ID: 0019
Revises: 0018

The audit anchor table is strictly append-only. The application role may read it; only the
audit role may append. Verification results are recorded as append-only ``ops.recovery_drill``
rows, never by changing an anchor. The projection pointer is a logical maintenance-window
pointer; it does not claim zero downtime and never deletes event or truth data.
"""

from __future__ import annotations

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

STATEMENTS = [
    # ------------------------------------------------------------ recovery drill types
    """
    ALTER TABLE ops.recovery_drill
        DROP CONSTRAINT IF EXISTS recovery_drill_drill_type_check
    """,
    """
    ALTER TABLE ops.recovery_drill
        ADD CONSTRAINT recovery_drill_drill_type_check CHECK (drill_type IN
            ('archive_restore','dlq_replay','projection_rebuild','replay_equality',
             'retention','projection_swap','audit_anchor','backup_restore'))
    """,
    # ------------------------------------------------------------ audit anchor ledger
    """
    CREATE TABLE audit.anchor (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        anchor_seq bigint NOT NULL CHECK (anchor_seq > 0),
        head_hash text NOT NULL CHECK (head_hash ~ '^[0-9a-f]{64}$'),
        prev_anchor_hash text CHECK (prev_anchor_hash IS NULL
            OR prev_anchor_hash ~ '^[0-9a-f]{64}$'),
        anchored_at timestamptz NOT NULL,
        sink text NOT NULL CHECK (sink IN ('file','stdout','webhook')),
        external_ref text CHECK (external_ref IS NULL OR length(external_ref) <= 256),
        PRIMARY KEY (run_id, anchor_seq)
    )
    """,
    """
    CREATE INDEX anchor_run_seq_idx ON audit.anchor (run_id, anchor_seq DESC)
    """,
    """
    CREATE OR REPLACE FUNCTION audit.reject_anchor_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'ANCHOR_IMMUTABLE: audit anchors are append-only'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER anchor_append_only
        BEFORE UPDATE OR DELETE ON audit.anchor
        FOR EACH ROW EXECUTE FUNCTION audit.reject_anchor_change()
    """,
    "GRANT SELECT, INSERT ON audit.anchor TO immune_audit",
    "GRANT SELECT ON audit.anchor TO immune_app",
    "GRANT SELECT ON audit.anchor TO immune_readonly",
    "GRANT SELECT ON audit.anchor TO immune_eval",
    "GRANT SELECT ON audit.anchor TO immune_control_writer",
    # ------------------------------------------------------------ projection pointer
    """
    CREATE TABLE twin.projection_pointer (
        run_id text PRIMARY KEY REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        active_revision text NOT NULL,
        previous_revision text,
        state_hash text NOT NULL CHECK (state_hash ~ '^[0-9a-f]{64}$'),
        updated_at timestamptz NOT NULL
    )
    """,
    "GRANT SELECT, INSERT, UPDATE ON twin.projection_pointer TO immune_app",
    "GRANT SELECT ON twin.projection_pointer TO immune_control_writer",
    "GRANT SELECT ON twin.projection_pointer TO immune_readonly",
    "GRANT SELECT ON twin.projection_pointer TO immune_eval",
    "GRANT SELECT ON twin.projection_pointer TO immune_audit",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS twin.projection_pointer;
        DROP TRIGGER IF EXISTS anchor_append_only ON audit.anchor;
        DROP FUNCTION IF EXISTS audit.reject_anchor_change();
        DROP TABLE IF EXISTS audit.anchor;
        ALTER TABLE ops.recovery_drill
            DROP CONSTRAINT IF EXISTS recovery_drill_drill_type_check;
        ALTER TABLE ops.recovery_drill
            ADD CONSTRAINT recovery_drill_drill_type_check CHECK (drill_type IN
                ('archive_restore','dlq_replay','projection_rebuild','replay_equality',
                 'retention'));
        """
    )

"""Phase 7 recovery: dead-letter replay fields and the append-only recovery ledger.

Revision ID: 0018
Revises: 0017

Safety boundaries:

* ``ops.dead_letter`` keeps the frame fields and payload hash immutable. Only the terminal
  replay fields and ``resolved_at`` may change, and rows are never deleted.
* ``ops.recovery_drill`` is append-only. It records archive/restore, DLQ replay, projection
  rebuild, replay equality and retention evidence.
* ``immune_app`` receives SELECT/INSERT and terminal-column UPDATE only. It never receives
  DELETE on the event log, dead letters or the recovery ledger. Retention deletion uses a
  separate maintenance credential.
"""

from __future__ import annotations

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

STATEMENTS = [
    # ------------------------------------------------------------ dead-letter replay
    """
    ALTER TABLE ops.dead_letter
        ADD COLUMN replay_attempts integer NOT NULL DEFAULT 0
            CHECK (replay_attempts >= 0),
        ADD COLUMN last_replay_at timestamptz,
        ADD COLUMN resolution_code text
            CHECK (resolution_code IS NULL OR resolution_code IN
                ('replayed','already_applied','poison','manual'))
    """,
    """
    CREATE INDEX dead_letter_replay_idx
        ON ops.dead_letter (run_id, replay_attempts, created_at)
    """,
    # ------------------------------------------------------------ recovery ledger
    """
    CREATE TABLE ops.recovery_drill (
        drill_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        drill_type text NOT NULL CHECK (drill_type IN
            ('archive_restore','dlq_replay','projection_rebuild','replay_equality',
             'retention')),
        from_offset bigint CHECK (from_offset IS NULL OR from_offset >= 0),
        to_offset bigint CHECK (to_offset IS NULL OR to_offset >= 0),
        archive_id bigint,
        expected_hash text,
        actual_hash text,
        status text NOT NULL CHECK (status IN ('pass','fail','not_run')),
        reason_code text,
        started_at timestamptz NOT NULL,
        completed_at timestamptz,
        metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
        CHECK (from_offset IS NULL OR to_offset IS NULL OR to_offset >= from_offset)
    )
    """,
    """
    CREATE INDEX recovery_drill_run_type_idx
        ON ops.recovery_drill (run_id, drill_type, started_at)
    """,
    # ------------------------------------------------------------ immutability
    """
    CREATE OR REPLACE FUNCTION ops.guard_dead_letter() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'DEAD_LETTER_IMMUTABLE: dead letters cannot be deleted'
                USING ERRCODE = 'P0001';
        END IF;
        IF NEW.run_id <> OLD.run_id
           OR NEW.event_offset IS DISTINCT FROM OLD.event_offset
           OR NEW.reason_code <> OLD.reason_code
           OR NEW.payload_sha256 <> OLD.payload_sha256
           OR NEW.created_at <> OLD.created_at
           OR NEW.dead_letter_id <> OLD.dead_letter_id THEN
            RAISE EXCEPTION 'DEAD_LETTER_IMMUTABLE: only terminal replay fields may change'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER dead_letter_guard
        BEFORE UPDATE OR DELETE ON ops.dead_letter
        FOR EACH ROW EXECUTE FUNCTION ops.guard_dead_letter()
    """,
    """
    CREATE OR REPLACE FUNCTION ops.reject_recovery_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'RECOVERY_LEDGER_APPEND_ONLY: recovery drill records are immutable'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER recovery_drill_append_only
        BEFORE UPDATE OR DELETE ON ops.recovery_drill
        FOR EACH ROW EXECUTE FUNCTION ops.reject_recovery_change()
    """,
    # ------------------------------------------------------------ grants
    """
    GRANT SELECT, INSERT ON ops.dead_letter TO immune_app
    """,
    """
    GRANT UPDATE (resolved_at, replay_attempts, last_replay_at, resolution_code)
        ON ops.dead_letter TO immune_app
    """,
    """
    GRANT SELECT, INSERT ON ops.recovery_drill TO immune_app
    """,
    "GRANT USAGE ON SCHEMA ops TO immune_audit",
    "GRANT SELECT ON ops.recovery_drill TO immune_readonly",
    "GRANT SELECT ON ops.recovery_drill TO immune_audit",
    "GRANT SELECT ON ops.recovery_drill TO immune_eval",
    "GRANT SELECT ON ops.dead_letter TO immune_readonly",
    "GRANT SELECT ON ops.dead_letter TO immune_audit",
    "GRANT SELECT ON ops.dead_letter TO immune_eval",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS recovery_drill_append_only ON ops.recovery_drill;
        DROP TRIGGER IF EXISTS dead_letter_guard ON ops.dead_letter;
        DROP FUNCTION IF EXISTS ops.reject_recovery_change();
        DROP FUNCTION IF EXISTS ops.guard_dead_letter();
        DROP TABLE IF EXISTS ops.recovery_drill;
        DROP INDEX IF EXISTS ops.dead_letter_replay_idx;
        ALTER TABLE ops.dead_letter
            DROP COLUMN IF EXISTS resolution_code,
            DROP COLUMN IF EXISTS last_replay_at,
            DROP COLUMN IF EXISTS replay_attempts;
        """
    )

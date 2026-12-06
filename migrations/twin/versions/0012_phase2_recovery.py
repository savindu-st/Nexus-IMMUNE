"""Phase 2 recovery, correction audit, evidence basis and metrics (D2.6-D2.12).

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

STATEMENTS = [
    # Canonical snapshot checkpoint (RC2).
    "ALTER TABLE ingestion.state_snapshot ADD COLUMN state_hash_version text NOT NULL DEFAULT 'twin.v1'",
    "ALTER TABLE ingestion.state_snapshot ADD COLUMN last_canonical_key text",
    "ALTER TABLE ingestion.state_snapshot ADD COLUMN canonical_occurred_at timestamptz",
    """
    ALTER TABLE ingestion.state_snapshot
        ADD CONSTRAINT state_snapshot_hash_version_check
        CHECK (state_hash_version IN ('twin.v1','twin.v2'))
    """,
    # Append-only correction audit (CR6/CR12).
    """
    CREATE TABLE twin.correction (
        correction_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        trigger_event_id uuid NOT NULL,
        superseded_event_id uuid,
        reason text NOT NULL CHECK (reason IN ('late','supersedes','source_resume')),
        replay_from_key text NOT NULL,
        replay_to_key text NOT NULL,
        old_state_hash bytea NOT NULL CHECK (octet_length(old_state_hash) = 32),
        new_state_hash bytea NOT NULL CHECK (octet_length(new_state_hash) = 32),
        diff_hash bytea NOT NULL CHECK (octet_length(diff_hash) = 32),
        replay_length integer NOT NULL CHECK (replay_length >= 0),
        bound_exceeded boolean NOT NULL DEFAULT false,
        plan_revision_required boolean NOT NULL DEFAULT false,
        reconciliation_required boolean NOT NULL DEFAULT false,
        occurred_at timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (run_id, trigger_event_id)
    )
    """,
    """
    CREATE INDEX correction_run_time_idx
        ON twin.correction (run_id, occurred_at, correction_id)
    """,
    """
    CREATE TABLE twin.correction_effect (
        correction_id uuid NOT NULL REFERENCES twin.correction(correction_id)
            ON DELETE RESTRICT,
        aggregate_type text NOT NULL,
        aggregate_key text NOT NULL,
        old_hash bytea NOT NULL CHECK (octet_length(old_hash) = 32),
        new_hash bytea NOT NULL CHECK (octet_length(new_hash) = 32),
        PRIMARY KEY (correction_id, aggregate_type, aggregate_key)
    )
    """,
    """
    CREATE TABLE twin.correction_window (
        correction_id uuid NOT NULL REFERENCES twin.correction(correction_id)
            ON DELETE RESTRICT,
        feature_window_id uuid NOT NULL,
        old_version integer,
        new_version integer NOT NULL CHECK (new_version >= 1),
        PRIMARY KEY (correction_id, feature_window_id)
    )
    """,
    """
    CREATE FUNCTION twin.reject_correction_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'CORRECTION_IMMUTABLE: corrections cannot be updated or deleted'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER correction_immutable
        BEFORE UPDATE OR DELETE ON twin.correction
        FOR EACH ROW EXECUTE FUNCTION twin.reject_correction_change()
    """,
    """
    CREATE TRIGGER correction_effect_immutable
        BEFORE UPDATE OR DELETE ON twin.correction_effect
        FOR EACH ROW EXECUTE FUNCTION twin.reject_correction_change()
    """,
    """
    CREATE TRIGGER correction_window_immutable
        BEFORE UPDATE OR DELETE ON twin.correction_window
        FOR EACH ROW EXECUTE FUNCTION twin.reject_correction_change()
    """,
    # Evidence basis fields (CS3).
    """
    ALTER TABLE triage.evidence_card
        ADD COLUMN state_basis text NOT NULL DEFAULT 'provisional'
            CHECK (state_basis IN ('provisional','canonical')),
        ADD COLUMN state_hash_version text NOT NULL DEFAULT 'twin.v1'
            CHECK (state_hash_version IN ('twin.v1','twin.v2')),
        ADD COLUMN feature_window_ids uuid[] NOT NULL DEFAULT '{}',
        ADD COLUMN canonical_state_revision bigint
            CHECK (canonical_state_revision IS NULL OR canonical_state_revision >= 0),
        ADD COLUMN finalized_at timestamptz
    """,
    # Case promotion/supersession fields (CS1/CS2).
    """
    ALTER TABLE triage."case"
        ADD COLUMN canonical_state_revision bigint
            CHECK (canonical_state_revision IS NULL OR canonical_state_revision >= 0),
        ADD COLUMN finalized_at timestamptz,
        ADD COLUMN superseded_by_correction_id uuid,
        ADD COLUMN plan_revision_required boolean NOT NULL DEFAULT false,
        ADD COLUMN reconciliation_required boolean NOT NULL DEFAULT false
    """,
    # Phase 2 run metrics (OBS6).
    """
    ALTER TABLE ops.run_metrics
        ADD COLUMN events_live_updated bigint NOT NULL DEFAULT 0 CHECK (events_live_updated >= 0),
        ADD COLUMN finalization_lag_p50_ms double precision NOT NULL DEFAULT 0,
        ADD COLUMN finalization_lag_p95_ms double precision NOT NULL DEFAULT 0,
        ADD COLUMN watermark_age_seconds double precision NOT NULL DEFAULT 0,
        ADD COLUMN correction_count bigint NOT NULL DEFAULT 0 CHECK (correction_count >= 0),
        ADD COLUMN replay_length bigint NOT NULL DEFAULT 0 CHECK (replay_length >= 0),
        ADD COLUMN snapshot_age_seconds double precision NOT NULL DEFAULT 0,
        ADD COLUMN notify_fallbacks bigint NOT NULL DEFAULT 0 CHECK (notify_fallbacks >= 0),
        ADD COLUMN open_gaps bigint NOT NULL DEFAULT 0 CHECK (open_gaps >= 0),
        ADD COLUMN dead_letter_depth bigint NOT NULL DEFAULT 0 CHECK (dead_letter_depth >= 0),
        ADD COLUMN state_revision bigint NOT NULL DEFAULT 0 CHECK (state_revision >= 0),
        ADD COLUMN state_hash_version text NOT NULL DEFAULT 'twin.v2'
    """,
    # Least-privilege grants: no DELETE on twin/correction tables.
    "GRANT SELECT, INSERT ON twin.correction, twin.correction_effect, twin.correction_window TO immune_app",
    "GRANT SELECT ON twin.correction, twin.correction_effect, twin.correction_window TO immune_readonly, immune_eval, immune_control_writer",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS correction_window_immutable ON twin.correction_window")
    op.execute("DROP TRIGGER IF EXISTS correction_effect_immutable ON twin.correction_effect")
    op.execute("DROP TRIGGER IF EXISTS correction_immutable ON twin.correction")
    op.execute("DROP FUNCTION IF EXISTS twin.reject_correction_change()")
    op.execute("DROP TABLE IF EXISTS twin.correction_window")
    op.execute("DROP TABLE IF EXISTS twin.correction_effect")
    op.execute("DROP TABLE IF EXISTS twin.correction")
    for column in (
        "state_revision",
        "state_hash_version",
        "dead_letter_depth",
        "open_gaps",
        "notify_fallbacks",
        "snapshot_age_seconds",
        "replay_length",
        "correction_count",
        "watermark_age_seconds",
        "finalization_lag_p95_ms",
        "finalization_lag_p50_ms",
        "events_live_updated",
    ):
        op.execute(f"ALTER TABLE ops.run_metrics DROP COLUMN IF EXISTS {column}")
    op.execute("ALTER TABLE triage.\"case\" DROP CONSTRAINT IF EXISTS case_finalized_once")
    for column in (
        "reconciliation_required",
        "plan_revision_required",
        "superseded_by_correction_id",
        "finalized_at",
        "canonical_state_revision",
    ):
        op.execute(f'ALTER TABLE triage."case" DROP COLUMN IF EXISTS {column}')
    for column in (
        "finalized_at",
        "canonical_state_revision",
        "feature_window_ids",
        "state_hash_version",
        "state_basis",
    ):
        op.execute(f"ALTER TABLE triage.evidence_card DROP COLUMN IF EXISTS {column}")
    op.execute("ALTER TABLE ingestion.state_snapshot DROP CONSTRAINT IF EXISTS state_snapshot_hash_version_check")
    for column in ("canonical_occurred_at", "last_canonical_key", "state_hash_version"):
        op.execute(f"ALTER TABLE ingestion.state_snapshot DROP COLUMN IF EXISTS {column}")

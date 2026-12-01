"""Phase 1 vertical slice: twin snapshots, evidence, shadow actions and run metrics.

Evidence cards and shadow actions are immutable and append-only. Shadow actions explicitly
record that no approval was reserved or consumed and no WMS was called. The twin state is a
snapshot-backed cache in Phase 1; Phase 2 replaces it with normalized twin tables.

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

STATEMENTS = [
    """
    CREATE TABLE twin.aggregate_state (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        aggregate_type text NOT NULL,
        aggregate_key text NOT NULL,
        version bigint NOT NULL CHECK (version >= 0),
        state jsonb NOT NULL,
        state_hash bytea NOT NULL CHECK (octet_length(state_hash) = 32),
        last_event_offset bigint NOT NULL CHECK (last_event_offset >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, aggregate_type, aggregate_key)
    )
    """,
    """
    ALTER TABLE triage."case"
        ADD COLUMN evidence_version integer NOT NULL DEFAULT 0
        CHECK (evidence_version >= 0)
    """,
    "ALTER TABLE triage.\"case\" ADD COLUMN approval_ref uuid",
    """
    ALTER TABLE triage."case"
        ADD COLUMN approver_role text
            CHECK (approver_role IS NULL OR approver_role IN ('controller','QA','manager'))
    """,
    """
    CREATE TABLE triage.evidence_card (
        evidence_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        version integer NOT NULL CHECK (version >= 1),
        reason_code text NOT NULL CHECK (reason_code IN (
            'missing_scan','phantom_receipt','wrong_location','sku_substitution',
            'cold_chain','duplicate_serial','negative_available','data_gap'
        )),
        state_revision bigint NOT NULL CHECK (state_revision >= 0),
        aggregate_version bigint NOT NULL CHECK (aggregate_version >= 0),
        state_hash bytea NOT NULL CHECK (octet_length(state_hash) = 32),
        event_ids uuid[] NOT NULL,
        obligation_id uuid NOT NULL,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL,
        UNIQUE (case_id, version)
    )
    """,
    """
    CREATE INDEX evidence_card_obligation_idx
        ON triage.evidence_card (run_id, case_id, obligation_id, reason_code)
    """,
    """
    CREATE INDEX evidence_card_case_idx
        ON triage.evidence_card (run_id, case_id, version)
    """,
    """
    CREATE TABLE triage.shadow_action (
        shadow_action_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        action text NOT NULL CHECK (action IN (
            'L1_observe','L2_count','L3_quarantine','L4_freeze'
        )),
        target_location_id text NOT NULL,
        reason_code text NOT NULL CHECK (reason_code IN (
            'missing_scan','phantom_receipt','wrong_location','sku_substitution',
            'cold_chain','duplicate_serial','negative_available','data_gap'
        )),
        policy_version text NOT NULL,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL,
        UNIQUE (case_id, action)
    )
    """,
    """
    CREATE TABLE ops.run_metrics (
        run_id text PRIMARY KEY,
        events_processed bigint NOT NULL DEFAULT 0 CHECK (events_processed >= 0),
        processing_latency_p95_ms double precision NOT NULL DEFAULT 0,
        cases_open integer NOT NULL DEFAULT 0 CHECK (cases_open >= 0),
        cases_closed integer NOT NULL DEFAULT 0 CHECK (cases_closed >= 0),
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE FUNCTION triage.reject_evidence_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'EVIDENCE_IMMUTABLE: evidence cards cannot be updated or deleted'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER evidence_card_immutable
        BEFORE UPDATE OR DELETE ON triage.evidence_card
        FOR EACH ROW EXECUTE FUNCTION triage.reject_evidence_change()
    """,
    """
    CREATE FUNCTION triage.reject_shadow_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'SHADOW_ACTION_IMMUTABLE: shadow actions cannot be updated or deleted'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER shadow_action_immutable
        BEFORE UPDATE OR DELETE ON triage.shadow_action
        FOR EACH ROW EXECUTE FUNCTION triage.reject_shadow_change()
    """,
    # Least-privilege grants for the new objects. No existing grant is widened.
    """
    GRANT USAGE ON SCHEMA twin, ops
        TO immune_readonly, immune_eval, immune_control_writer
    """,
    """
    GRANT SELECT, INSERT ON triage.evidence_card, triage.shadow_action TO immune_app
    """,
    """
    GRANT SELECT, INSERT, UPDATE ON twin.aggregate_state, ops.run_metrics TO immune_app
    """,
    """
    GRANT SELECT, INSERT, UPDATE ON ops.worker_cursor TO immune_app
    """,
    """
    GRANT SELECT ON triage.evidence_card, triage.shadow_action, ops.run_metrics, twin.aggregate_state
        TO immune_readonly
    """,
    """
    GRANT SELECT ON triage.evidence_card, ops.run_metrics, twin.aggregate_state TO immune_eval
    """,
    """
    GRANT SELECT ON triage.evidence_card, triage.shadow_action, ops.run_metrics, twin.aggregate_state
        TO immune_control_writer
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS shadow_action_immutable ON triage.shadow_action")
    op.execute("DROP FUNCTION IF EXISTS triage.reject_shadow_change()")
    op.execute("DROP TRIGGER IF EXISTS evidence_card_immutable ON triage.evidence_card")
    op.execute("DROP FUNCTION IF EXISTS triage.reject_evidence_change()")
    op.execute("DROP TABLE IF EXISTS ops.run_metrics")
    op.execute("DROP TABLE IF EXISTS triage.shadow_action")
    op.execute("DROP TABLE IF EXISTS triage.evidence_card")
    op.execute('ALTER TABLE triage."case" DROP COLUMN IF EXISTS approver_role')
    op.execute('ALTER TABLE triage."case" DROP COLUMN IF EXISTS approval_ref')
    op.execute('ALTER TABLE triage."case" DROP COLUMN IF EXISTS evidence_version')
    op.execute("DROP TABLE IF EXISTS twin.aggregate_state")

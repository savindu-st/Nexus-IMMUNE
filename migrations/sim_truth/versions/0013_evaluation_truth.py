"""Phase 3 sealed evaluation truth store (D3.3, TR1–TR5).

Revision ID: 0013
Revises: 0012

``sim_truth`` is separate from the engine schemas. The simulator writes it; the evaluation
runner reads it; ``immune_app``, ``immune_readonly``, ``immune_control_writer`` and
``immune_audit`` have no access. There is no foreign key into ``ingestion``, ``twin``,
``triage`` or ``audit``.
"""

from __future__ import annotations

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

ARCHETYPES = (
    "phantom_receipt",
    "wrong_location_putaway",
    "sku_substitution",
    "negative_available",
    "duplicate_serial",
    "cold_chain",
    "expiry_drift",
    "recurring_shrink",
    "quantity_mismatch",
    "missing_scan",
)
_ARCHETYPE_LIST = ", ".join(f"'{value}'" for value in ARCHETYPES)

STATEMENTS = [
    """
    CREATE TABLE sim_truth.run (
        run_id text PRIMARY KEY,
        scenario text NOT NULL,
        seed integer NOT NULL CHECK (seed >= 0),
        dataset_id text NOT NULL,
        manifest_hash text NOT NULL,
        split text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE sim_truth.physical_balance (
        run_id text NOT NULL REFERENCES sim_truth.run(run_id) ON DELETE RESTRICT,
        gtin text NOT NULL,
        location_id text NOT NULL,
        lot_id text NOT NULL,
        qty numeric(18,3) NOT NULL,
        allocated numeric(18,3) NOT NULL DEFAULT 0 CHECK (allocated >= 0),
        version integer NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, gtin, location_id, lot_id)
    )
    """,
    """
    CREATE TABLE sim_truth.physical_balance_event (
        mutation_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES sim_truth.run(run_id) ON DELETE RESTRICT,
        source text NOT NULL CHECK (source IN ('physical','observed')),
        occurred_at timestamptz NOT NULL,
        gtin text NOT NULL,
        location_id text NOT NULL,
        lot_id text NOT NULL,
        field text NOT NULL CHECK (field IN ('on_hand','allocated')),
        delta numeric(18,3) NOT NULL,
        reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 32),
        injection_id uuid,
        serial text,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX physical_balance_event_run_time_idx
        ON sim_truth.physical_balance_event (run_id, occurred_at, mutation_id)
    """,
    """
    CREATE TABLE sim_truth.injection (
        injection_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES sim_truth.run(run_id) ON DELETE RESTRICT,
        archetype text NOT NULL CHECK (archetype IN ({archetypes})),
        gtin text NOT NULL,
        location_key text NOT NULL,
        lot_id text,
        serial text,
        started_at timestamptz NOT NULL,
        ended_at timestamptz,
        severity text NOT NULL CHECK (severity IN ('low','medium','high')),
        value_at_risk_cents bigint NOT NULL CHECK (value_at_risk_cents >= 0),
        parameters jsonb NOT NULL DEFAULT '{{}}'::jsonb,
        tolerance_version text NOT NULL,
        truth_hash text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        CHECK (ended_at IS NULL OR ended_at >= started_at)
    )
    """.format(archetypes=_ARCHETYPE_LIST),
    """
    CREATE INDEX injection_run_time_idx
        ON sim_truth.injection (run_id, started_at, injection_id)
    """,
    """
    CREATE TABLE sim_truth.episode (
        episode_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES sim_truth.run(run_id) ON DELETE RESTRICT,
        archetype text NOT NULL CHECK (archetype IN ({archetypes})),
        source text NOT NULL CHECK (source IN ('injection','divergence')),
        gtin text NOT NULL,
        location_key text NOT NULL,
        lot_id text,
        serial text,
        started_at timestamptz NOT NULL,
        ended_at timestamptz NOT NULL,
        severity text NOT NULL CHECK (severity IN ('low','medium','high')),
        value_at_risk_cents bigint NOT NULL CHECK (value_at_risk_cents >= 0),
        injection_id uuid,
        tolerance_version text NOT NULL,
        truth_hash text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        CHECK (ended_at >= started_at),
        CHECK (source <> 'injection' OR injection_id IS NOT NULL)
    )
    """.format(archetypes=_ARCHETYPE_LIST),
    """
    CREATE INDEX episode_run_time_idx
        ON sim_truth.episode (run_id, started_at, episode_id)
    """,
    """
    CREATE INDEX episode_run_injection_idx
        ON sim_truth.episode (run_id, injection_id)
        WHERE injection_id IS NOT NULL
    """,
    """
    CREATE TABLE sim_truth.dataset_manifest (
        dataset_id text PRIMARY KEY,
        run_id text NOT NULL REFERENCES sim_truth.run(run_id) ON DELETE RESTRICT,
        manifest_hash text NOT NULL,
        manifest jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE FUNCTION sim_truth.reject_truth_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'SIM_TRUTH_IMMUTABLE: sealed truth cannot be updated or deleted'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER physical_balance_event_immutable
        BEFORE UPDATE OR DELETE ON sim_truth.physical_balance_event
        FOR EACH ROW EXECUTE FUNCTION sim_truth.reject_truth_change()
    """,
    """
    CREATE TRIGGER injection_immutable
        BEFORE UPDATE OR DELETE ON sim_truth.injection
        FOR EACH ROW EXECUTE FUNCTION sim_truth.reject_truth_change()
    """,
    """
    CREATE TRIGGER episode_immutable
        BEFORE UPDATE OR DELETE ON sim_truth.episode
        FOR EACH ROW EXECUTE FUNCTION sim_truth.reject_truth_change()
    """,
    """
    CREATE TRIGGER dataset_manifest_immutable
        BEFORE UPDATE OR DELETE ON sim_truth.dataset_manifest
        FOR EACH ROW EXECUTE FUNCTION sim_truth.reject_truth_change()
    """,
    # Simulator owns the truth store; no DELETE anywhere.
    "GRANT USAGE ON SCHEMA sim_truth TO immune_simulator, immune_eval",
    """
    GRANT SELECT, INSERT, UPDATE ON
        sim_truth.run, sim_truth.physical_balance, sim_truth.dataset_manifest
        TO immune_simulator
    """,
    """
    GRANT SELECT, INSERT ON
        sim_truth.physical_balance_event, sim_truth.injection, sim_truth.episode
        TO immune_simulator
    """,
    "GRANT SELECT ON ALL TABLES IN SCHEMA sim_truth TO immune_eval",
    # Engine and read-only roles are denied explicitly, even if a future default grant
    # appears.
    """
    REVOKE ALL ON ALL TABLES IN SCHEMA sim_truth
        FROM immune_app, immune_readonly, immune_control_writer, immune_audit
    """,
    """
    REVOKE ALL ON SCHEMA sim_truth
        FROM immune_app, immune_readonly, immune_control_writer, immune_audit
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for trigger, table in (
        ("dataset_manifest_immutable", "sim_truth.dataset_manifest"),
        ("episode_immutable", "sim_truth.episode"),
        ("injection_immutable", "sim_truth.injection"),
        ("physical_balance_event_immutable", "sim_truth.physical_balance_event"),
    ):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
    op.execute("DROP FUNCTION IF EXISTS sim_truth.reject_truth_change()")
    op.execute("DROP TABLE IF EXISTS sim_truth.dataset_manifest")
    op.execute("DROP TABLE IF EXISTS sim_truth.episode")
    op.execute("DROP TABLE IF EXISTS sim_truth.injection")
    op.execute("DROP TABLE IF EXISTS sim_truth.physical_balance_event")
    op.execute("DROP TABLE IF EXISTS sim_truth.physical_balance")
    op.execute("DROP TABLE IF EXISTS sim_truth.run")

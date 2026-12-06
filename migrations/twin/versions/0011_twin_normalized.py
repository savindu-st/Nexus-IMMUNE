"""Phase 2 normalized twin tables (D2.4/TW9).

The authoritative canonical aggregates move from one Phase 1 JSON snapshot into normalized
tables. ``twin.aggregate_state`` remains the recovery checkpoint and the Phase 1 oracle; it
is not dropped. No existing grant is widened; ``immune_app`` receives no DELETE privilege
on twin tables.

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

STATEMENTS = [
    """
    CREATE TABLE twin.run_state (
        run_id text PRIMARY KEY REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        state_revision bigint NOT NULL DEFAULT 0 CHECK (state_revision >= 0),
        live_revision bigint NOT NULL DEFAULT 0 CHECK (live_revision >= 0),
        state_hash_version text NOT NULL DEFAULT 'twin.v2'
            CHECK (state_hash_version = 'twin.v2'),
        last_canonical_key text,
        global_watermark timestamptz,
        tick_index bigint NOT NULL DEFAULT -1 CHECK (tick_index >= -1),
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE twin.stock_balance (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        gtin text NOT NULL,
        location_id text NOT NULL,
        lot_id text NOT NULL,
        status text NOT NULL DEFAULT 'available',
        on_hand numeric(18,3) NOT NULL DEFAULT 0 CHECK (on_hand >= 0),
        allocated numeric(18,3) NOT NULL DEFAULT 0 CHECK (allocated >= 0),
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, gtin, location_id, lot_id, status)
    )
    """,
    """
    CREATE TABLE twin.stock_serial (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        serial text NOT NULL,
        gtin text NOT NULL,
        lot_id text NOT NULL,
        location_id text NOT NULL,
        status text NOT NULL DEFAULT 'in_stock'
            CHECK (status IN ('in_stock','picked','quarantined','void')),
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, serial)
    )
    """,
    """
    CREATE TABLE twin.allocation (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        order_id text NOT NULL,
        line_id text NOT NULL,
        gtin text NOT NULL,
        lot_id text NOT NULL,
        location_id text NOT NULL,
        qty numeric(18,3) NOT NULL CHECK (qty >= 0),
        status text NOT NULL DEFAULT 'allocated'
            CHECK (status IN ('allocated','picked','cancelled')),
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, order_id, line_id)
    )
    """,
    """
    CREATE TABLE twin.stock_lot (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        lot_id text NOT NULL,
        gtin text NOT NULL,
        expiry date,
        temperature_regime text NOT NULL DEFAULT 'ambient',
        quarantine_status text NOT NULL DEFAULT 'released'
            CHECK (quarantine_status IN ('released','quarantined')),
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, lot_id)
    )
    """,
    """
    CREATE TABLE twin.location (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        location_id text NOT NULL,
        zone_id text,
        parent_id text,
        location_type text NOT NULL DEFAULT 'bin',
        criticality text NOT NULL DEFAULT 'normal',
        frozen boolean NOT NULL DEFAULT false,
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, location_id)
    )
    """,
    """
    CREATE TABLE twin.sku (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        gtin text NOT NULL,
        family text NOT NULL DEFAULT 'unknown',
        abc_class text NOT NULL DEFAULT 'C',
        unit_cost_cents bigint NOT NULL DEFAULT 100 CHECK (unit_cost_cents >= 0),
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, gtin)
    )
    """,
    """
    CREATE TABLE twin.task_reference (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        task_id text NOT NULL,
        gtin text NOT NULL,
        expected_qty numeric(18,3) NOT NULL CHECK (expected_qty >= 0),
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, task_id)
    )
    """,
    """
    CREATE TABLE twin.obligation (
        obligation_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        kind text NOT NULL CHECK (kind IN (
            'putaway','return_inspection','count_decision','qa_hold'
        )),
        gtin text NOT NULL,
        lot_id text NOT NULL,
        location_id text NOT NULL,
        qty numeric(18,3) NOT NULL CHECK (qty >= 0),
        remaining_qty numeric(18,3) NOT NULL CHECK (remaining_qty >= 0),
        tolerance numeric(18,3) NOT NULL DEFAULT 0 CHECK (tolerance >= 0),
        source_id text NOT NULL,
        opened_by_event_id uuid NOT NULL,
        opened_at timestamptz NOT NULL,
        deadline timestamptz NOT NULL,
        policy_version text NOT NULL,
        status text NOT NULL DEFAULT 'open'
            CHECK (status IN ('open','closed','cancelled')),
        closed_by_event_id uuid,
        closed_at timestamptz,
        close_reason text,
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CHECK (remaining_qty <= qty),
        CHECK ((status = 'open' AND closed_at IS NULL)
            OR (status <> 'open' AND closed_at IS NOT NULL))
    )
    """,
    """
    CREATE INDEX obligation_open_deadline_idx
        ON twin.obligation (run_id, deadline)
        WHERE status = 'open'
    """,
    """
    CREATE TABLE twin.obligation_event (
        obligation_event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        obligation_id uuid NOT NULL REFERENCES twin.obligation(obligation_id)
            ON DELETE RESTRICT,
        run_id text NOT NULL,
        event_id uuid NOT NULL,
        status text NOT NULL CHECK (status IN ('open','closed','cancelled','partial')),
        qty numeric(18,3) NOT NULL DEFAULT 0 CHECK (qty >= 0),
        reason_code text,
        occurred_at timestamptz NOT NULL,
        UNIQUE (obligation_id, event_id, status)
    )
    """,
    """
    CREATE TABLE twin.confidence (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        gtin text NOT NULL,
        location_id text NOT NULL,
        lot_id text NOT NULL,
        status text NOT NULL,
        coverage numeric(9,6) NOT NULL CHECK (coverage BETWEEN 0 AND 1),
        staleness numeric(9,6) NOT NULL CHECK (staleness BETWEEN 0 AND 1),
        integrity numeric(9,6) NOT NULL CHECK (integrity BETWEEN 0 AND 1),
        value numeric(9,6) NOT NULL CHECK (value BETWEEN 0 AND 1),
        feature_version text NOT NULL DEFAULT 'confidence.v1',
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, gtin, location_id, lot_id, status)
    )
    """,
    """
    CREATE TABLE twin.graph_edge (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        gtin text NOT NULL,
        from_location text NOT NULL,
        to_location text NOT NULL,
        count bigint NOT NULL DEFAULT 1 CHECK (count >= 0),
        first_seen timestamptz,
        last_seen timestamptz,
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, gtin, from_location, to_location)
    )
    """,
    """
    CREATE TABLE twin.feature_window (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        feature_window_id uuid NOT NULL,
        entity_key text NOT NULL,
        window_type text NOT NULL,
        window_start timestamptz NOT NULL,
        window_end timestamptz NOT NULL,
        feature_version integer NOT NULL CHECK (feature_version >= 1),
        state_revision bigint NOT NULL CHECK (state_revision >= 0),
        features jsonb NOT NULL,
        feature_hash bytea NOT NULL CHECK (octet_length(feature_hash) = 32),
        canonical_key text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, feature_window_id),
        UNIQUE (run_id, entity_key, window_type, window_start, window_end, feature_version),
        CHECK (window_end > window_start)
    )
    """,
    """
    CREATE INDEX feature_window_entity_idx
        ON twin.feature_window (run_id, entity_key, window_end DESC)
    """,
    """
    CREATE TABLE twin.source_registry (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        source_id text NOT NULL,
        source_class text NOT NULL
            CHECK (source_class IN ('scanner','manual','sensor','clock')),
        allowed_lateness_seconds integer NOT NULL CHECK (allowed_lateness_seconds >= 0),
        max_idle_seconds integer NOT NULL CHECK (max_idle_seconds > 0),
        heartbeat_seconds integer NOT NULL CHECK (heartbeat_seconds > 0),
        policy_version text NOT NULL,
        PRIMARY KEY (run_id, source_id)
    )
    """,
    """
    CREATE TABLE twin.source_health (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        source_id text NOT NULL,
        status text NOT NULL DEFAULT 'UNKNOWN'
            CHECK (status IN ('UNKNOWN','HEALTHY','SLOW','DATA_GAP')),
        last_seen timestamptz,
        max_occurred_at timestamptz,
        source_watermark timestamptz,
        event_count bigint NOT NULL DEFAULT 0 CHECK (event_count >= 0),
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, source_id)
    )
    """,
    """
    CREATE TABLE twin.source_gap (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        gap_id uuid NOT NULL,
        source_id text NOT NULL,
        opened_at timestamptz NOT NULL,
        last_seen timestamptz NOT NULL,
        reason_code text NOT NULL DEFAULT 'data_gap',
        closed_at timestamptz,
        PRIMARY KEY (run_id, gap_id),
        CHECK (closed_at IS NULL OR closed_at >= opened_at)
    )
    """,
    """
    CREATE INDEX source_gap_open_idx
        ON twin.source_gap (run_id, opened_at)
        WHERE closed_at IS NULL
    """,
    """
    CREATE TABLE twin.event_classification (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        event_id uuid NOT NULL,
        late boolean NOT NULL DEFAULT false,
        out_of_order boolean NOT NULL DEFAULT false,
        correction boolean NOT NULL DEFAULT false,
        superseded_event_id uuid,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, event_id)
    )
    """,
    """
    GRANT SELECT, INSERT, UPDATE ON
        twin.run_state, twin.stock_balance, twin.stock_serial, twin.allocation,
        twin.stock_lot, twin.location, twin.sku, twin.task_reference, twin.obligation,
        twin.confidence, twin.graph_edge, twin.source_health, twin.source_gap,
        twin.event_classification
        TO immune_app
    """,
    """
    GRANT SELECT, INSERT ON twin.obligation_event, twin.feature_window, twin.source_registry
        TO immune_app
    """,
    """
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA twin TO immune_app
    """,
    """
    GRANT SELECT ON
        twin.run_state, twin.stock_balance, twin.stock_serial, twin.allocation,
        twin.stock_lot, twin.location, twin.sku, twin.task_reference, twin.obligation,
        twin.obligation_event, twin.confidence, twin.graph_edge, twin.feature_window,
        twin.source_registry, twin.source_health, twin.source_gap, twin.event_classification
        TO immune_readonly, immune_eval, immune_control_writer
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for table in (
        "event_classification",
        "source_gap",
        "source_health",
        "source_registry",
        "feature_window",
        "graph_edge",
        "confidence",
        "obligation_event",
        "obligation",
        "task_reference",
        "sku",
        "location",
        "stock_lot",
        "allocation",
        "stock_serial",
        "stock_balance",
        "run_state",
    ):
        op.execute(f"DROP TABLE IF EXISTS twin.{table} CASCADE")

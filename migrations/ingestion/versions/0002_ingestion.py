"""ingestion module: run, event ledger, rejection, snapshots and archive metadata.

The event log stores normalized payload columns. The original raw event is archived
separately; the log keeps a canonical hash for idempotency comparison. ``(run_id,
source_id, source_seq)`` is unique; a duplicate canonical event is accepted by the
application, while a changed row with the same sequence is a conflict.

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA IF NOT EXISTS ingestion",
    """
    CREATE TABLE ingestion.run (
        run_id text PRIMARY KEY,
        mode text NOT NULL DEFAULT 'demo'
            CHECK (mode IN ('demo','dev','eval','pilot','replay')),
        status text NOT NULL DEFAULT 'open'
            CHECK (status IN ('open','frozen','closed')),
        seed bigint,
        config_hash text,
        code_version text,
        schema_versions jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        closed_at timestamptz
    )
    """,
    """
    CREATE TABLE ingestion.event_log (
        event_offset bigint GENERATED ALWAYS AS IDENTITY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        event_id uuid NOT NULL,
        type text NOT NULL,
        event_class text NOT NULL
            CHECK (event_class IN ('observation','control','clock','decision')),
        occurred_at timestamptz NOT NULL,
        ingested_at timestamptz NOT NULL DEFAULT now(),
        source_id text NOT NULL,
        source_seq bigint NOT NULL CHECK (source_seq >= 0),
        schema_version integer NOT NULL CHECK (schema_version >= 1),
        supersedes_event_id uuid,
        device_class text
            CHECK (device_class IS NULL OR device_class IN ('handheld','fixed_scanner','sensor','manual')),
        task_id text,
        order_id text,
        line_id text,
        source_ref text,
        gtin text,
        lot_id text,
        serial text,
        from_location text,
        to_location text,
        location text,
        qty numeric(18,3) CHECK (qty IS NULL OR qty > 0),
        observed_qty numeric(18,3) CHECK (observed_qty IS NULL OR observed_qty >= 0),
        direction text CHECK (direction IS NULL OR direction IN ('increase','decrease')),
        uom text CHECK (uom IS NULL OR uom IN ('EA','CASE','KG','L','M')),
        temp_c numeric(5,2) CHECK (temp_c IS NULL OR (temp_c >= -100 AND temp_c <= 100)),
        expiry date,
        approval_id uuid,
        control_target_hash bytea,
        control_parameters_hash bytea,
        canonical_hash bytea NOT NULL CHECK (octet_length(canonical_hash) = 32),
        late boolean NOT NULL DEFAULT false,
        PRIMARY KEY (run_id, event_offset),
        UNIQUE (run_id, event_id),
        UNIQUE (run_id, source_id, source_seq),
        CHECK (
            (event_class = 'control' AND approval_id IS NOT NULL)
            OR (event_class <> 'control' AND approval_id IS NULL)
        ),
        CHECK (
            (event_class = 'control'
                AND control_target_hash IS NOT NULL
                AND control_parameters_hash IS NOT NULL)
            OR (event_class <> 'control'
                AND control_target_hash IS NULL
                AND control_parameters_hash IS NULL)
        ),
        CHECK (control_target_hash IS NULL OR octet_length(control_target_hash) = 32),
        CHECK (control_parameters_hash IS NULL OR octet_length(control_parameters_hash) = 32)
    )
    """,
    """
    CREATE INDEX event_log_run_canonical_order_idx
        ON ingestion.event_log (run_id, occurred_at, source_id, source_seq, event_id)
    """,
    """
    CREATE INDEX event_log_run_type_idx
        ON ingestion.event_log (run_id, type, occurred_at)
    """,
    """
    CREATE INDEX event_log_supersedes_idx
        ON ingestion.event_log (run_id, supersedes_event_id)
        WHERE supersedes_event_id IS NOT NULL
    """,
    """
    CREATE TABLE ingestion.ingest_reject (
        reject_id bigint GENERATED ALWAYS AS IDENTITY,
        run_id text NOT NULL,
        received_at timestamptz NOT NULL DEFAULT now(),
        source_id text,
        source_seq bigint,
        reason_code text NOT NULL
            CHECK (reason_code IN (
                'contract_invalid','idempotency_conflict','unsupported_schema_version',
                'supersedes_unresolved','control_path_rejected','payload_too_large','other'
            )),
        http_status integer NOT NULL CHECK (http_status BETWEEN 400 AND 499),
        detail_code text NOT NULL,
        raw_sha256 bytea NOT NULL CHECK (octet_length(raw_sha256) = 32),
        PRIMARY KEY (run_id, reject_id)
    )
    """,
    """
    CREATE TABLE ingestion.state_snapshot (
        snapshot_id bigint GENERATED ALWAYS AS IDENTITY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        aggregate_type text NOT NULL,
        aggregate_key text NOT NULL,
        aggregate_version bigint NOT NULL CHECK (aggregate_version >= 0),
        last_event_offset bigint NOT NULL CHECK (last_event_offset >= 0),
        state_bytes bytea NOT NULL,
        state_hash bytea NOT NULL CHECK (octet_length(state_hash) = 32),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, snapshot_id),
        UNIQUE (run_id, aggregate_type, aggregate_key, aggregate_version)
    )
    """,
    """
    CREATE INDEX state_snapshot_latest_idx
        ON ingestion.state_snapshot (run_id, aggregate_type, aggregate_key, last_event_offset DESC)
    """,
    """
    CREATE TABLE ingestion.raw_event_archive (
        archive_id bigint GENERATED ALWAYS AS IDENTITY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        from_offset bigint NOT NULL CHECK (from_offset >= 0),
        to_offset bigint NOT NULL CHECK (to_offset >= 0),
        event_count integer NOT NULL CHECK (event_count > 0),
        uri text NOT NULL,
        sha256 bytea NOT NULL CHECK (octet_length(sha256) = 32),
        archived_at timestamptz NOT NULL DEFAULT now(),
        verified_at timestamptz,
        PRIMARY KEY (run_id, archive_id),
        UNIQUE (run_id, from_offset, to_offset),
        CHECK (to_offset >= from_offset)
    )
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS ingestion CASCADE")

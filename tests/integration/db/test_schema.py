from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest

from tests.integration.db.support import (
    ensure_run,
    insert_observation_event,
    new_run_id,
)

pytestmark = pytest.mark.db


def test_migrations_and_baseline_relations(db: psycopg.Connection[tuple[object, ...]]) -> None:
    version = db.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version is not None
    schemas = {
        row[0]
        for row in db.execute("SELECT schema_name FROM information_schema.schemata").fetchall()
    }
    assert {
        "gateway",
        "ingestion",
        "triage",
        "audit",
        "ops",
        "sim_truth",
        "twin",
        "learning",
        "query",
    } <= schemas
    for relation in (
        "ingestion.run",
        "ingestion.event_log",
        "ingestion.ingest_reject",
        "ingestion.state_snapshot",
        "ingestion.raw_event_archive",
        'triage."case"',
        "triage.approval",
        "triage.approval_use",
        "triage.control_command",
        "triage.evidence_card",
        "triage.shadow_action",
        "audit.audit_log",
        "audit.approval_identity",
        "ops.worker_cursor",
        "ops.dead_letter",
        "ops.recovery_drill",
        "ops.retention_policy",
        "ops.run_metrics",
        "twin.aggregate_state",
        "twin.baseline_profile",
        "twin.detector_artifact",
        "twin.detector_registry",
        "twin.detector_promotion",
        "twin.calibration",
        "triage.alarm",
        "sim_truth.run",
        "sim_truth.physical_balance",
        "sim_truth.physical_balance_event",
        "sim_truth.injection",
        "sim_truth.episode",
        "sim_truth.dataset_manifest",
    ):
        assert db.execute("SELECT to_regclass(%s)", (relation,)).fetchone()[0] is not None


def test_duplicate_source_sequence_is_rejected(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    insert_observation_event(db, run_id, source_seq=7)
    with pytest.raises(psycopg.errors.UniqueViolation):
        insert_observation_event(db, run_id, source_seq=7)


def test_duplicate_event_id_is_rejected(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    event_id = uuid4()
    insert_observation_event(db, run_id, source_seq=1, event_id=event_id)
    with pytest.raises(psycopg.errors.UniqueViolation):
        insert_observation_event(db, run_id, source_seq=2, event_id=event_id)


def test_event_payload_columns_are_normalized(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    event_id = insert_observation_event(db, run_id, source_seq=1)
    row = db.execute(
        "SELECT gtin, lot_id, to_location, qty, uom, approval_id "
        "FROM ingestion.event_log WHERE run_id=%s AND event_id=%s",
        (run_id, event_id),
    ).fetchone()
    assert row is not None
    assert row[:3] == ("01234567890123", "LOT-1", "DOCK-1")
    assert row[4:] == ("EA", None)
    assert str(row[3]) == "1.000"

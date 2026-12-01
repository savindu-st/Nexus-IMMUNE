from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest

from immune.adapters.demo import run_in_memory, run_postgres
from immune.adapters.simulator.scenario import ScenarioSpec
from immune.application.scenario import action_log_digest

pytestmark = pytest.mark.db


def _spec() -> ScenarioSpec:
    base = ScenarioSpec.from_path()
    return replace(
        base,
        run_id=f"run-phase1-{uuid4().hex[:16]}",
        horizon_hours=2,
    )


def test_postgres_and_in_memory_action_logs_agree(db_url: str) -> None:
    spec = _spec()
    memory = run_in_memory(spec)
    disk = run_postgres(spec, db_url)

    assert disk.summary.events_ingested == memory.summary.events_ingested
    assert disk.summary.cases_opened == 1
    assert disk.summary.evidence_cards == 1
    assert disk.summary.shadow_actions == 1
    assert disk.summary.action_log_hash == memory.summary.action_log_hash
    assert disk.summary.state_hash == memory.summary.state_hash
    assert action_log_digest(disk.case_repository, spec.run_id) == memory.summary.action_log_hash


def test_postgres_query_api_reads_the_slice(db_url: str) -> None:
    from fastapi.testclient import TestClient

    from immune.adapters.api.main import create_app
    from immune.adapters.api.settings import Settings

    spec = _spec()
    run = run_postgres(spec, db_url)
    app = create_app(Settings(env="test", database_url=db_url))
    with TestClient(app) as client:
        headers = {"X-Immune-Demo-Role": "viewer"}
        listing = client.get(f"/v1/cases?run_id={spec.run_id}", headers=headers)
        assert listing.status_code == 200
        assert len(listing.json()["items"]) == 1
        metrics = client.get(f"/v1/runs/{spec.run_id}/metrics", headers=headers)
        assert metrics.status_code == 200
        assert metrics.json()["events_ingested"] == run.summary.events_ingested
        assert metrics.json()["processing_latency_p95_ms"] >= 0


def test_postgres_snapshot_and_cursor_are_committed(
    db_url: str, db: psycopg.Connection[tuple[object, ...]]
) -> None:
    spec = _spec()
    run = run_postgres(spec, db_url)
    cursor = db.execute(
        "SELECT last_offset FROM ops.worker_cursor WHERE consumer_id='phase1-worker' AND run_id=%s",
        (spec.run_id,),
    ).fetchone()
    assert cursor is not None
    assert cursor[0] == run.summary.last_event_offset
    snapshot = db.execute(
        """
        SELECT last_event_offset FROM ingestion.state_snapshot
        WHERE run_id=%s AND aggregate_type='twin_state' AND aggregate_key=%s
        ORDER BY last_event_offset DESC LIMIT 1
        """,
        (spec.run_id, spec.run_id),
    ).fetchone()
    assert snapshot is not None
    assert snapshot[0] == run.summary.last_event_offset


def test_postgres_evidence_is_immutable(
    db_url: str, db: psycopg.Connection[tuple[object, ...]]
) -> None:
    spec = _spec()
    run = run_postgres(spec, db_url)
    case = run.case_repository.list_cases(spec.run_id)[0]
    evidence = run.case_repository.list_evidence(case.case_id)[0]
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "UPDATE triage.evidence_card SET version = version WHERE evidence_id = %s",
            (evidence.evidence_id,),
        )
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "DELETE FROM triage.evidence_card WHERE evidence_id = %s",
            (evidence.evidence_id,),
        )


def test_postgres_case_repository_round_trip(db_url: str) -> None:
    import json

    from sqlalchemy import create_engine

    from immune.adapters.db.repositories import PostgresCaseRepository
    from immune.application.ports import CaseRecord

    engine = create_engine(db_url.replace("postgresql://", "postgresql+psycopg://", 1), future=True)
    repository = PostgresCaseRepository(engine)
    run_id = f"run-case-{uuid4().hex[:16]}"
    with engine.begin() as connection:
        connection.exec_driver_sql("INSERT INTO ingestion.run (run_id) VALUES (%s)", (run_id,))
    case = repository.create(
        CaseRecord(
            case_id=uuid4(),
            run_id=run_id,
            case_key=f"{run_id}|01234567890123|DOCK-1|phantom_receipt",
            status="OPEN",
            version=0,
            primary_archetype="phantom_receipt",
            provisional_basis=True,
            metadata={"scenario": json.dumps({"name": "phantom_receipt"})},
        )
    )
    loaded = repository.get_by_key(run_id, case.case_key)
    assert loaded is not None
    assert loaded.case_id == case.case_id
    assert repository.count(run_id) == 1
    assert repository.list_cases(run_id)[0].provisional_basis is True
    engine.dispose()

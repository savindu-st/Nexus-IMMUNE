from __future__ import annotations

import psycopg
import pytest

from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.db.twin import PostgresTwinRuntimeRepository
from immune.adapters.live_pipeline import LivePipeline
from immune.domain.events import parse_event
from tests.integration.db.support import new_run_id

pytestmark = [pytest.mark.db, pytest.mark.phase8]


def _event(name: str, *, run_id: str, occurred_at: str, seq: int) -> object:
    import json
    from pathlib import Path

    root = Path(__file__).parents[2]
    raw = json.loads((root / "fixtures" / "events" / f"{name}.json").read_text())
    raw.update({"run_id": run_id, "occurred_at": occurred_at, "source_seq": seq})
    return parse_event(raw)


def test_live_pipeline_persists_twin_case_evidence_and_alarm(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    run_id = new_run_id("run-phase8")
    engine = create_database_engine(db_url.replace("postgresql://", "postgresql+psycopg://", 1))
    try:
        store = PostgresEventStore(engine)
        store.ensure_run(run_id, mode="demo")
        for event in (
            _event("receipt", run_id=run_id, occurred_at="2026-01-05T08:00:00Z", seq=1),
            _event("tick", run_id=run_id, occurred_at="2026-01-05T09:30:00Z", seq=1),
        ):
            store.append(event)
        pipeline = LivePipeline(engine=engine, run_id=run_id)
        first = pipeline.poll()
        assert first["new_records"] == 2
        assert first["detection_alarms"] >= 1
        runtime = PostgresTwinRuntimeRepository(engine)
        state = runtime.load_run(run_id)
        assert state is not None
        from immune.adapters.db.detection import PostgresDetectionAlarmRepository
        from immune.adapters.db.repositories import PostgresCaseRepository

        cases = PostgresCaseRepository(engine).list_cases(run_id, limit=100)
        assert cases
        evidence = PostgresCaseRepository(engine).list_evidence(cases[0].case_id, limit=100)
        assert evidence
        assert evidence[0].detector_family is not None
        assert evidence[0].calibrated_probability is not None
        alarms = PostgresDetectionAlarmRepository(engine).list_alarms(run_id, limit=100)
        assert alarms
        # A second poll is idempotent and does not append new records.
        second = pipeline.poll()
        assert second["new_records"] == 0
    finally:
        engine.dispose()

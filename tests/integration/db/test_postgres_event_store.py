from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.event_store import PostgresEventStore
from immune.application.canonical import event_hash
from immune.domain.errors import IdempotencyConflict
from immune.domain.events import parse_event
from tests.integration.db.support import new_run_id

pytestmark = pytest.mark.db

FIXTURE = Path(__file__).parents[2] / "fixtures" / "events" / "receipt.json"


def test_postgres_event_store_roundtrip_and_idempotency(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    run_id = new_run_id()
    payload["run_id"] = run_id
    payload["event_id"] = str(uuid4())
    payload["source_seq"] = 1
    event = parse_event(payload)
    engine = create_database_engine(db_url)
    try:
        store = PostgresEventStore(engine)
        first = store.append(event)
        assert first.duplicate is False
        assert first.offset is not None
        duplicate = store.append(event)
        assert duplicate.duplicate is True
        assert duplicate.offset == first.offset

        changed_payload = dict(payload)
        changed_payload["qty"] = "13.000"
        with pytest.raises(IdempotencyConflict):
            store.append(parse_event(changed_payload))

        records = store.read_events(run_id)
        assert len(records) == 1
        assert records[0].canonical_hash == event_hash(event)
        assert records[0].event.event_id == event.event_id
        assert records[0].event.qty == event.qty  # type: ignore[union-attr]
        assert store.head(run_id) == first.offset
        assert store.get_event(run_id, event.event_id) is not None

        decision_payload = json.loads(
            (FIXTURE.parent / "approval.json").read_text(encoding="utf-8")
        )
        decision_payload["run_id"] = run_id
        decision_payload["event_id"] = str(uuid4())
        decision_payload["source_seq"] = 2
        decision_payload["case_id"] = str(uuid4())
        decision = store.append(parse_event(decision_payload))
        assert decision.duplicate is False
        stored_decision = store.get_event(run_id, decision.event_id)
        assert stored_decision is not None
        assert stored_decision.event.approval_id == parse_event(decision_payload).approval_id
    finally:
        engine.dispose()

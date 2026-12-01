from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest

from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.event_store import PostgresEventStore
from tests.integration.db.support import ensure_case, ensure_run, new_run_id

pytestmark = pytest.mark.db


def test_decision_event_roundtrips_through_the_event_store(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    run_id = new_run_id()
    case_id = uuid4()
    approval_id = uuid4()
    event_id = uuid4()
    ensure_case(db, run_id, case_id)
    db.execute(
        """
        INSERT INTO ingestion.event_log (
            run_id, event_id, type, event_class, occurred_at, source_id, source_seq,
            schema_version, canonical_hash, case_id, decision_approval_id,
            action_level, action_type, policy_version
        ) VALUES (
            %s,%s,'approval','decision',now(),'triage.approvals',1,1,
            %s,%s,%s,'L3','quarantine','policy.v1'
        )
        """,
        (run_id, event_id, b"\x55" * 32, case_id, approval_id),
    )
    engine = create_database_engine(db_url)
    try:
        store = PostgresEventStore(engine)
        records = store.read_events(run_id)
        assert len(records) == 1
        event = records[0].event
        assert event.type == "approval"
        assert event.event_class == "decision"
        assert event.case_id == case_id
        assert event.approval_id == approval_id
        assert event.action_level == "L3"
        assert event.action_type == "quarantine"
        assert event.policy_version == "policy.v1"
        assert store.get_event(run_id, event_id) is not None
    finally:
        engine.dispose()


def test_outcome_decision_columns(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    event_id = uuid4()
    case_id = uuid4()
    db.execute(
        """
        INSERT INTO ingestion.event_log (
            run_id, event_id, type, event_class, occurred_at, source_id, source_seq,
            schema_version, canonical_hash, case_id, outcome, reason_code
        ) VALUES (
            %s,%s,'outcome','decision',now(),'triage.outcomes',2,1,
            %s,%s,'confirmed','count_matched'
        )
        """,
        (run_id, event_id, b"\x66" * 32, case_id),
    )
    row = db.execute(
        "SELECT outcome, reason_code, approval_id, decision_approval_id "
        "FROM ingestion.event_log WHERE run_id=%s AND event_id=%s",
        (run_id, event_id),
    ).fetchone()
    assert row == ("confirmed", "count_matched", None, None)

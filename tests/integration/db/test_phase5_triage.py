from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest

from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.triage import PostgresAuditRepository, PostgresTriageRepository
from immune.domain.triage import (
    PlanDisposition,
    PlanItem,
    TriageAction,
    TriagePlan,
    TriageReason,
)
from tests.integration.db.support import create_approval, ensure_case, ensure_run, new_run_id

pytestmark = pytest.mark.db


def _plan(run_id: str, case_id) -> TriagePlan:
    return TriagePlan(
        plan_id=uuid4(),
        run_id=run_id,
        shift_key="2026-01-05|evening",
        shift_start=datetime(2026, 1, 5, 8, 30, tzinfo=UTC),
        shift_end=datetime(2026, 1, 5, 16, 30, tzinfo=UTC),
        revision=1,
        previous_plan_id=None,
        policy_version="policy.triage.v1",
        policy_hash="a" * 64,
        capacity={"controller_minutes": 180, "qa_minutes": 60},
        items=(
            PlanItem(
                case_id=case_id,
                disposition=PlanDisposition.SELECTED,
                rank=1,
                priority=Decimal("42.500000"),
                benefit_cents=8500,
                adjusted_benefit_cents=8500,
                minutes=200,
                action=TriageAction.L3_QUARANTINE,
                reason=TriageReason.GUARDRAIL,
                severity=Decimal("7.250000"),
                probability=Decimal("0.900000"),
                value_at_risk_cents=100000,
                cost_none_cents=22500,
                cost_action_cents=5350,
                expires_at=datetime(2026, 1, 6, 4, 30, tzinfo=UTC),
            ),
        ),
        created_at=datetime(2026, 1, 5, 17, 0, tzinfo=UTC),
    )


def test_phase5_relations_and_active_case_index(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    for relation in (
        "triage.plan",
        "triage.plan_item",
        "triage.case_link",
        "triage.case_outcome",
        "triage.action_task",
        "triage.case_decision",
        "triage.event_sequence",
        "triage.suppression",
        "triage.reconciliation",
    ):
        assert db.execute("SELECT to_regclass(%s)", (relation,)).fetchone()[0] is not None
    version = db.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version is not None and version[0] >= "0016"

    run_id = new_run_id()
    ensure_run(db, run_id)
    key = f"key-{uuid4().hex}"
    first = uuid4()
    db.execute(
        'INSERT INTO triage."case" (case_id, run_id, case_key) VALUES (%s,%s,%s)',
        (first, run_id, key),
    )
    db.execute("UPDATE triage.\"case\" SET status = 'TRIAGED' WHERE case_id = %s", (first,))
    db.execute("UPDATE triage.\"case\" SET status = 'ACTIONED' WHERE case_id = %s", (first,))
    db.execute(
        "UPDATE triage.\"case\" SET status = 'CLOSED_CONFIRMED', closed_at = now() "
        "WHERE case_id = %s",
        (first,),
    )
    second = uuid4()
    db.execute(
        'INSERT INTO triage."case" (case_id, run_id, case_key) VALUES (%s,%s,%s)',
        (second, run_id, key),
    )
    with pytest.raises(psycopg.Error):
        db.execute(
            'INSERT INTO triage."case" (case_id, run_id, case_key) VALUES (%s,%s,%s)',
            (uuid4(), run_id, key),
        )


def test_plan_repository_and_immutability(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    run_id = new_run_id()
    case_id = uuid4()
    ensure_case(db, run_id, case_id)
    engine = create_database_engine(db_url)
    try:
        repository = PostgresTriageRepository(engine)
        plan = _plan(run_id, case_id)
        saved = repository.save_plan(plan)
        loaded = repository.get_plan(saved.plan_id)
        assert loaded is not None
        assert loaded.plan_hash() == plan.plan_hash()
        assert repository.latest_plan(run_id, plan.shift_key).plan_id == plan.plan_id  # type: ignore[union-attr]
    finally:
        engine.dispose()
    with pytest.raises(psycopg.Error, match="TRIAGE_IMMUTABLE"):
        db.execute("UPDATE triage.plan SET revision = 2 WHERE plan_id = %s", (plan.plan_id,))
    with pytest.raises(psycopg.Error, match="TRIAGE_IMMUTABLE"):
        db.execute("DELETE FROM triage.plan_item WHERE plan_id = %s", (plan.plan_id,))


def test_outcome_rejects_truth_source(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    case_id = uuid4()
    ensure_case(db, run_id, case_id)
    with pytest.raises(psycopg.Error):
        db.execute(
            """
            INSERT INTO triage.case_outcome
                (outcome_id, run_id, case_id, outcome, source, recorded_at)
            VALUES (%s,%s,%s,'confirmed','sim_truth_eval',now())
            """,
            (uuid4(), run_id, case_id),
        )
    db.execute(
        """
        INSERT INTO triage.case_outcome
            (outcome_id, run_id, case_id, outcome, source, recorded_at)
        VALUES (%s,%s,%s,'confirmed','human',now())
        """,
        (uuid4(), run_id, case_id),
    )
    with pytest.raises(psycopg.Error, match="TRIAGE_IMMUTABLE"):
        db.execute(
            "UPDATE triage.case_outcome SET outcome = 'rejected' WHERE case_id = %s",
            (case_id,),
        )


def test_control_command_state_guard(db: psycopg.Connection[tuple[object, ...]]) -> None:
    fixture = create_approval(db)
    command_id = fixture.command_id
    db.execute(
        "UPDATE triage.control_command SET status = 'applied' WHERE command_id = %s",
        (command_id,),
    )
    with pytest.raises(psycopg.Error, match="CONTROL_STATE_TERMINAL"):
        db.execute(
            "UPDATE triage.control_command SET status = 'pending' WHERE command_id = %s",
            (command_id,),
        )


def test_control_command_list_filters_states(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    fixture = create_approval(db)
    engine = create_database_engine(db_url)
    try:
        repository = PostgresTriageRepository(engine)
        assert [row.command_id for row in repository.list_commands(fixture.run_id)] == [
            fixture.command_id
        ]
        assert [
            row.command_id
            for row in repository.list_commands(fixture.run_id, states=["pending", "unknown"])
        ] == [fixture.command_id]
        assert tuple(repository.list_commands(fixture.run_id, states=["applied"])) == ()
    finally:
        engine.dispose()


def test_audit_repository_chain(db: psycopg.Connection[tuple[object, ...]], db_url: str) -> None:
    run_id = new_run_id()
    engine = create_database_engine(db_url)
    try:
        repository = PostgresAuditRepository(engine)
        first = repository.append(
            run_id=run_id,
            event_type="case.opened",
            actor_role="triage",
            payload={"case_id": str(uuid4())},
            occurred_at=datetime.now(tz=UTC),
        )
        second = repository.append(
            run_id=run_id,
            event_type="plan.emitted",
            actor_role="triage",
            payload={"plan_id": str(uuid4())},
            occurred_at=datetime.now(tz=UTC),
        )
        assert first.seq == 1
        assert second.seq == 2
        assert second.prev_hash == first.entry_hash
        assert repository.verify(run_id) is True
        assert repository.head_hash(run_id) == second.entry_hash
    finally:
        engine.dispose()
    with pytest.raises(psycopg.Error, match="AUDIT_APPEND_ONLY"):
        db.execute("UPDATE audit.audit_log SET actor_role = 'admin' WHERE run_id = %s", (run_id,))


def test_phase5_grants(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_app','triage.plan','INSERT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','triage.plan','UPDATE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','triage.case_outcome','INSERT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_control_writer','triage.plan','SELECT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_readonly','triage.plan_item','SELECT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_eval','triage.control_command','SELECT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_schema_privilege('immune_app','sim_truth','USAGE')"
    ).fetchone() == (False,)

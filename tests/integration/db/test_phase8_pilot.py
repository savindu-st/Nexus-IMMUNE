from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.db.audit_anchor import PostgresAuditAnchorRepository
from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.triage import PostgresAuditRepository
from immune.application.audit_anchor import AuditAnchorService
from immune.domain.audit import AnchorSink
from tests.integration.db.support import ensure_run, new_run_id

pytestmark = pytest.mark.db


def _insert_anchor(db: psycopg.Connection[tuple[object, ...]], run_id: str) -> None:
    db.execute(
        """
        INSERT INTO audit.anchor (
            run_id, anchor_seq, head_hash, prev_anchor_hash, anchored_at, sink
        ) VALUES (%s, 1, %s, NULL, now(), 'file')
        """,
        (run_id, "a" * 64),
    )


def test_anchor_is_append_only(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    _insert_anchor(db, run_id)
    with pytest.raises(psycopg.errors.RaiseException, match="ANCHOR_IMMUTABLE"):
        db.execute("UPDATE audit.anchor SET head_hash = %s WHERE run_id = %s", ("b" * 64, run_id))
    with pytest.raises(psycopg.errors.RaiseException, match="ANCHOR_IMMUTABLE"):
        db.execute("DELETE FROM audit.anchor WHERE run_id = %s", (run_id,))


def test_anchor_grants(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_app','audit.anchor','SELECT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','audit.anchor','INSERT')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_audit','audit.anchor','INSERT')"
    ).fetchone() == (True,)
    for role in ("immune_readonly", "immune_eval", "immune_audit"):
        assert db.execute(
            "SELECT has_table_privilege(%s,'audit.anchor','SELECT')", (role,)
        ).fetchone() == (True,), role


def test_recovery_drill_accepts_phase8_types(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    for drill_type in ("projection_swap", "audit_anchor", "backup_restore"):
        db.execute(
            """
            INSERT INTO ops.recovery_drill (
                drill_id, run_id, drill_type, status, started_at, completed_at
            ) VALUES (%s, %s, %s, 'pass', now(), now())
            """,
            (uuid4(), run_id, drill_type),
        )
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(
            """
            INSERT INTO ops.recovery_drill (drill_id, run_id, drill_type, status, started_at)
            VALUES (%s, %s, 'unknown_type', 'pass', now())
            """,
            (uuid4(), run_id),
        )


def test_audit_anchor_mismatch_is_detected(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    engine = create_database_engine(db_url.replace("postgresql://", "postgresql+psycopg://", 1))
    try:
        audit = PostgresAuditRepository(engine)
        audit.append(
            run_id=run_id,
            event_type="approval.created",
            actor_role="triage",
            payload={"x": 1},
            occurred_at=datetime.now(tz=UTC),
        )
        service = AuditAnchorService(
            audit_repository=audit,
            anchor_repository=PostgresAuditAnchorRepository(engine),
            clock=FixedClock(),
        )
        service.anchor(run_id, sink=AnchorSink.FILE)
        assert service.verify(run_id).ok is True
        audit.append(
            run_id=run_id,
            event_type="approval.created",
            actor_role="triage",
            payload={"x": 2},
            occurred_at=datetime.now(tz=UTC),
        )
        verification = service.verify(run_id)
        assert verification.ok is False
        assert verification.reason_code == "AUDIT_ANCHOR_MISMATCH"
    finally:
        engine.dispose()


def test_projection_pointer_grants(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_app','twin.projection_pointer','UPDATE')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_readonly','twin.projection_pointer','INSERT')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_eval','twin.projection_pointer','SELECT')"
    ).fetchone() == (True,)

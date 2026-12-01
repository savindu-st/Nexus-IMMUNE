from __future__ import annotations

import psycopg
import pytest

from tests.integration.db.support import ensure_run, insert_observation_event, new_run_id

pytestmark = pytest.mark.db


def _as_role(
    db_url: str, role: str, sql: str, params: tuple[object, ...] = ()
) -> tuple[object, ...] | None:
    with psycopg.connect(db_url, autocommit=True) as connection:
        connection.execute(f"SET ROLE {role}")
        try:
            return connection.execute(sql, params).fetchone()
        finally:
            connection.execute("RESET ROLE")


def test_engine_has_no_truth_access(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    assert db.execute(
        "SELECT has_schema_privilege('immune_app','sim_truth','USAGE')"
    ).fetchone() == (False,)
    db.execute("CREATE TABLE IF NOT EXISTS sim_truth.probe (x integer)")
    try:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            _as_role(db_url, "immune_app", "SELECT * FROM sim_truth.probe")
    finally:
        db.execute("DROP TABLE IF EXISTS sim_truth.probe")


def test_simulator_has_no_engine_access(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_schema_privilege('immune_simulator','ingestion','USAGE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_simulator','ingestion.event_log','INSERT')"
    ).fetchone() == (False,)


def test_engine_cannot_delete_event_log(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    insert_observation_event(db, run_id)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','ingestion.event_log','DELETE')"
    ).fetchone() == (False,)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _as_role(db_url, "immune_app", "DELETE FROM ingestion.event_log WHERE run_id=%s", (run_id,))


def test_engine_cannot_mutate_approval_use(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_app','triage.approval_use','INSERT')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','triage.approval_use','UPDATE')"
    ).fetchone() == (False,)


def test_audit_role_cannot_update_or_delete(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_audit','audit.audit_log','UPDATE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_audit','audit.audit_log','DELETE')"
    ).fetchone() == (False,)


def test_only_audit_role_can_read_approver_identity(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    for role in ("immune_app", "immune_readonly", "immune_eval", "immune_control_writer"):
        assert db.execute(
            "SELECT has_table_privilege(%s,'audit.approval_identity','SELECT')", (role,)
        ).fetchone() == (False,), role
    assert db.execute(
        "SELECT has_table_privilege('immune_audit','audit.approval_identity','SELECT')"
    ).fetchone() == (True,)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _as_role(db_url, "immune_readonly", "SELECT * FROM audit.approval_identity")


def test_control_writer_cannot_update_approvals(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_control_writer','triage.approval','UPDATE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_control_writer','ingestion.event_log','INSERT')"
    ).fetchone() == (True,)


def test_phase1_evidence_grants_are_least_privilege(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_app','triage.evidence_card','INSERT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','triage.evidence_card','UPDATE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_readonly','triage.evidence_card','SELECT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_simulator','triage.evidence_card','SELECT')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','ops.worker_cursor','UPDATE')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_schema_privilege('immune_readonly','twin','USAGE')"
    ).fetchone() == (True,)
    assert db.execute("SELECT has_schema_privilege('immune_eval','ops','USAGE')").fetchone() == (
        True,
    )


def test_readonly_cannot_read_truth(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_schema_privilege('immune_readonly','sim_truth','USAGE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_schema_privilege('immune_eval','sim_truth','USAGE')"
    ).fetchone() == (True,)

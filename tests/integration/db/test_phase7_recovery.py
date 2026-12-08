from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest

from tests.integration.db.support import ensure_run, new_run_id

pytestmark = pytest.mark.db


def test_phase7_schema_and_dead_letter_terminal_updates(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    version = db.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version == ("0018",)
    run_id = new_run_id()
    ensure_run(db, run_id)
    db.execute(
        """
        INSERT INTO ops.dead_letter (run_id, event_offset, reason_code, payload_sha256)
        VALUES (%s, 1, 'processing_error', %s)
        RETURNING dead_letter_id
        """,
        (run_id, b"\x01" * 32),
    )
    dead_letter_id = db.execute(
        "SELECT dead_letter_id FROM ops.dead_letter WHERE run_id=%s", (run_id,)
    ).fetchone()[0]
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "UPDATE ops.dead_letter SET reason_code='other' WHERE run_id=%s AND dead_letter_id=%s",
            (run_id, dead_letter_id),
        )
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "DELETE FROM ops.dead_letter WHERE run_id=%s AND dead_letter_id=%s",
            (run_id, dead_letter_id),
        )
    db.execute(
        """
        UPDATE ops.dead_letter
        SET replay_attempts = replay_attempts + 1,
            last_replay_at = now(),
            resolution_code = 'poison'
        WHERE run_id=%s AND dead_letter_id=%s
        """,
        (run_id, dead_letter_id),
    )
    row = db.execute(
        """
        SELECT replay_attempts, resolution_code, resolved_at
        FROM ops.dead_letter WHERE run_id=%s AND dead_letter_id=%s
        """,
        (run_id, dead_letter_id),
    ).fetchone()
    assert row == (1, "poison", None)


def test_recovery_ledger_is_append_only(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    drill_id = str(uuid4())
    db.execute(
        """
        INSERT INTO ops.recovery_drill (
            drill_id, run_id, drill_type, from_offset, to_offset, status,
            started_at, completed_at, metadata
        ) VALUES (%s, %s, 'archive_restore', 1, 2, 'pass', %s, %s, '{}'::jsonb)
        """,
        (drill_id, run_id, datetime.now(tz=UTC), datetime.now(tz=UTC)),
    )
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute("UPDATE ops.recovery_drill SET status='fail' WHERE drill_id=%s", (drill_id,))
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute("DELETE FROM ops.recovery_drill WHERE drill_id=%s", (drill_id,))


def test_phase7_grant_matrix(db: psycopg.Connection[tuple[object, ...]]) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_app','ops.dead_letter','SELECT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','ops.dead_letter','INSERT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','ops.dead_letter','DELETE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_column_privilege('immune_app','ops.dead_letter','replay_attempts','UPDATE')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_column_privilege('immune_app','ops.dead_letter','reason_code','UPDATE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','ops.recovery_drill','INSERT')"
    ).fetchone() == (True,)
    for role in ("immune_readonly", "immune_audit", "immune_eval"):
        assert db.execute(
            "SELECT has_table_privilege(%s,'ops.recovery_drill','SELECT')", (role,)
        ).fetchone() == (True,), role
    assert db.execute(
        "SELECT has_table_privilege('immune_app','ingestion.event_log','DELETE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_schema_privilege('immune_app','sim_truth','USAGE')"
    ).fetchone() == (False,)

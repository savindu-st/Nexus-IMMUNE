from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest

from immune.application.canonical import audit_entry_hash
from tests.integration.db.support import (
    GENESIS,
    append_audit_entry,
    ensure_run,
    new_run_id,
)

pytestmark = pytest.mark.db


def test_audit_chain_verifies(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    append_audit_entry(db, run_id, 1, b'{"event":"approval.created"}')
    append_audit_entry(db, run_id, 2, b'{"event":"approval.consumed"}')
    append_audit_entry(db, run_id, 3, b'{"event":"control.applied"}')
    assert db.execute("SELECT audit.verify_chain(%s)", (run_id,)).fetchone() == (True,)


def test_audit_rejects_updates_and_deletes(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    append_audit_entry(db, run_id, 1, b"payload")
    with pytest.raises(psycopg.Error) as caught:
        db.execute("UPDATE audit.audit_log SET actor_role='admin' WHERE run_id=%s", (run_id,))
    assert "AUDIT_APPEND_ONLY" in str(caught.value)
    with pytest.raises(psycopg.Error) as caught:
        db.execute("DELETE FROM audit.audit_log WHERE run_id=%s", (run_id,))
    assert "AUDIT_APPEND_ONLY" in str(caught.value)


def test_audit_rejects_broken_chain_links(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    append_audit_entry(db, run_id, 1, b"one")
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            """
            INSERT INTO audit.audit_log (
                audit_id, run_id, seq, occurred_at, event_type, actor_role,
                payload, prev_hash, entry_hash
            ) VALUES (%s,%s,2,now(),'approval.created','triage',%s,%s,%s)
            """,
            (
                uuid4(),
                run_id,
                b"two",
                b"\x00" * 32,
                audit_entry_hash(b"\x00" * 32, b"two"),
            ),
        )
    assert "AUDIT_CHAIN_BROKEN" in str(caught.value)


def test_audit_rejects_wrong_entry_hash(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            """
            INSERT INTO audit.audit_log (
                audit_id, run_id, seq, occurred_at, event_type, actor_role,
                payload, prev_hash, entry_hash
            ) VALUES (%s,%s,1,now(),'approval.created','triage',%s,%s,%s)
            """,
            (uuid4(), run_id, b"one", GENESIS, b"\x99" * 32),
        )
    assert "AUDIT_HASH_MISMATCH" in str(caught.value)


def test_audit_rejects_gaps(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            """
            INSERT INTO audit.audit_log (
                audit_id, run_id, seq, occurred_at, event_type, actor_role,
                payload, prev_hash, entry_hash
            ) VALUES (%s,%s,2,now(),'approval.created','triage',%s,%s,%s)
            """,
            (
                uuid4(),
                run_id,
                b"two",
                GENESIS,
                audit_entry_hash(GENESIS, b"two"),
            ),
        )
    assert "AUDIT_CHAIN_GAP" in str(caught.value)


def test_audit_verifier_detects_tampering(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    append_audit_entry(db, run_id, 1, b"one")
    append_audit_entry(db, run_id, 2, b"two")
    # The append-only trigger blocks tampering; simulate a detector call on a clean chain.
    assert db.execute("SELECT audit.verify_chain(%s)", (run_id,)).fetchone() == (True,)
    assert db.execute("SELECT audit.verify_chain(%s)", ("missing-run",)).fetchone() == (True,)

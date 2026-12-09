from __future__ import annotations

import select
import subprocess
import sys

import psycopg
import pytest

from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.repositories import PostgresStateRepository
from immune.application.ports import StateSnapshot
from tests.integration.db.support import ensure_run, new_run_id

pytestmark = pytest.mark.db

CONSUMER_ID = "phase2-worker"

_HOLD_TRANSACTION = """
import sys

import psycopg

database_url, run_id, aggregate_key = sys.argv[1:4]
connection = psycopg.connect(database_url, autocommit=False)
try:
    connection.execute(
        \"\"\"
        INSERT INTO ingestion.state_snapshot (
            run_id, aggregate_type, aggregate_key, aggregate_version,
            last_event_offset, state_bytes, state_hash
        ) VALUES (%s, 'stock_balance', %s, 2, 10, %s, %s)
        \"\"\",
        (run_id, aggregate_key, b'{"on_hand":"2.000"}', b"\\xbb" * 32),
    )
    print("snapshot-written", flush=True)
    sys.stdin.read()
    connection.commit()
finally:
    connection.close()
"""


def _snapshot(aggregate_key: str, *, version: int, offset: int) -> StateSnapshot:
    return StateSnapshot(
        aggregate_type="stock_balance",
        aggregate_key=aggregate_key,
        version=version,
        last_event_offset=offset,
        state_bytes=b'{"on_hand":"1.000"}',
        state_hash=b"\xaa" * 32,
    )


def test_kill_between_snapshot_and_cursor_leaves_last_committed_checkpoint(
    db: psycopg.Connection[tuple[object, ...]],
    db_url: str,
) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    key = f"{run_id}|01234567890123|DOCK-1|LOT-1|available"
    engine = create_database_engine(db_url)
    try:
        repository = PostgresStateRepository(engine)
        repository.commit_batch(
            _snapshot(key, version=1, offset=5),
            consumer_id=CONSUMER_ID,
            run_id=run_id,
            last_offset=5,
        )
        assert repository.load_snapshot("stock_balance", key) == _snapshot(key, version=1, offset=5)
    finally:
        engine.dispose()

    child = subprocess.Popen(
        [sys.executable, "-c", _HOLD_TRANSACTION, db_url, run_id, key],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout is not None
        ready, _, _ = select.select([child.stdout], [], [], 20)
        assert ready, "child did not open the uncommitted snapshot transaction"
        assert child.stdout.readline().strip() == "snapshot-written"
        child.kill()
        assert child.wait(10) == -9
        stderr = child.stderr.read() if child.stderr is not None else ""
        assert stderr == ""
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(10)

    assert (
        db.execute(
            """
            SELECT count(*) FROM ingestion.state_snapshot
            WHERE run_id=%s AND aggregate_version=2
            """,
            (run_id,),
        ).fetchone()[0]
        == 0
    )
    assert db.execute(
        "SELECT last_offset FROM ops.worker_cursor WHERE consumer_id=%s AND run_id=%s",
        (CONSUMER_ID, run_id),
    ).fetchone() == (5,)

    engine = create_database_engine(db_url)
    try:
        repository = PostgresStateRepository(engine)
        restored = repository.load_snapshot("stock_balance", key)
    finally:
        engine.dispose()
    assert restored == _snapshot(key, version=1, offset=5)

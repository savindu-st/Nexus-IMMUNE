from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.event_store import PostgresEventStore
from immune.domain.events import parse_event
from immune.workers.maintenance import main
from tests.integration.db.support import ensure_run, new_run_id

pytestmark = pytest.mark.db

FIXTURE = Path(__file__).parents[2] / "fixtures" / "events" / "receipt.json"


def _append_receipts(store: PostgresEventStore, run_id: str, count: int) -> None:
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for index in range(count):
        payload = dict(base)
        payload["run_id"] = run_id
        payload["event_id"] = str(uuid4())
        payload["source_seq"] = 10_000 + index
        payload["occurred_at"] = f"2026-01-05T08:{15 + index:02d}:00Z"
        store.append(parse_event(payload))


def _dead_letter(
    db: psycopg.Connection[tuple[object, ...]],
    run_id: str,
    *,
    event_offset: int,
    payload_sha256: bytes,
) -> int:
    db.execute(
        """
        INSERT INTO ops.dead_letter (run_id, event_offset, reason_code, payload_sha256)
        VALUES (%s, %s, 'processing_error', %s)
        """,
        (run_id, event_offset, payload_sha256),
    )
    return int(
        db.execute(
            "SELECT max(dead_letter_id) FROM ops.dead_letter WHERE run_id=%s", (run_id,)
        ).fetchone()[0]
    )


def test_dlq_engine_reprocess_resolves_and_stays_idempotent(
    db: psycopg.Connection[tuple[object, ...]],
    db_url: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    engine = create_database_engine(db_url)
    try:
        store = PostgresEventStore(engine)
        _append_receipts(store, run_id, 3)
        target = list(store.read_events(run_id))[-1]
        dead_letter_id = _dead_letter(
            db, run_id, event_offset=target.offset, payload_sha256=target.canonical_hash
        )

        assert (
            main(
                [
                    "dlq-replay",
                    "--database-url",
                    db_url,
                    "--run-id",
                    run_id,
                    "--dead-letter-id",
                    str(dead_letter_id),
                    "--reprocess",
                ]
            )
            == 0
        )
        first = json.loads(capsys.readouterr().out)
        assert first["reprocessed_by"] == "engine"
        assert first["replay"]["payload_matched"] is True
        assert first["replay"]["events_replayed"] == 3
        assert first["dead_letter"]["resolution_code"] == "replayed"
        assert first["dead_letter"]["resolved_at"] is not None
        assert first["drill"]["status"] == "pass"
        assert first["drill"]["metadata"]["reprocessed_by"] == "engine"
        assert first["drill"]["metadata"]["replay"]["events_replayed"] == 3

        assert (
            main(
                [
                    "dlq-replay",
                    "--database-url",
                    db_url,
                    "--run-id",
                    run_id,
                    "--dead-letter-id",
                    str(dead_letter_id),
                    "--reprocess",
                ]
            )
            == 0
        )
        second = json.loads(capsys.readouterr().out)
        assert second["dead_letter"]["resolution_code"] == "already_applied"
        assert second["dead_letter"]["replay_attempts"] == 2
        assert second["replay"] is None
        assert store.count_events(run_id) == 3
    finally:
        engine.dispose()


def test_dlq_reprocess_keeps_a_changed_payload_visible_as_poison(
    db: psycopg.Connection[tuple[object, ...]],
    db_url: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    engine = create_database_engine(db_url)
    try:
        store = PostgresEventStore(engine)
        _append_receipts(store, run_id, 2)
        target = list(store.read_events(run_id))[-1]
        dead_letter_id = _dead_letter(
            db, run_id, event_offset=target.offset, payload_sha256=b"\x00" * 32
        )

        assert (
            main(
                [
                    "dlq-replay",
                    "--database-url",
                    db_url,
                    "--run-id",
                    run_id,
                    "--dead-letter-id",
                    str(dead_letter_id),
                    "--reprocess",
                ]
            )
            == 0
        )
        payload = json.loads(capsys.readouterr().out)
        assert payload["dead_letter"]["resolution_code"] == "poison"
        assert payload["dead_letter"]["resolved_at"] is None
        assert payload["dead_letter"]["replay_attempts"] == 1
        assert payload["replay"]["payload_matched"] is False
        assert payload["replay"]["events_replayed"] == 0
        assert payload["drill"]["status"] == "fail"

        unresolved = db.execute(
            """
            SELECT replay_attempts, resolution_code, resolved_at
            FROM ops.dead_letter WHERE run_id=%s AND dead_letter_id=%s
            """,
            (run_id, dead_letter_id),
        ).fetchone()
        assert unresolved == (1, "poison", None)
    finally:
        engine.dispose()

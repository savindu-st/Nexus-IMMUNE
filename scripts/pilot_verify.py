#!/usr/bin/env python3
"""Restore verification for the pilot backup drill (Phase 8, OPS2).

Reads the restored database, verifies the event count, audit chain, audit anchor and the
rebuilt state hash, and prints one JSON document. It never reads truth.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from immune.adapters.clock.system import SystemClock
from immune.adapters.db.audit_anchor import PostgresAuditAnchorRepository
from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.db.rebuild import rebuild_projection
from immune.adapters.db.triage import PostgresAuditRepository
from immune.application.audit_anchor import AuditAnchorService


def verify(database_url: str, run_id: str) -> dict[str, object]:
    engine = create_database_engine(database_url)
    try:
        store = PostgresEventStore(engine)
        events = store.count_events(run_id)
        audit = PostgresAuditRepository(engine)
        anchor = AuditAnchorService(
            audit_repository=audit,
            anchor_repository=PostgresAuditAnchorRepository(engine),
            clock=SystemClock(),
        )
        verification = anchor.verify(run_id)
        rebuilt = rebuild_projection(engine, run_id)
        return {
            "run_id": run_id,
            "events": events,
            "audit_chain_ok": bool(audit.verify(run_id)),
            "audit_head": audit.head_hash(run_id),
            "anchor_status": verification.status.value,
            "audit_anchor_ok": verification.ok,
            "expected_state_hash": rebuilt.expected_state_hash,
            "actual_state_hash": rebuilt.actual_state_hash,
            "state_hash_equal": rebuilt.equal,
        }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a restored IMMUNE database")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--expected-events", type=int, default=None)
    parser.add_argument("--expected-state-hash", default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    result = verify(args.database_url, args.run_id)
    if args.expected_events is not None:
        result["event_count_matches"] = result["events"] == args.expected_events
    if args.expected_state_hash:
        result["state_hash_matches"] = result["actual_state_hash"] == args.expected_state_hash
    payload = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    ok = bool(
        result["audit_chain_ok"] and result["state_hash_equal"] and result["anchor_status"] == "ok"
    )
    if args.expected_events is not None:
        ok = ok and bool(result.get("event_count_matches"))
    if args.expected_state_hash:
        ok = ok and bool(result.get("state_hash_matches"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

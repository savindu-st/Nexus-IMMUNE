"""Phase 7 operations CLI: archive, restore, retention and dead-letter replay (REC8).

Retention is dry-run by default. A destructive run requires ``--apply`` and a separate
``--maintenance-url`` credential; the application role must never hold DELETE on the event
log. Every command records an append-only recovery drill and prints machine-readable JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from immune.adapters.clock.system import SystemClock
from immune.adapters.db.archive import (
    apply_retention,
    archive_range,
    restore_archive,
    retention_plan,
)
from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.rebuild import rebuild_projection, replay_event_through_engine
from immune.adapters.db.recovery import PostgresRecoveryRepository
from immune.application.recovery import RecoveryService
from immune.domain.recovery import DeadLetterRecord, ResolutionCode


def _engine(url: str) -> Any:
    return create_database_engine(url)


def _service(url: str) -> tuple[Any, RecoveryService]:
    engine = _engine(url)
    return engine, RecoveryService(PostgresRecoveryRepository(engine), SystemClock())


def _cmd_archive(args: argparse.Namespace) -> int:
    engine, service = _service(args.database_url)
    result = archive_range(
        engine,
        run_id=args.run_id,
        from_offset=args.from_offset,
        to_offset=args.to_offset,
        archive_root=args.archive_root,
    )
    drill = service.record_archive(
        run_id=args.run_id,
        from_offset=int(result["from_offset"]),
        to_offset=int(result["to_offset"]),
        archive_id=int(result["archive_id"]),
        expected_hash=str(result["sha256"]).removeprefix("sha256:"),
        actual_hash=str(result["sha256"]).removeprefix("sha256:"),
        metadata={"event_count": result["event_count"]},
    )
    result["drill_id"] = str(drill.drill_id)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0


def _cmd_restore(args: argparse.Namespace) -> int:
    engine, service = _service(args.database_url)
    result = restore_archive(
        engine,
        archive_path=args.archive,
        run_id=args.run_id,
        verify=True,
    )
    drill = service.record_archive(
        run_id=str(result["run_id"]),
        from_offset=int(result["first_offset"]),
        to_offset=int(result["last_offset"]),
        archive_id=None,
        expected_hash=str(result["sha256"]).removeprefix("sha256:"),
        actual_hash=str(result["sha256"]).removeprefix("sha256:"),
        metadata={"events": result["events"], "inserted": result["inserted"]},
    )
    result["drill_id"] = str(drill.drill_id)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0


def _cmd_retention(args: argparse.Namespace) -> int:
    engine, service = _service(args.database_url)
    plan = retention_plan(
        engine,
        run_id=args.run_id,
        now=datetime.now(tz=UTC),
        retain_days=args.retain_days,
        limit=args.limit,
    )
    if not plan["eligible"]:
        print(json.dumps({**plan, "dry_run": True, "deleted": 0}, indent=2, sort_keys=True))
        return 0
    if not plan["archived"]:
        raise ValueError(
            "retention refused: the eligible range is not covered by a verified archive"
        )
    deleted = 0
    if args.apply:
        if not args.maintenance_url:
            raise ValueError("--apply requires --maintenance-url (a separate DELETE credential)")
        maintenance = _engine(args.maintenance_url)
        deleted = apply_retention(
            maintenance,
            run_id=args.run_id,
            offsets=list(plan["offsets"]),
            archive_sha256=list(plan["sha256"]),
        )
    drill = service.record_retention(
        run_id=args.run_id,
        from_offset=int(plan["from_offset"]),
        to_offset=int(plan["to_offset"]),
        dry_run=not args.apply,
        deleted_rows=deleted,
        reason_code="retention_applied" if args.apply else "retention_dry_run",
    )
    print(
        json.dumps(
            {
                **plan,
                "dry_run": not args.apply,
                "deleted": deleted,
                "drill_id": str(drill.drill_id),
            },
            indent=2,
            sort_keys=True,
            default=str,
        )
    )
    return 0


def _cmd_dlq_replay(args: argparse.Namespace) -> int:
    engine, service = _service(args.database_url)
    replay_result = None

    def engine_replay(record: DeadLetterRecord) -> ResolutionCode:
        nonlocal replay_result
        if record.resolved_at is not None:
            return ResolutionCode.ALREADY_APPLIED
        if record.event_offset is None:
            return ResolutionCode.POISON
        replay_result = replay_event_through_engine(
            engine,
            args.run_id,
            record.event_offset,
            bytes.fromhex(record.payload_sha256),
        )
        evidence["replay"] = replay_result.to_dict()
        if not replay_result.payload_matched:
            return ResolutionCode.POISON
        return ResolutionCode.REPLAYED

    def operator_replay(_record: DeadLetterRecord) -> ResolutionCode:
        return ResolutionCode(args.outcome)

    replay: Callable[[DeadLetterRecord], ResolutionCode]
    if args.reprocess:
        replay = engine_replay
        reprocessed_by = "engine"
    else:
        replay = operator_replay
        reprocessed_by = "operator_confirmed"
    evidence: dict[str, Any] = {"reprocessed_by": reprocessed_by, "replay": None}

    record, drill = service.replay_dead_letter(
        args.run_id,
        args.dead_letter_id,
        replay,
        metadata=evidence,
    )
    print(
        json.dumps(
            {
                "dead_letter": record.to_dict(),
                "drill": drill.to_dict(),
                "reprocessed_by": reprocessed_by,
                "replay": replay_result.to_dict() if replay_result is not None else None,
            },
            indent=2,
            sort_keys=True,
            default=str,
        )
    )
    return 0


def _cmd_rebuild(args: argparse.Namespace) -> int:
    engine, service = _service(args.database_url)
    result = rebuild_projection(engine, args.run_id)
    drill = service.record_projection(
        run_id=args.run_id,
        expected_hash=result.expected_state_hash,
        actual_hash=result.actual_state_hash,
        events=result.events,
        feature_windows=result.feature_windows,
    )
    print(
        json.dumps({**result.to_dict(), "drill_id": str(drill.drill_id)}, indent=2, sort_keys=True)
    )
    return 0 if result.equal else 1


def _cmd_status(args: argparse.Namespace) -> int:
    _engine_value, service = _service(args.database_url)
    drills = service.list_drills(args.run_id, limit=args.limit)
    dead_letters = service.list_dead_letters(args.run_id, unresolved_only=False)
    print(
        json.dumps(
            {
                "run_id": args.run_id,
                "drills": [drill.to_dict() for drill in drills],
                "dead_letters": [row.to_dict() for row in dead_letters],
            },
            indent=2,
            sort_keys=True,
            default=str,
        )
    )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="IMMUNE Phase 7 maintenance")
    sub = parser.add_subparsers(dest="command", required=True)
    archive = sub.add_parser("archive")
    archive.add_argument("--database-url", required=True)
    archive.add_argument("--run-id", required=True)
    archive.add_argument("--from-offset", type=int, required=True)
    archive.add_argument("--to-offset", type=int, required=True)
    archive.add_argument("--archive-root", type=Path, default=Path("artifacts/archive"))
    archive.set_defaults(handler=_cmd_archive)
    restore = sub.add_parser("restore")
    restore.add_argument("--database-url", required=True)
    restore.add_argument("--archive", type=Path, required=True)
    restore.add_argument("--run-id", default=None)
    restore.set_defaults(handler=_cmd_restore)
    retention = sub.add_parser("retention")
    retention.add_argument("--database-url", required=True)
    retention.add_argument("--maintenance-url", default=None)
    retention.add_argument("--run-id", required=True)
    retention.add_argument("--retain-days", type=int, default=90)
    retention.add_argument("--limit", type=int, default=5_000)
    retention.add_argument("--apply", action="store_true")
    retention.set_defaults(handler=_cmd_retention)
    dlq = sub.add_parser("dlq-replay")
    dlq.add_argument("--database-url", required=True)
    dlq.add_argument("--run-id", required=True)
    dlq.add_argument("--dead-letter-id", type=int, required=True)
    mode = dlq.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--reprocess",
        action="store_true",
        help="replay the event through the engine instead of recording an operator outcome",
    )
    mode.add_argument(
        "--outcome",
        choices=[code.value for code in ResolutionCode],
        help="record an operator-confirmed resolution without engine replay",
    )
    dlq.set_defaults(handler=_cmd_dlq_replay)
    rebuild = sub.add_parser("rebuild")
    rebuild.add_argument("--database-url", required=True)
    rebuild.add_argument("--run-id", required=True)
    rebuild.set_defaults(handler=_cmd_rebuild)
    status = sub.add_parser("status")
    status.add_argument("--database-url", required=True)
    status.add_argument("--run-id", required=True)
    status.add_argument("--limit", type=int, default=100)
    status.set_defaults(handler=_cmd_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (ValueError, LookupError) as exc:
        print(f"maintenance refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main"]

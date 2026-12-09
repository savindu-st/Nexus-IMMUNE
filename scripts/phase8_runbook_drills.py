#!/usr/bin/env python3
"""Local runbook drills for Phase 8 (OPS4).

Each drill exercises the same code path as the operator CLI/script. Docker-only and managed
service drills are recorded ``not_run`` with a reason; they never become a pass. The result is
written to ``artifacts/reports/phase8/runbook_drills.json``.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _fixture(name: str, *, run_id: str, occurred_at: str, seq: int) -> dict[str, Any]:
    raw = json.loads((ROOT / "tests" / "fixtures" / "events" / f"{name}.json").read_text())
    raw["run_id"] = run_id
    raw["occurred_at"] = occurred_at
    raw["source_seq"] = seq
    return raw


def _event(name: str, *, run_id: str, occurred_at: str, seq: int) -> Any:
    from immune.domain.events import parse_event

    return parse_event(_fixture(name, run_id=run_id, occurred_at=occurred_at, seq=seq))


def _drill(database_url: str, run_id: str, report: dict[str, Any]) -> None:
    from immune.adapters.clock.system import SystemClock
    from immune.adapters.db.archive import archive_range, restore_archive
    from immune.adapters.db.audit_anchor import PostgresAuditAnchorRepository
    from immune.adapters.db.engine import create_database_engine
    from immune.adapters.db.event_store import PostgresEventStore
    from immune.adapters.db.rebuild import rebuild_projection, replay_event_through_engine
    from immune.adapters.db.triage import PostgresAuditRepository
    from immune.application.audit_anchor import AuditAnchorService
    from immune.domain.audit import AnchorSink

    engine = create_database_engine(database_url)
    try:
        store = PostgresEventStore(engine)
        store.ensure_run(run_id, mode="demo")
        events = [
            _event("receipt", run_id=run_id, occurred_at="2026-01-05T08:00:00Z", seq=1),
            _event("tick", run_id=run_id, occurred_at="2026-01-05T09:30:00Z", seq=1),
            _event("count", run_id=run_id, occurred_at="2026-01-05T09:31:00Z", seq=1),
        ]
        for event in events:
            store.append(event)
        records = list(store.read_events(run_id, after_offset=0, limit=100))
        if len(records) < 2:
            raise AssertionError("drill events were not persisted")

        # DLQ replay: record a dead letter for the second event with its real canonical hash.
        target = records[1]
        from immune.adapters.db.twin import PostgresTwinRuntimeRepository

        PostgresTwinRuntimeRepository(engine).save_dead_letter(
            run_id=run_id,
            event_offset=target.offset,
            reason_code="drill",
            payload_sha256=target.canonical_hash,
        )
        replay = replay_event_through_engine(engine, run_id, target.offset, target.canonical_hash)
        report["dlq_replay"] = {
            "status": "pass" if replay.payload_matched and replay.events_replayed >= 2 else "fail",
            "detail": replay.to_dict(),
        }

        # Archive and restore; restoring the same offsets is idempotent.
        archive_root = Path("artifacts/drills/archive")
        archive = archive_range(
            engine,
            run_id=run_id,
            from_offset=records[0].offset,
            to_offset=records[-1].offset,
            archive_root=archive_root,
        )
        restored = restore_archive(
            engine, archive_path=Path(archive["uri"]), run_id=run_id, verify=True
        )
        report["archive_restore"] = {
            "status": "pass" if restored["inserted"] == 0 else "fail",
            "detail": {"archive": archive["sha256"], "restored": restored["inserted"]},
        }

        # Live pipeline to persist a projection, then rebuild and swap.
        from immune.adapters.live_pipeline import LivePipeline

        pipeline = LivePipeline(engine=engine, run_id=run_id)
        pipeline.poll()
        rebuilt = rebuild_projection(engine, run_id)
        report["projection_rebuild"] = {
            "status": "pass" if rebuilt.equal else "fail",
            "detail": rebuilt.to_dict(),
        }

        from immune.adapters.db.rebuild import swap_projection

        try:
            swapped = swap_projection(
                engine,
                run_id=run_id,
                from_revision="drill-blue",
                to_revision="drill-green",
                expected_state_hash=rebuilt.expected_state_hash,
                actual_state_hash=rebuilt.actual_state_hash,
                quiesce_seconds=0.0,
            )
            report["projection_swap"] = {"status": "pass", "detail": swapped}
        except Exception as exc:
            report["projection_swap"] = {"status": "fail", "reason": type(exc).__name__}

        # Audit anchor append and verify.
        audit = PostgresAuditRepository(engine)
        audit.append(
            run_id=run_id,
            event_type="maintenance.runbook_drill",
            actor_role="maintenance",
            payload={"drill": "audit_anchor"},
            occurred_at=datetime.now(tz=UTC),
        )
        anchor = AuditAnchorService(
            audit_repository=audit,
            anchor_repository=PostgresAuditAnchorRepository(engine),
            clock=SystemClock(),
        )
        result = anchor.anchor(run_id, sink=AnchorSink.FILE)
        verification = anchor.verify(run_id)
        report["audit_anchor"] = {
            "status": "pass" if verification.ok else "fail",
            "detail": {
                "anchor": result.record.to_dict(),
                "verification": verification.to_dict(),
            },
        }

        # Retention dry-run is always safe; apply needs a separate credential.
        from immune.workers.maintenance_scheduler import run_retention_once

        maintenance_url = os.getenv("IMMUNE_MAINTENANCE_DATABASE_URL")
        dry = run_retention_once(
            database_url=database_url,
            maintenance_url=maintenance_url,
            run_id=run_id,
            apply=False,
        )
        report["retention_dry_run"] = {
            "status": "pass" if all(row["status"] == "pass" for row in dry["results"]) else "fail",
            "detail": dry,
        }
        if maintenance_url:
            with engine.begin() as connection:
                connection.exec_driver_sql(
                    "UPDATE ingestion.event_log "
                    "SET ingested_at = now() - interval '200 days' WHERE run_id = %s",
                    (run_id,),
                )
            applied = run_retention_once(
                database_url=database_url,
                maintenance_url=maintenance_url,
                run_id=run_id,
                apply=True,
            )
            report["retention_apply"] = {
                "status": (
                    "pass" if all(row["status"] == "pass" for row in applied["results"]) else "fail"
                ),
                "detail": applied,
            }
        else:
            report["retention_apply"] = {
                "status": "not_run",
                "reason": "IMMUNE_MAINTENANCE_DATABASE_URL is not set",
            }

        # Approval SLA signal: compute the queue and shape the metric path.
        from immune.adapters.db.repositories import PostgresCaseRepository
        from immune.workers.maintenance_scheduler import record_approval_sla

        cases = list(PostgresCaseRepository(engine).list_open(run_id, limit=1000))
        due = record_approval_sla(cases, datetime.now(tz=UTC))
        report["approval_sla"] = {
            "status": "pass",
            "detail": {"open_cases": len(cases), "overdue": due},
        }
    finally:
        engine.dispose()


def _prepare_restore_database(url: str) -> None:
    """Drop and recreate the dedicated drill database named by the restore URL."""
    from urllib.parse import urlparse

    import psycopg

    parsed = urlparse(url.replace("postgresql+psycopg://", "postgresql://", 1))
    database = (parsed.path or "/immune_restore").lstrip("/")
    if not database or database in {"postgres", "template0", "template1"}:
        raise ValueError("refusing to recreate a system database for the restore drill")
    admin_url = parsed._replace(path="/postgres").geturl()
    with psycopg.connect(admin_url, autocommit=True) as connection:
        connection.execute(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)')
        connection.execute(f'CREATE DATABASE "{database}"')


def _backup_drill(report: dict[str, Any], *, run_id: str) -> None:
    restore_url = os.getenv("IMMUNE_RESTORE_DATABASE_URL")
    if not restore_url:
        report["backup_restore"] = {
            "status": "not_run",
            "reason": "IMMUNE_RESTORE_DATABASE_URL is not set",
        }
        return
    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        report["backup_restore"] = {
            "status": "not_run",
            "reason": "PostgreSQL client tools are not installed",
        }
        return
    source_url = os.getenv("IMMUNE_DATABASE_URL")
    if not source_url:
        report["backup_restore"] = {
            "status": "not_run",
            "reason": "IMMUNE_DATABASE_URL is not set",
        }
        return
    backup_run_id = f"{run_id}-backup-{int(datetime.now(tz=UTC).timestamp())}"
    try:
        from immune.adapters.db.engine import create_database_engine
        from immune.adapters.db.event_store import PostgresEventStore
        from immune.adapters.live_pipeline import LivePipeline

        engine = create_database_engine(source_url)
        try:
            store = PostgresEventStore(engine)
            store.ensure_run(backup_run_id, mode="demo")
            store.append(
                _event("receipt", run_id=backup_run_id, occurred_at="2026-01-05T08:00:00Z", seq=1)
            )
            store.append(
                _event("tick", run_id=backup_run_id, occurred_at="2026-01-05T09:30:00Z", seq=1)
            )
            LivePipeline(engine=engine, run_id=backup_run_id).poll()
            from immune.adapters.clock.system import SystemClock
            from immune.adapters.db.audit_anchor import PostgresAuditAnchorRepository
            from immune.adapters.db.triage import PostgresAuditRepository
            from immune.application.audit_anchor import AuditAnchorService
            from immune.domain.audit import AnchorSink

            audit = PostgresAuditRepository(engine)
            audit.append(
                run_id=backup_run_id,
                event_type="maintenance.runbook_drill",
                actor_role="maintenance",
                payload={"drill": "backup_restore"},
                occurred_at=datetime.now(tz=UTC),
            )
            AuditAnchorService(
                audit_repository=audit,
                anchor_repository=PostgresAuditAnchorRepository(engine),
                clock=SystemClock(),
            ).anchor(backup_run_id, sink=AnchorSink.FILE)
        finally:
            engine.dispose()
    except Exception as exc:
        report["backup_restore"] = {
            "status": "fail",
            "reason": "backup_source_run_failed",
            "error_type": type(exc).__name__,
        }
        return
    try:
        _prepare_restore_database(restore_url)
    except Exception as exc:
        report["backup_restore"] = {
            "status": "fail",
            "reason": "restore_database_prepare_failed",
            "error_type": type(exc).__name__,
        }
        return
    backup = subprocess.run(
        ["bash", str(ROOT / "scripts" / "pilot_backup.sh"), "artifacts/drills/backups"],
        capture_output=True,
        text=True,
        check=False,
    )
    if backup.returncode != 0:
        report["backup_restore"] = {
            "status": "fail",
            "reason": "backup_failed",
            "stdout": backup.stdout[-1000:],
            "stderr": backup.stderr[-1000:],
        }
        return
    stamps = sorted((ROOT / "artifacts" / "drills" / "backups").glob("*/"))
    if not stamps:
        report["backup_restore"] = {"status": "fail", "reason": "backup_manifest_missing"}
        return
    env = dict(os.environ)
    env["IMMUNE_RESTORE_DATABASE_URL"] = restore_url
    env["IMMUNE_RUN_ID"] = backup_run_id
    env["IMMUNE_MAINTENANCE_DATABASE_URL"] = restore_url
    restore = subprocess.run(
        ["bash", str(ROOT / "scripts" / "pilot_restore.sh"), str(stamps[-1])],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    report["backup_restore"] = {
        "status": "pass" if restore.returncode == 0 else "fail",
        "reason": "backup_restore_verified" if restore.returncode == 0 else "restore_failed",
        "backup": str(stamps[-1]),
        "backup_run_id": backup_run_id,
        "stdout": restore.stdout[-2000:],
        "stderr": restore.stderr[-1000:],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 8 local runbook drills")
    parser.add_argument(
        "--database-url",
        default=os.getenv("IMMUNE_DATABASE_URL") or os.getenv("IMMUNE_TEST_DATABASE_URL"),
    )
    parser.add_argument(
        "--run-id",
        default=os.getenv("IMMUNE_DRILL_RUN_ID")
        or f"run-phase8-drill-{int(datetime.now(tz=UTC).timestamp())}",
    )
    parser.add_argument("--out", type=Path, default=Path("artifacts/reports/phase8"))
    args = parser.parse_args(argv)
    report: dict[str, Any] = {
        "generated_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "environment": {
            "docker": shutil.which("docker") is not None,
            "pg_dump": shutil.which("pg_dump") is not None,
            "managed_pitr": False,
        },
    }
    if not args.database_url:
        for drill in (
            "dlq_replay",
            "archive_restore",
            "projection_rebuild",
            "projection_swap",
            "audit_anchor",
            "retention_dry_run",
            "retention_apply",
            "approval_sla",
        ):
            report[drill] = {"status": "not_run", "reason": "no database URL"}
    else:
        report["database"] = "configured"
        _drill(args.database_url, args.run_id, report)
    _backup_drill(report, run_id=args.run_id)
    report["docker_notification_wms_ack"] = {
        "status": "not_run",
        "reason": "Docker-only drill; Phase 7 owner deferral remains in effect",
    }
    report["load_50x_100x"] = {
        "status": "not_run",
        "reason": "Phase 7 owner deferral remains in effect",
    }
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "runbook_drills.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    failed = [
        name
        for name, row in report.items()
        if isinstance(row, dict) and row.get("status") == "fail"
    ]
    if failed:
        print(f"runbook drills failed: {failed}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

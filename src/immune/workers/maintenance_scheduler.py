"""Retention scheduler and maintenance worker (Phase 8, OPS1).

Retention is dry-run unless ``IMMUNE_RETENTION_APPLY=1`` **and** a separate
``IMMUNE_MAINTENANCE_DATABASE_URL`` is configured. Every run records one append-only
``ops.recovery_drill`` row. A failed archive aborts the delete and increments an alert metric;
the application role never receives DELETE.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from immune.adapters.clock.system import SystemClock
from immune.adapters.db.archive import (
    apply_retention,
    archive_range,
    list_runs,
    retention_plan,
)
from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.recovery import PostgresRecoveryRepository
from immune.application.recovery import RecoveryService
from immune.domain.recovery import DrillStatus
from immune.observability.metrics import (
    APPROVALS_DUE,
    RETENTION_FAILURES,
    RETENTION_LAST_SUCCESS,
)


def run_retention_once(
    *,
    database_url: str,
    maintenance_url: str | None,
    retain_days: int = 90,
    apply: bool = False,
    archive_root: Path = Path("artifacts/archive"),
    run_id: str | None = None,
    limit: int = 5_000,
) -> dict[str, Any]:
    engine: Engine = create_database_engine(database_url)
    maintenance_engine: Engine | None = (
        create_database_engine(maintenance_url) if maintenance_url else None
    )
    service = RecoveryService(PostgresRecoveryRepository(engine), SystemClock())
    results: list[dict[str, Any]] = []
    try:
        runs = (run_id,) if run_id else list_runs(engine)
        for current in runs:
            started = datetime.now(tz=UTC)
            plan = retention_plan(
                engine,
                run_id=current,
                now=started,
                retain_days=retain_days,
                limit=limit,
            )
            status = DrillStatus.PASS
            reason = "retention_dry_run" if not apply else "retention_applied"
            deleted = 0
            try:
                if plan["eligible"]:
                    archive: dict[str, Any] | None = None
                    if not plan["archived"]:
                        archive = archive_range(
                            engine,
                            run_id=current,
                            from_offset=int(plan["from_offset"]),
                            to_offset=int(plan["to_offset"]),
                            archive_root=archive_root,
                        )
                        plan = retention_plan(
                            engine,
                            run_id=current,
                            now=started,
                            retain_days=retain_days,
                            limit=limit,
                        )
                        if not plan["archived"]:
                            raise ValueError(
                                "retention refused: no verified archive covers the range"
                            )
                    if apply:
                        if maintenance_engine is None:
                            raise ValueError(
                                "retention apply requires IMMUNE_MAINTENANCE_DATABASE_URL"
                            )
                        archive_hashes = (
                            [str(archive["sha256"]).removeprefix("sha256:")]
                            if archive is not None
                            else [str(value) for value in plan.get("sha256", [])]
                        )
                        if not archive_hashes:
                            raise ValueError("retention refused: no archive hash is available")
                        deleted = apply_retention(
                            maintenance_engine,
                            run_id=current,
                            offsets=list(plan["offsets"]),
                            archive_sha256=archive_hashes,
                        )
                RETENTION_LAST_SUCCESS.set(time.time())
            except Exception as exc:
                status = DrillStatus.FAIL
                reason = "retention_failed"
                RETENTION_FAILURES.inc()
                results.append(
                    {
                        "run_id": current,
                        "status": status.value,
                        "reason": reason,
                        "error_type": type(exc).__name__,
                        "attempted_apply": apply,
                    }
                )
                service.record_retention(
                    run_id=current,
                    from_offset=int(plan.get("from_offset") or 0),
                    to_offset=int(plan.get("to_offset") or 0),
                    dry_run=not apply,
                    deleted_rows=0,
                    reason_code=reason,
                )
                continue
            service.record_retention(
                run_id=current,
                from_offset=int(plan.get("from_offset") or 0),
                to_offset=int(plan.get("to_offset") or 0),
                dry_run=not apply,
                deleted_rows=deleted,
                reason_code=reason,
            )
            results.append(
                {
                    "run_id": current,
                    "status": status.value,
                    "reason": reason,
                    "eligible": int(plan["eligible"]),
                    "archived": bool(plan["archived"]),
                    "deleted": deleted,
                    "dry_run": not apply,
                }
            )
    finally:
        engine.dispose()
        if maintenance_engine is not None:
            maintenance_engine.dispose()
    return {
        "retain_days": retain_days,
        "apply": apply,
        "results": results,
    }


def record_approval_sla(cases: list[Any], now: datetime) -> int:
    due = 0
    for case in cases:
        if (
            case.status == "AWAITING_APPROVAL"
            and case.approval_due_at is not None
            and case.approval_due_at < now
        ):
            due += 1
    APPROVALS_DUE.set(due)
    return due


def run_scheduler(
    *,
    stop_event: Any,
    interval_seconds: float = 900.0,
    once: bool = False,
    logger: Any | None = None,
) -> None:
    database_url = os.environ.get("IMMUNE_DATABASE_URL")
    if not database_url:
        raise ValueError("IMMUNE_DATABASE_URL is required for the maintenance scheduler")
    maintenance_url = os.getenv("IMMUNE_MAINTENANCE_DATABASE_URL")
    apply = os.getenv("IMMUNE_RETENTION_APPLY", "0") == "1"
    retain_days = int(os.getenv("IMMUNE_RETENTION_DAYS", "90"))
    archive_root = Path(os.getenv("IMMUNE_ARCHIVE_ROOT", "artifacts/archive"))
    if apply and not maintenance_url:
        raise ValueError("IMMUNE_RETENTION_APPLY=1 requires IMMUNE_MAINTENANCE_DATABASE_URL")
    while not stop_event.is_set():
        try:
            summary = run_retention_once(
                database_url=database_url,
                maintenance_url=maintenance_url,
                retain_days=retain_days,
                apply=apply,
                archive_root=archive_root,
            )
            if logger is not None:
                logger.info("retention_cycle", extra=summary)
        except Exception:
            RETENTION_FAILURES.inc()
            if logger is not None:
                logger.exception("retention_cycle_failed")
        if once:
            break
        stop_event.wait(interval_seconds)


__all__ = ["record_approval_sla", "run_retention_once", "run_scheduler"]

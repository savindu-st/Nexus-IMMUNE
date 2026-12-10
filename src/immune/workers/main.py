"""Process entry points for the demo and pilot profiles.

``worker`` runs the live twin/detection/triage pipeline when a database and run id are
configured. ``control-writer`` reconciles the durable command queue. ``simulator`` plays the
seeded demo datasets through the gateway. ``maintenance`` runs archive-before-delete
retention on a schedule. All roles write a heartbeat file for the container health check.
"""

from __future__ import annotations

import argparse
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any

from immune.adapters.simulator.stub import SimulatorStub
from immune.observability.logging import bind_context, configure_logging, get_logger

HEARTBEAT_DIR = Path(os.getenv("IMMUNE_HEARTBEAT_DIR", "/tmp/immune"))
ROLES = ("worker", "control-writer", "simulator", "maintenance")


def _heartbeat_path(role: str) -> Path:
    return HEARTBEAT_DIR / f"{role}.heartbeat"


def write_heartbeat(role: str) -> None:
    HEARTBEAT_DIR.mkdir(parents=True, exist_ok=True)
    _heartbeat_path(role).write_text(str(time.time()), encoding="utf-8")


def _heartbeat_loop(role: str, stop_event: threading.Event, interval_seconds: float = 5.0) -> None:
    """Keep the container health file fresh while the role's blocking loop runs."""
    while not stop_event.is_set():
        write_heartbeat(role)
        stop_event.wait(interval_seconds)


def _run_simulator(logger: object, stop_event: threading.Event) -> None:
    """The Compose simulator runs the demo CLI directly; this role stays a health stub."""
    logger.info("simulator_status", extra=dict(SimulatorStub().status()))  # type: ignore[attr-defined]
    while not stop_event.is_set():
        write_heartbeat("simulator")
        stop_event.wait(5)


def _run_maintenance(logger: object, stop_event: threading.Event) -> None:
    from immune.workers.maintenance_scheduler import run_scheduler

    once = os.getenv("IMMUNE_MAINTENANCE_ONCE", "0") == "1"
    interval = float(os.getenv("IMMUNE_MAINTENANCE_INTERVAL_SECONDS", "900"))
    if once:
        run_scheduler(stop_event=stop_event, interval_seconds=interval, once=True, logger=logger)
        return

    def run() -> None:
        try:
            run_scheduler(
                stop_event=stop_event,
                interval_seconds=interval,
                once=False,
                logger=logger,
            )
        except Exception:
            logger.exception("maintenance_failed")  # type: ignore[attr-defined]

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    while not stop_event.is_set():
        write_heartbeat("maintenance")
        stop_event.wait(5)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="IMMUNE process worker")
    parser.add_argument("--role", choices=ROLES, required=True)
    args = parser.parse_args(argv)
    configure_logging(os.getenv("IMMUNE_LOG_LEVEL", "INFO"))
    logger = get_logger(f"immune.worker.{args.role}")
    run_id = os.getenv("IMMUNE_RUN_ID")
    bind_context(run_id=run_id)
    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: object) -> None:
        logger.info("worker_signal", extra={"signal": signum})
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    logger.info("worker_started", extra={"role": args.role, "mode": "active"})
    heartbeat_thread = threading.Thread(
        target=_heartbeat_loop,
        args=(args.role, stop_event),
        name=f"{args.role}-heartbeat",
        daemon=True,
    )
    heartbeat_thread.start()
    if args.role == "control-writer":
        mode = os.getenv("IMMUNE_CONTROL_MODE", "shadow").lower()
        logger.info(
            "control_writer_mode",
            extra={
                "mode": mode,
                "wms_credentials": bool(os.getenv("IMMUNE_WMS_BASE_URL")),
            },
        )
        if run_id and os.getenv("IMMUNE_DATABASE_URL"):
            _run_control_writer(run_id, logger, stop_event)
    if args.role == "simulator":
        _run_simulator(logger, stop_event)
    if args.role == "maintenance":
        _run_maintenance(logger, stop_event)
    if args.role == "worker" and run_id and os.getenv("IMMUNE_DATABASE_URL"):
        from immune.adapters.live_pipeline import run_live_worker

        configured = os.getenv("IMMUNE_LIVE_RUNS", "")
        run_ids = [value.strip() for value in configured.split(",") if value.strip()]
        if not run_ids:
            run_ids = [run_id]
        run_live_worker(
            database_url=os.environ["IMMUNE_DATABASE_URL"],
            run_ids=run_ids,
            stop_event=stop_event,
            interval_seconds=2.0,
            logger=logger,
        )
    while not stop_event.is_set():
        write_heartbeat(args.role)
        stop_event.wait(5)
    logger.info("worker_stopped", extra={"role": args.role})
    return 0


def _run_control_writer(run_id: str, logger: object, stop_event: threading.Event) -> None:
    """Reconcile pending/unknown commands, then poll the durable queue."""
    from dataclasses import replace as dataclass_replace

    from immune.adapters.clock.system import SystemClock
    from immune.adapters.db.engine import create_database_engine
    from immune.adapters.db.repositories import PostgresCaseRepository
    from immune.adapters.db.triage import (
        PostgresAuditRepository,
        PostgresControlEventSink,
        PostgresTriageRepository,
    )
    from immune.application.control import ControlWriterService
    from immune.application.triage_config import load_control_policy
    from immune.domain.triage import ExecutionMode

    mode = os.getenv("IMMUNE_CONTROL_MODE", "shadow").lower()
    policy = load_control_policy()
    if mode not in {"shadow", "assisted"}:
        raise ValueError("IMMUNE_CONTROL_MODE must be shadow or assisted")
    if mode == "assisted" and os.getenv("IMMUNE_ENV", "dev") == "pilot":
        raise ValueError(
            "real-WMS assisted writes are NO-GO until a real-site shadow period and a "
            "superseding ADR (ADR-0022/ADR-0037)"
        )
    policy = dataclass_replace(policy, mode=ExecutionMode(mode))
    engine = create_database_engine(os.environ["IMMUNE_DATABASE_URL"])
    try:
        service = ControlWriterService(
            triage_repository=PostgresTriageRepository(engine),
            case_repository=PostgresCaseRepository(engine),
            wms_writer=_wms_writer(),
            event_sink=PostgresControlEventSink(engine),
            audit_repository=PostgresAuditRepository(engine),
            clock=SystemClock(),
            control_policy=policy,
        )
        while not stop_event.is_set():
            try:
                processed = service.process_pending(run_id)
            except Exception:
                logger.exception(  # type: ignore[attr-defined]
                    "control_writer_poll_failed",
                    extra={"run_id": run_id, "mode": mode},
                )
                processed = 0
            finally:
                write_heartbeat("control-writer")
            logger.info(  # type: ignore[attr-defined]
                "control_writer_poll",
                extra={"run_id": run_id, "processed": processed, "mode": mode},
            )
            stop_event.wait(5)
    finally:
        engine.dispose()


def _wms_writer() -> Any:
    """Return the stub by default; the HTTP adapter requires an explicit configuration."""
    from immune.adapters.wms.stub import StubWmsWriter

    base_url = os.getenv("IMMUNE_WMS_BASE_URL")
    if not base_url:
        return StubWmsWriter()
    if os.getenv("IMMUNE_ENV", "dev") != "pilot":
        # Real-WMS writes remain disabled outside an explicit pilot profile.
        return StubWmsWriter()
    from immune.adapters.secrets import provider_from_env
    from immune.adapters.wms.http_writer import HttpWmsWriter

    return HttpWmsWriter(
        base_url=base_url,
        token_provider=provider_from_env(),
        token_name=os.getenv("IMMUNE_WMS_TOKEN_NAME", "wms_token"),
    )


if __name__ == "__main__":
    raise SystemExit(main())

"""Process stubs for the Compose skeleton.

None of these processes processes events in Phase 0: the worker idles, the control writer
runs in shadow mode and records nothing, and the simulator emits nothing. They exist so
the process boundary, logging and health checks are real.
"""

from __future__ import annotations

import argparse
import os
import signal
import threading
import time
from pathlib import Path

from immune.adapters.simulator.stub import SimulatorStub
from immune.observability.logging import bind_context, configure_logging, get_logger

HEARTBEAT_DIR = Path(os.getenv("IMMUNE_HEARTBEAT_DIR", "/tmp/immune"))
ROLES = ("worker", "control-writer", "simulator")


def _heartbeat_path(role: str) -> Path:
    return HEARTBEAT_DIR / f"{role}.heartbeat"


def write_heartbeat(role: str) -> None:
    HEARTBEAT_DIR.mkdir(parents=True, exist_ok=True)
    _heartbeat_path(role).write_text(str(time.time()), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="IMMUNE process worker")
    parser.add_argument("--role", choices=ROLES, required=True)
    args = parser.parse_args(argv)
    configure_logging(os.getenv("IMMUNE_LOG_LEVEL", "INFO"))
    logger = get_logger(f"immune.worker.{args.role}")
    run_id = os.getenv("IMMUNE_RUN_ID")
    bind_context(run_id=run_id)
    stop = False
    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: object) -> None:
        nonlocal stop
        logger.info("worker_signal", extra={"signal": signum})
        stop = True
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    logger.info("worker_started", extra={"role": args.role, "mode": "idle"})
    if args.role == "control-writer":
        mode = os.getenv("IMMUNE_CONTROL_MODE", "shadow").lower()
        logger.info("control_writer_mode", extra={"mode": mode, "wms_credentials": False})
        if run_id and os.getenv("IMMUNE_DATABASE_URL"):
            _run_control_writer(run_id, logger, stop_event)
    if args.role == "simulator":
        logger.info("simulator_status", extra=dict(SimulatorStub().status()))
    if (
        args.role == "worker"
        and run_id
        and os.getenv("IMMUNE_DATABASE_URL")
        and os.getenv("IMMUNE_LEARNING_MODE", "frozen").lower() == "learning"
    ):
        _run_learning_worker(run_id, logger, stop_event)
    while not stop:
        write_heartbeat(args.role)
        time.sleep(5)
    logger.info("worker_stopped", extra={"role": args.role})
    return 0


def _run_learning_worker(run_id: str, logger: object, stop_event: threading.Event) -> None:
    """Run day-boundary learning checkpoints in the existing worker process.

    The worker reads the persisted global watermark; a checkpoint is considered only when the
    watermark is past the boundary plus allowed lateness. Failures are logged and retried
    idempotently on the next poll.
    """
    from datetime import datetime

    from immune.adapters.clock.system import SystemClock
    from immune.adapters.db.detection import PostgresDetectionAlarmRepository
    from immune.adapters.db.engine import create_database_engine
    from immune.adapters.db.learning import PostgresLearningRepository
    from immune.adapters.db.repositories import PostgresCaseRepository
    from immune.adapters.db.triage import PostgresAuditRepository, PostgresTriageRepository
    from immune.adapters.db.twin import PostgresTwinRuntimeRepository
    from immune.application.detection import ArtifactRegistry
    from immune.application.learning import LearningService
    from immune.application.learning_config import load_learning_policy_with_mode
    from immune.application.triage_config import (
        load_cost_policy,
        load_triage_policy,
        load_valuation_policy,
    )
    from immune.domain.learning import LearningMode

    engine = create_database_engine(os.environ["IMMUNE_DATABASE_URL"])
    clock = SystemClock()
    try:
        service = LearningService(
            repository=PostgresLearningRepository(engine),
            case_repository=PostgresCaseRepository(engine),
            triage_repository=PostgresTriageRepository(engine),
            audit_repository=PostgresAuditRepository(engine),
            artifact_registry=ArtifactRegistry(PostgresDetectionAlarmRepository(engine)),
            clock=clock,
            policy=load_learning_policy_with_mode(LearningMode.LEARNING),
            triage_policy=load_triage_policy(),
            cost_policy=load_cost_policy(),
            valuation_policy=load_valuation_policy(),
            mode=LearningMode.LEARNING,
        )
        runtime = PostgresTwinRuntimeRepository(engine)
        while not stop_event.is_set():
            try:
                state = runtime.load_run(run_id) or {}
                raw = state.get("global_watermark")
                watermark = datetime.fromisoformat(str(raw).replace("Z", "+00:00")) if raw else None
                if watermark is not None:
                    # Event time, not wall clock: the checkpoint boundary is simulated.
                    service.plan_checkpoint(run_id, at=watermark, watermark=watermark)
            except Exception:
                logger.exception(  # type: ignore[attr-defined]
                    "learning_checkpoint_poll_failed", extra={"run_id": run_id}
                )
            finally:
                write_heartbeat("worker")
            stop_event.wait(60)
    finally:
        engine.dispose()


def _run_control_writer(run_id: str, logger: object, stop_event: threading.Event) -> None:
    """Reconcile pending/unknown commands, then poll the durable queue.

    Restart reconciliation uses the same path: every ``pending`` or ``unknown`` command
    is validated and either applied, failed or left for a human reconciliation.
    """
    from dataclasses import replace as dataclass_replace

    from immune.adapters.clock.system import SystemClock
    from immune.adapters.db.engine import create_database_engine
    from immune.adapters.db.repositories import PostgresCaseRepository
    from immune.adapters.db.triage import (
        PostgresAuditRepository,
        PostgresControlEventSink,
        PostgresTriageRepository,
    )
    from immune.adapters.wms.stub import StubWmsWriter
    from immune.application.control import ControlWriterService
    from immune.application.triage_config import load_control_policy
    from immune.domain.triage import ExecutionMode

    mode = os.getenv("IMMUNE_CONTROL_MODE", "shadow").lower()
    policy = load_control_policy()
    if mode not in {"shadow", "assisted"}:
        raise ValueError("IMMUNE_CONTROL_MODE must be shadow or assisted")
    policy = dataclass_replace(policy, mode=ExecutionMode(mode))
    engine = create_database_engine(os.environ["IMMUNE_DATABASE_URL"])
    try:
        service = ControlWriterService(
            triage_repository=PostgresTriageRepository(engine),
            case_repository=PostgresCaseRepository(engine),
            wms_writer=StubWmsWriter(),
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


if __name__ == "__main__":
    raise SystemExit(main())

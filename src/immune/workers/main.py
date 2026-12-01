"""Process stubs for the Compose skeleton.

None of these processes processes events in Phase 0: the worker idles, the control writer
runs in shadow mode and records nothing, and the simulator emits nothing. They exist so
the process boundary, logging and health checks are real.
"""

from __future__ import annotations

import argparse
import os
import signal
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
    parser = argparse.ArgumentParser(description="IMMUNE Phase 0 process stub")
    parser.add_argument("--role", choices=ROLES, required=True)
    args = parser.parse_args(argv)
    configure_logging(os.getenv("IMMUNE_LOG_LEVEL", "INFO"))
    logger = get_logger(f"immune.worker.{args.role}")
    bind_context(run_id=os.getenv("IMMUNE_RUN_ID"))
    stop = False

    def handle_signal(signum: int, _frame: object) -> None:
        nonlocal stop
        logger.info("worker_signal", extra={"signal": signum})
        stop = True

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    logger.info("worker_started", extra={"role": args.role, "mode": "idle"})
    if args.role == "control-writer":
        logger.info("control_writer_mode", extra={"mode": "shadow", "wms_credentials": False})
    if args.role == "simulator":
        logger.info("simulator_status", extra=dict(SimulatorStub().status()))
    while not stop:
        write_heartbeat(args.role)
        time.sleep(5)
    logger.info("worker_stopped", extra={"role": args.role})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

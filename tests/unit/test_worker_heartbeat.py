from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

import immune.workers.main as worker_main


def test_heartbeat_loop_keeps_the_health_file_fresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker_main, "HEARTBEAT_DIR", tmp_path)
    stop = threading.Event()
    thread = threading.Thread(
        target=worker_main._heartbeat_loop,
        args=("worker", stop, 0.01),
        daemon=True,
    )
    thread.start()
    path = tmp_path / "worker.heartbeat"
    try:
        deadline = time.monotonic() + 2
        while not path.is_file() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert path.is_file()
    finally:
        stop.set()
        thread.join(timeout=2)

"""Phase 0 simulator stub.

The simulator will own physical truth and emit observed events through the normal gateway.
In Phase 0 it starts, logs that it emits nothing and writes a heartbeat. It has no engine
schema grants and no ability to write stock.
"""

from __future__ import annotations


class SimulatorStub:
    def __init__(self, run_id: str | None = None) -> None:
        self.run_id = run_id

    def emit(self) -> list[object]:
        return []

    def status(self) -> dict[str, object]:
        return {"mode": "stub", "run_id": self.run_id, "emits": 0}

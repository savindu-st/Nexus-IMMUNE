"""Phase 0 control-writer stub.

It records commands, honours the idempotency key and never changes stock. Shadow mode
records ``SHADOWED`` and does not reserve or consume an approval; assisted mode is Phase 5.
"""

from __future__ import annotations

from threading import RLock
from uuid import UUID

from immune.application.ports import CommandState, WmsCommand, WmsResult


class StubWmsWriter:
    def __init__(self, default_state: CommandState = CommandState.APPLIED) -> None:
        if default_state not in {CommandState.APPLIED, CommandState.SHADOWED}:
            raise ValueError("Phase 0 stub supports only applied or shadowed results")
        self._default_state = default_state
        self._by_command: dict[UUID, WmsResult] = {}
        self._by_key: dict[str, WmsResult] = {}
        self._lock = RLock()
        self.calls = 0

    def write(self, command: WmsCommand) -> WmsResult:
        with self._lock:
            existing = self._by_key.get(command.idempotency_key)
            if existing is not None:
                return existing
            self.calls += 1
            result = WmsResult(
                command_id=command.command_id,
                state=self._default_state,
                external_ref=f"stub:{command.idempotency_key}",
            )
            self._by_key[command.idempotency_key] = result
            self._by_command[command.command_id] = result
            return result

    def get(self, command_id: UUID) -> WmsResult | None:
        with self._lock:
            return self._by_command.get(command_id)

"""LISTEN/NOTIFY bridge for the Phase 2 worker (PostgreSQL only).

The writer emits ``immune_phase2_events`` inside the same transaction as the state/cursor
commit, so a notification is delivered only after commit. Notification delivery is not
guaranteed; the worker keeps a safety poll and increments its fallback counter when the poll
finds records the listener missed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import psycopg
from sqlalchemy import Engine

CHANNEL = "immune_phase2_events"


@dataclass(frozen=True, slots=True)
class Phase2Notification:
    run_id: str
    offset: int


class PostgresPhase2Listener:
    def __init__(self, engine: Engine) -> None:
        self._dsn = engine.url.render_as_string(hide_password=False)

    def wait(self, *, timeout_seconds: float = 5.0) -> Phase2Notification | None:
        with psycopg.connect(self._dsn, autocommit=True) as connection:
            connection.execute(f"LISTEN {CHANNEL}")
            for notification in connection.notifies(timeout=timeout_seconds, stop_after=1):
                payload: dict[str, Any] = json.loads(notification.payload)
                return Phase2Notification(
                    run_id=str(payload["run_id"]), offset=int(payload["offset"])
                )
        return None

    @staticmethod
    def safety_poll(*, source_head: int, committed_cursor: int) -> tuple[bool, bool]:
        """Return ``(has_work, used_fallback)`` for a poll after a missed notification."""
        return (source_head > committed_cursor, True)


__all__ = ["CHANNEL", "Phase2Notification", "PostgresPhase2Listener"]

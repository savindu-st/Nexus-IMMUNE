"""Clock adapters.

* ``SystemClock`` reads wall time; only infrastructure and ``ingested_at`` may use it.
* ``FixedClock`` is deterministic and monotonic for tests and golden runs.
* ``ReplayClock`` advances only when a recorded event time is supplied. It is a Phase 2
  stub here so the port is exercised by all three profiles.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from immune.domain.time import ensure_utc


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(tz=UTC)


class FixedClock:
    """A clock that only moves when explicitly advanced."""

    def __init__(self, instant: datetime = datetime(2026, 1, 5, 8, 0, 0, tzinfo=UTC)) -> None:
        self._instant = ensure_utc(instant)

    def now(self) -> datetime:
        return self._instant

    def advance(self, delta: timedelta) -> datetime:
        if delta < timedelta(0):
            raise ValueError("a deterministic clock cannot move backwards")
        self._instant = self._instant + delta
        return self._instant

    def set(self, instant: datetime) -> None:
        normalized = ensure_utc(instant)
        if normalized < self._instant:
            raise ValueError("a deterministic clock cannot move backwards")
        self._instant = normalized


class ReplayClock:
    """A log-backed clock: time advances to the greatest recorded event time seen."""

    def __init__(self, start: datetime = datetime(2026, 1, 1, tzinfo=UTC)) -> None:
        self._instant = ensure_utc(start)

    def now(self) -> datetime:
        return self._instant

    def observe(self, occurred_at: datetime) -> datetime:
        normalized = ensure_utc(occurred_at)
        if normalized > self._instant:
            self._instant = normalized
        return self._instant

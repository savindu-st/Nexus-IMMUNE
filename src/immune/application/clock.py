"""Deterministic tick planning and clock-owned tick emission (Phase 2 §5.2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import floor

from immune.application.ports import AppendResult, EventSink
from immune.domain.events import TickEvent, parse_event
from immune.domain.ids import simulated_event_id
from immune.domain.time import ensure_utc, format_utc

CLOCK_SOURCE_ID = "clock"


@dataclass(frozen=True, slots=True)
class TickPoint:
    index: int
    occurred_at: datetime


def plan_ticks(
    last_index: int,
    now: datetime,
    start: datetime,
    interval: timedelta,
) -> tuple[TickPoint, ...]:
    """Return every tick index strictly after ``last_index`` and at or before ``now``.

    Tick 0 is aligned to ``start``. The function never skips or duplicates an index, even
    across a day boundary or when the caller asks for a time before the previous tick.
    """
    if interval <= timedelta(0):
        raise ValueError("tick interval must be positive")
    if last_index < -1:
        raise ValueError("last_index must be -1 or greater")
    start = ensure_utc(start)
    now = ensure_utc(now)
    if now < start:
        return ()
    last_possible = floor((now - start) / interval)
    if last_possible <= last_index:
        return ()
    return tuple(
        TickPoint(index=index, occurred_at=start + interval * index)
        for index in range(last_index + 1, last_possible + 1)
    )


@dataclass
class ClockService:
    """Owns tick emission; the simulator only advances simulated time."""

    run_id: str
    sink: EventSink
    start: datetime
    interval: timedelta = timedelta(minutes=1)
    last_index: int = -1

    def __post_init__(self) -> None:
        self.start = ensure_utc(self.start)
        if self.interval <= timedelta(0):
            raise ValueError("tick interval must be positive")

    @property
    def last_tick_at(self) -> datetime | None:
        if self.last_index < 0:
            return None
        return self.start + self.interval * self.last_index

    def emit_until(self, now: datetime) -> tuple[AppendResult, ...]:
        points = plan_ticks(
            last_index=self.last_index,
            now=now,
            start=self.start,
            interval=self.interval,
        )
        results: list[AppendResult] = []
        for point in points:
            event = parse_event(
                {
                    "event_id": str(simulated_event_id(self.run_id, CLOCK_SOURCE_ID, point.index)),
                    "run_id": self.run_id,
                    "type": "tick",
                    "event_class": "clock",
                    "occurred_at": format_utc(point.occurred_at),
                    "source_id": CLOCK_SOURCE_ID,
                    "source_seq": point.index,
                    "schema_version": 1,
                    "supersedes_event_id": None,
                }
            )
            assert isinstance(event, TickEvent)
            results.append(self.sink.append(event))
            self.last_index = point.index
        return tuple(results)

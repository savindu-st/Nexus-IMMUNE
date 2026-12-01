"""Event processing for the Phase 1 vertical slice.

The processor is the only writer of the twin projection. It applies events in append order,
runs the innate rule on ticks and hands alarms to the case service. It reads no wall clock
for decisions: ``Clock`` is used only to measure processing latency and stamp records.
"""

from __future__ import annotations

from dataclasses import dataclass

from immune.application.cases import CaseOutcome, CaseService
from immune.application.ports import Clock, EventRecord
from immune.domain.events import TickEvent
from immune.domain.innate import Alarm, overdue_putaway_alarms
from immune.domain.twin import TwinProjection


@dataclass(frozen=True, slots=True)
class ProcessOutcome:
    event_offset: int
    applied: bool
    alarms: tuple[Alarm, ...]
    cases: tuple[CaseOutcome, ...]
    latency_ms: float

    @property
    def cases_created(self) -> int:
        return sum(1 for outcome in self.cases if outcome.created)


class TwinProcessor:
    def __init__(
        self,
        projection: TwinProjection,
        case_service: CaseService,
        clock: Clock,
    ) -> None:
        self._projection = projection
        self._case_service = case_service
        self._clock = clock

    @property
    def projection(self) -> TwinProjection:
        return self._projection

    def process(self, record: EventRecord) -> ProcessOutcome:
        before = self._projection.state.last_event_offset
        if record.offset <= before:
            return ProcessOutcome(
                event_offset=record.offset,
                applied=False,
                alarms=(),
                cases=(),
                latency_ms=0.0,
            )
        self._projection.apply(record.event, offset=record.offset)
        state = self._projection.state
        alarms: tuple[Alarm, ...] = ()
        if isinstance(record.event, TickEvent):
            alarms = overdue_putaway_alarms(
                state,
                at=record.event.occurred_at,
                fired_by_event_id=record.event.event_id,
            )
            if alarms:
                self._projection.mark_alarms_raised(tuple(alarm.alarm_id for alarm in alarms))
                state = self._projection.state
        cases = tuple(self._case_service.handle(alarm, state) for alarm in alarms)
        latency = max(0.0, (self._clock.now() - record.ingested_at).total_seconds() * 1000.0)
        return ProcessOutcome(
            event_offset=record.offset,
            applied=True,
            alarms=alarms,
            cases=cases,
            latency_ms=latency,
        )

    def process_batch(self, records: tuple[EventRecord, ...]) -> tuple[ProcessOutcome, ...]:
        return tuple(self.process(record) for record in records)

"""Event ingestion use case: idempotency and correction rules.

The gateway validates syntax; this service applies the semantic contract:

* identical canonical bytes are an idempotent duplicate;
* changed bytes with the same ``(run_id, source_id, source_seq)`` are a 422 conflict;
* ``supersedes_event_id`` must resolve inside the run;
* human decision events are ordinary append-only events and never mutate prior records.
"""

from __future__ import annotations

from collections.abc import Sequence

from immune.application.ports import AppendResult, EventSink, EventSource
from immune.domain.errors import ControlCorrectionRejected, CorrectionTargetNotFound
from immune.domain.events import EventClass, EventPayload


class EventIngestionService:
    def __init__(self, source: EventSource, sink: EventSink) -> None:
        self._source = source
        self._sink = sink

    def check_correction_target(self, event: EventPayload) -> None:
        target_id = event.supersedes_event_id
        if target_id is None:
            return
        target = self._source.get_event(event.run_id, target_id)
        if target is None:
            raise CorrectionTargetNotFound(
                "supersedes_event_id does not resolve in this run",
                run_id=event.run_id,
                supersedes_event_id=str(target_id),
            )
        if target.event.event_class == EventClass.CONTROL:
            raise ControlCorrectionRejected(
                "a correction cannot reverse a control event; reconciliation is required",
                run_id=event.run_id,
                supersedes_event_id=str(target_id),
            )

    def ingest(self, event: EventPayload) -> AppendResult:
        self.check_correction_target(event)
        return self._sink.append(event)

    def ingest_batch(self, events: Sequence[EventPayload]) -> Sequence[AppendResult]:
        # Corrections are checked before any append so a bad reference is rejected without
        # creating a partial batch. The sink itself is idempotent per event.
        for event in events:
            self.check_correction_target(event)
        return self._sink.append_batch(events)

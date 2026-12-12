"""Deterministic in-memory event log used by tests, golden fixtures and the dev profile."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from threading import RLock
from uuid import UUID

from immune.application.canonical import event_hash
from immune.application.ports import AppendResult, Clock, EventRecord
from immune.domain.errors import IdempotencyConflict
from immune.domain.events import EventPayload


class InMemoryEventLog:
    """Implements both ``EventSource`` and ``EventSink``.

    Ordering is append order. Idempotency compares the canonical hash, exactly as the
    PostgreSQL adapter does. The lock makes the dev API usable from a thread pool.
    """

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._lock = RLock()
        self._records: dict[str, list[EventRecord]] = {}
        self._by_sequence: dict[tuple[str, str, int], EventRecord] = {}
        self._by_id: dict[tuple[str, UUID], EventRecord] = {}
        self.rejections: list[dict[str, object]] = []

    def append(self, event: EventPayload) -> AppendResult:
        with self._lock:
            digest = event_hash(event)
            sequence_key = (event.run_id, event.source_id, event.source_seq)
            existing = self._by_sequence.get(sequence_key)
            if existing is not None:
                if existing.canonical_hash == digest:
                    return AppendResult(
                        event_id=event.event_id, offset=existing.offset, duplicate=True
                    )
                raise IdempotencyConflict(
                    "changed event reused an existing source sequence",
                    run_id=event.run_id,
                    source_id=event.source_id,
                    source_seq=event.source_seq,
                )
            by_id = self._by_id.get((event.run_id, event.event_id))
            if by_id is not None:
                if by_id.canonical_hash == digest:
                    return AppendResult(
                        event_id=event.event_id, offset=by_id.offset, duplicate=True
                    )
                raise IdempotencyConflict(
                    "event_id was reused with different canonical bytes",
                    run_id=event.run_id,
                    event_id=str(event.event_id),
                )
            run_records = self._records.setdefault(event.run_id, [])
            offset = len(run_records) + 1
            record = EventRecord(
                event=event,
                offset=offset,
                ingested_at=self._clock.now(),
                canonical_hash=digest,
            )
            run_records.append(record)
            self._by_sequence[sequence_key] = record
            self._by_id[(event.run_id, event.event_id)] = record
            return AppendResult(event_id=event.event_id, offset=offset, duplicate=False)

    def append_batch(self, events: Sequence[EventPayload]) -> Sequence[AppendResult]:
        return [self.append(event) for event in events]

    def read_events(
        self, run_id: str, *, after_offset: int = 0, limit: int = 500
    ) -> Sequence[EventRecord]:
        """Read events after ``after_offset`` in append order.

        Offsets are dense (``offset == index + 1``) for a normal log, so the common path
        slices directly instead of scanning from the beginning. A log mutated out of
        order (for example a restored fixture with gaps) falls back to the filtering
        contract rather than returning a wrong slice.
        """
        if limit <= 0:
            return ()
        with self._lock:
            records = self._records.get(run_id, [])
            if not records:
                return ()
            start = max(0, after_offset)
            if start < len(records) and records[start].offset == after_offset + 1:
                return tuple(records[start : start + limit])
            return tuple(record for record in records if record.offset > after_offset)[:limit]

    def head(self, run_id: str) -> int:
        with self._lock:
            return len(self._records.get(run_id, []))

    def count_events(self, run_id: str) -> int:
        return self.head(run_id)

    def get_event(self, run_id: str, event_id: UUID) -> EventRecord | None:
        with self._lock:
            return self._by_id.get((run_id, event_id))

    def ingested_at(self, run_id: str, event_id: UUID) -> datetime | None:
        record = self.get_event(run_id, event_id)
        return record.ingested_at if record else None

    def record_rejection(
        self,
        *,
        run_id: str,
        source_id: str | None,
        source_seq: int | None,
        reason_code: str,
        http_status: int,
        detail_code: str,
        raw_sha256: bytes,
    ) -> None:
        """Record a rejected submission without storing its payload (privacy rule)."""
        if len(raw_sha256) != 32:
            raise ValueError("raw_sha256 must be 32 bytes")
        with self._lock:
            self.rejections.append(
                {
                    "run_id": run_id,
                    "source_id": source_id,
                    "source_seq": source_seq,
                    "reason_code": reason_code,
                    "http_status": http_status,
                    "detail_code": detail_code,
                    "raw_sha256": raw_sha256.hex(),
                }
            )

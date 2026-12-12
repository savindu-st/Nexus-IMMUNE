from __future__ import annotations

from datetime import UTC, datetime

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.application.ports import EventRecord
from immune.domain.events import parse_event

pytestmark = pytest.mark.unit

START = datetime(2026, 4, 1, 8, 0, tzinfo=UTC)


def _tick(seq: int):
    return parse_event(
        {
            "event_id": f"00000000-0000-4000-8000-{seq:012d}",
            "run_id": "run-event-log",
            "type": "tick",
            "event_class": "clock",
            "occurred_at": START.isoformat().replace("+00:00", "Z"),
            "source_id": "clock",
            "source_seq": seq,
            "schema_version": 1,
            "supersedes_event_id": None,
        }
    )


def test_read_events_slices_after_offset_and_limit() -> None:
    log = InMemoryEventLog(FixedClock(START))
    for seq in range(3):
        log.append(_tick(seq))

    assert [record.offset for record in log.read_events("run-event-log")] == [1, 2, 3]
    assert [record.offset for record in log.read_events("run-event-log", after_offset=1)] == [
        2,
        3,
    ]
    assert [record.offset for record in log.read_events("run-event-log", after_offset=2)] == [3]
    assert log.read_events("run-event-log", after_offset=3) == ()
    assert log.read_events("run-event-log", after_offset=9) == ()
    assert log.read_events("run-event-log", limit=0) == ()
    assert [
        record.offset for record in log.read_events("run-event-log", after_offset=0, limit=2)
    ] == [1, 2]


def test_duplicate_append_does_not_extend_the_log() -> None:
    log = InMemoryEventLog(FixedClock(START))
    event = _tick(0)
    first = log.append(event)
    second = log.append(event)
    assert first.offset == second.offset == 1
    assert second.duplicate is True
    assert len(log.read_events("run-event-log")) == 1


def test_non_contiguous_offsets_fall_back_to_the_filter_contract() -> None:
    log = InMemoryEventLog(FixedClock(START))
    for seq in range(3):
        log.append(_tick(seq))
    records = log._records["run-event-log"]
    # Simulate a restored or externally compacted log with a hole at offset 2.
    log._records["run-event-log"] = [
        records[0],
        EventRecord(
            event=records[2].event,
            offset=4,
            ingested_at=records[2].ingested_at,
            canonical_hash=records[2].canonical_hash,
        ),
    ]
    assert [record.offset for record in log.read_events("run-event-log")] == [1, 4]
    assert [record.offset for record in log.read_events("run-event-log", after_offset=1)] == [4]
    assert [record.offset for record in log.read_events("run-event-log", after_offset=2)] == [4]

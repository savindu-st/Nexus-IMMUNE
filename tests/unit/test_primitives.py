from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from immune.domain.ids import (
    EventId,
    simulated_event_id,
    uuid7,
    uuid7_timestamp,
    validate_run_id,
    validate_source_id,
)
from immune.domain.time import ensure_utc, format_utc, parse_utc

pytestmark = pytest.mark.unit


def test_uuid7_shape_timestamp_and_uniqueness() -> None:
    millis = 1_767_600_000_000
    first = uuid7(millis)
    second = uuid7(millis)
    assert first.version == 7
    assert second.version == 7
    assert first != second
    assert uuid7_timestamp(first) == millis


def test_simulated_event_id_is_deterministic() -> None:
    first = simulated_event_id("run-1", "wms.receiving", 42)
    second = simulated_event_id("run-1", "wms.receiving", 42)
    third = simulated_event_id("run-1", "wms.receiving", 43)
    assert first == second
    assert first != third
    assert first.version == 5


def test_identifier_validation() -> None:
    assert validate_run_id("run-2026-01-05-a") == "run-2026-01-05-a"
    assert validate_source_id("wms.receiving") == "wms.receiving"
    with pytest.raises(ValueError):
        validate_run_id("")
    with pytest.raises(ValueError):
        validate_source_id("WMS Receiving")
    with pytest.raises(ValueError):
        EventId.parse("not-a-uuid")


def test_event_id_parsing() -> None:
    value = uuid4()
    assert EventId.parse(value).value == value
    assert str(EventId.parse(str(value))) == str(value)


def test_time_helpers_reject_naive_and_non_utc() -> None:
    with pytest.raises(ValueError):
        ensure_utc(datetime(2026, 1, 5, 8, 0, 0))
    with pytest.raises(ValueError):
        ensure_utc(datetime(2026, 1, 5, 8, 0, 0, tzinfo=timezone(timedelta(hours=2))))
    assert parse_utc("2026-01-05T08:15:00Z") == datetime(2026, 1, 5, 8, 15, tzinfo=UTC)


def test_canonical_timestamp_format() -> None:
    assert format_utc(datetime(2026, 1, 5, 8, 15, tzinfo=UTC)) == "2026-01-05T08:15:00Z"
    micro = datetime(2026, 1, 5, 8, 15, 0, 123400, tzinfo=UTC)
    assert format_utc(micro) == "2026-01-05T08:15:00.1234Z"

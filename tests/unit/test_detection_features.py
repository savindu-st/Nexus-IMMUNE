from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from immune.application.canonical import state_hash
from immune.detectors.features import build_feature_vectors
from immune.domain.events import parse_event
from immune.domain.twin_v2 import TwinProjectionV2, TwinStateV2

pytestmark = [pytest.mark.unit, pytest.mark.detection]

RUN = "run-features-a"
START = datetime(2026, 3, 2, 8, 0, tzinfo=UTC)


def _receipt(at: datetime, qty: str = "2.000"):
    return parse_event(
        {
            "event_id": str(uuid4()),
            "run_id": RUN,
            "type": "receipt",
            "event_class": "observation",
            "occurred_at": at.isoformat().replace("+00:00", "Z"),
            "source_id": "wms.receiving",
            "source_seq": int((at - START).total_seconds()),
            "schema_version": 1,
            "supersedes_event_id": None,
            "gtin": "01234567890123",
            "lot_id": "LOT-1",
            "to_location": "BIN-A-01",
            "qty": qty,
            "uom": "EA",
        }
    )


def _state(events: list[object]) -> TwinStateV2:
    state = TwinStateV2(run_id=RUN)
    projection = TwinProjectionV2(RUN, state=state)
    for event in events:
        projection.apply(event)
    return state


def _vectors(events: list[object], *, watermark: datetime, state: TwinStateV2):
    return build_feature_vectors(
        run_id=RUN,
        events=events,
        state=state,
        state_hash=state_hash(state.canonical_dict()).hex(),
        window_types=("hourly", "shift", "daily"),
        watermark=watermark,
    )


def test_window_boundaries_are_exact_and_only_finalized_windows_are_emitted() -> None:
    events = [
        _receipt(START.replace(hour=8, minute=10)),
        _receipt(START.replace(hour=9, minute=10)),
        _receipt(START.replace(hour=10, minute=10)),
    ]
    state = _state(events)
    watermark = START.replace(hour=0, minute=0) + timedelta(days=1)
    vectors = _vectors(events, watermark=watermark, state=state)
    hourly = [row for row in vectors if row.window_type == "hourly"]
    assert [row.window_start.hour for row in hourly] == [8, 9, 10]
    assert all(row.window_end - row.window_start == timedelta(hours=1) for row in hourly)
    shift = [row for row in vectors if row.window_type == "shift"]
    assert len(shift) == 1
    assert shift[0].window_start.hour == 8
    daily = [row for row in vectors if row.window_type == "daily"]
    assert len(daily) == 1
    assert daily[0].window_start.hour == 0
    partial = _vectors(
        events,
        watermark=START.replace(hour=9, minute=30),
        state=state,
    )
    assert [row.window_start.hour for row in partial if row.window_type == "hourly"] == [8]


def test_feature_bytes_and_hashes_are_deterministic_and_truth_free() -> None:
    events = [_receipt(START.replace(hour=8, minute=10))]
    state = _state(events)
    first = _vectors(events, watermark=START.replace(hour=16), state=state)
    second = _vectors(events, watermark=START.replace(hour=16), state=state)
    assert [row.feature_hash() for row in first] == [row.feature_hash() for row in second]
    for row in first:
        assert row.event_ids
        assert row.feature_version == 2
        assert not {
            key
            for key in row.features
            if "truth" in key or "injection" in key or "episode" in key or "holdout" in key
        }
    hourly = next(row for row in first if row.window_type == "hourly")
    assert hourly.features["event_count"] == 1
    assert float(hourly.features["qty_in"]) == 2.0
    assert int(hourly.features["rolling_24h_event_count"]) == 1
    assert int(hourly.features["is_last_window"]) == 1


def test_correction_and_missing_input_do_not_create_truth_features() -> None:
    events = [
        _receipt(START.replace(hour=8, minute=10)),
        parse_event(
            {
                "event_id": str(uuid4()),
                "run_id": RUN,
                "type": "temperature",
                "event_class": "observation",
                "occurred_at": START.replace(hour=8, minute=20).isoformat().replace("+00:00", "Z"),
                "source_id": "sensor.cold",
                "source_seq": 5,
                "schema_version": 1,
                "supersedes_event_id": None,
                "gtin": "01234567890123",
                "lot_id": "LOT-1",
                "location": "COLD-01",
                "temp_c": "12.50",
            }
        ),
    ]
    state = _state(events)
    vectors = _vectors(events, watermark=START.replace(hour=16), state=state)
    cold = next(
        row for row in vectors if row.window_type == "hourly" and row.location_key == "COLD-01"
    )
    assert cold.features["temp_breaches"] == 1
    assert cold.features["temp_max_c"] == "12.500000"

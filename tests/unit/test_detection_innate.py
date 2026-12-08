from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.wms.task_context import JsonTaskContext
from immune.application.canonical import state_hash
from immune.application.detection import DetectionAlarmService, alarm_from_result
from immune.detectors.innate import detect_innate
from immune.domain.detection import DetectorFamily
from immune.domain.events import parse_event
from immune.domain.twin_v2 import SourceGap, TwinProjectionV2, TwinStateV2, gap_id_for

pytestmark = [pytest.mark.unit, pytest.mark.detection]

RUN = "run-detection-a"
START = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
HMAC = "hmac-sha256:" + "a" * 64


def _event(kind: str, at: datetime, *, source: str = "wms.receiving", **fields: object):
    payload: dict[str, object] = {
        "event_id": str(uuid4()),
        "run_id": RUN,
        "type": kind,
        "event_class": "clock" if kind == "tick" else "observation",
        "occurred_at": at.isoformat().replace("+00:00", "Z"),
        "source_id": source,
        "source_seq": 1,
        "schema_version": 1,
        "supersedes_event_id": None,
        **fields,
    }
    return parse_event(payload)


def _receipt(at: datetime, *, gtin: str = "01234567890123", qty: str = "5.000", **extra: object):
    return _event(
        "receipt",
        at,
        gtin=gtin,
        lot_id="LOT-1",
        to_location="DOCK-1",
        qty=qty,
        uom="EA",
        **extra,
    )


def _state(events: list[object]) -> TwinStateV2:
    state = TwinStateV2(run_id=RUN)
    projection = TwinProjectionV2(RUN, state=state)
    for event in events:
        projection.apply(event)
    return state


def _hash(state: TwinStateV2) -> str:
    return state_hash(state.canonical_dict()).hex()


def _results(state: TwinStateV2, events: list[object], **kwargs: object):
    return detect_innate(state=state, events=events, state_hash=_hash(state), **kwargs)


def test_negative_available_and_source_suppression() -> None:
    events = [
        _receipt(START),
        _event(
            "allocate",
            START + timedelta(minutes=10),
            source="wms.picking",
            gtin="01234567890123",
            lot_id="LOT-1",
            location="DOCK-1",
            order_id=HMAC,
            line_id=HMAC,
            qty="9.000",
            uom="EA",
        ),
    ]
    state = _state(events)
    assert any(balance.available < 0 for balance in state.balances.values())
    results = _results(state, events)
    negative = [row for row in results if row.archetype_family == "negative_available"]
    assert negative
    assert negative[0].feature_values["negative_available"] == 1
    gap = SourceGap(
        gap_id=gap_id_for(RUN, "wms.receiving", START),
        run_id=RUN,
        source_id="wms.receiving",
        opened_at=START,
        last_seen=START,
    )
    suppressed = _state(events)
    suppressed.gaps[gap.gap_id] = gap
    assert not [
        row for row in _results(suppressed, events) if row.archetype_family == "negative_available"
    ]


def test_duplicate_serial_flags_only_the_second_occurrence() -> None:
    events = [
        _receipt(START, serial="SER-1"),
        _receipt(START + timedelta(minutes=2), serial="SER-1"),
        _receipt(START + timedelta(minutes=4), gtin="02345678901234", serial="SER-2"),
    ]
    results = _results(_state(events), events)
    duplicate = [row for row in results if row.archetype_family == "duplicate_serial"]
    assert len(duplicate) == 1
    assert duplicate[0].context["serial"] == "SER-1"
    assert duplicate[0].event_ids == (events[1].event_id,)


def test_phantom_receipt_is_overdue_and_data_gap_is_separate() -> None:
    events = [
        _receipt(START),
        _receipt(START + timedelta(hours=2), gtin="02345678901234"),
    ]
    state = _state(events)
    results = _results(state, events)
    assert any(row.archetype_family == "phantom_receipt" for row in results)
    state.gaps[gap_id_for(RUN, "wms.receiving", START + timedelta(hours=3))] = SourceGap(
        gap_id=gap_id_for(RUN, "wms.receiving", START + timedelta(hours=3)),
        run_id=RUN,
        source_id="wms.receiving",
        opened_at=START + timedelta(hours=3),
        last_seen=START + timedelta(hours=2),
    )
    gap_results = _results(state, events)
    data_gap = [row for row in gap_results if row.archetype_family == "data_gap"]
    assert data_gap
    assert data_gap[0].reason_code.value == "data_gap"


def test_cold_chain_threshold_and_rate() -> None:
    events = [
        _event(
            "temperature",
            START,
            source="sensor.cold",
            gtin="01234567890123",
            lot_id="LOT-1",
            location="COLD-01",
            temp_c="12.50",
        ),
        _event(
            "temperature",
            START + timedelta(minutes=10),
            source="sensor.cold",
            gtin="01234567890123",
            lot_id="LOT-1",
            location="COLD-01",
            temp_c="11.00",
        ),
    ]
    results = _results(_state(events), events)
    cold = [row for row in results if row.archetype_family == "cold_chain"]
    assert cold
    assert cold[0].feature_values["temp_max_c"] == "12.500"
    assert cold[0].feature_values["temp_breaches"] == 2
    normal = [
        _event(
            "temperature",
            START,
            source="sensor.cold",
            gtin="01234567890123",
            lot_id="LOT-1",
            location="COLD-01",
            temp_c="3.00",
        )
    ]
    assert not [
        row for row in _results(_state(normal), normal) if row.archetype_family == "cold_chain"
    ]


def test_wrong_location_pick_without_allocation_and_task_substitution() -> None:
    events = [
        _receipt(START),
        _event(
            "putaway",
            START + timedelta(minutes=5),
            gtin="01234567890123",
            lot_id="LOT-1",
            from_location="DOCK-1",
            to_location="BIN-A-01",
            qty="5.000",
            uom="EA",
        ),
        _event(
            "allocate",
            START + timedelta(minutes=10),
            source="wms.picking",
            gtin="01234567890123",
            lot_id="LOT-1",
            location="BIN-A-01",
            order_id=HMAC,
            line_id=HMAC,
            qty="5.000",
            uom="EA",
        ),
        _event(
            "pick",
            START + timedelta(minutes=12),
            source="wms.picking",
            gtin="01234567890123",
            lot_id="LOT-1",
            from_location="BIN-A-01",
            qty="6.000",
            uom="EA",
            task_id=HMAC,
        ),
        _event(
            "putaway",
            START + timedelta(minutes=20),
            gtin="01234567890123",
            lot_id="LOT-1",
            from_location="BIN-A-01",
            to_location="BIN-A-02",
            qty="1.000",
            uom="EA",
        ),
    ]
    state = _state(events)
    results = _results(
        state,
        events,
        task_context=JsonTaskContext({(RUN, HMAC): "99999999999999"}),
    )
    families = {row.archetype_family for row in results}
    assert "wrong_location" in families
    assert "sku_substitution" in families
    assert any(row.context.get("task_id") == HMAC for row in results)


def test_data_gap_alarm_never_opens_a_case_and_evidence_is_complete() -> None:
    events = [_receipt(START), _receipt(START + timedelta(minutes=5), gtin="02345678901234")]
    state = _state(events)
    gap_at = START + timedelta(hours=1)
    state.gaps[gap_id_for(RUN, "wms.receiving", gap_at)] = SourceGap(
        gap_id=gap_id_for(RUN, "wms.receiving", gap_at),
        run_id=RUN,
        source_id="wms.receiving",
        opened_at=gap_at,
        last_seen=START + timedelta(minutes=5),
    )
    data_gap = next(row for row in _results(state, events) if row.archetype_family == "data_gap")
    calibrated = replace(data_gap, calibrated_probability=Decimal("0.500000"))
    alarm = alarm_from_result(run_id=RUN, result=calibrated, raised_at=gap_at)
    assert alarm.opens_case is False
    alarm_repository = InMemoryDetectionAlarmRepository()
    case_repository = InMemoryCaseRepository()
    service = DetectionAlarmService(alarm_repository, case_repository, FixedClock(gap_at))
    saved = service.record(run_id=RUN, result=calibrated, raised_at=gap_at)
    assert saved.opens_case is False
    assert case_repository.list_cases(RUN) == ()
    assert saved.evidence_json()["result"]["feature_window_ids"]


def test_count_shortfall_flags_recurring_shrink() -> None:
    events = [
        _receipt(START, qty="10.000"),
        _event(
            "count",
            START + timedelta(minutes=30),
            gtin="01234567890123",
            lot_id="LOT-1",
            location="DOCK-1",
            observed_qty="3.000",
            uom="EA",
        ),
    ]
    results = _results(_state(events), events)
    shrink = [row for row in results if row.archetype_family == "recurring_shrink"]
    assert shrink
    assert shrink[0].score == Decimal("7.000000")
    assert shrink[0].context["lot_id"] == "LOT-1"


def test_expiry_change_flags_expiry_drift() -> None:
    events = [
        _receipt(START, expiry="2026-12-01"),
        _receipt(START + timedelta(hours=2), qty="0.001", expiry="2026-03-04"),
    ]
    results = _results(_state(events), events)
    expiry = [row for row in results if row.archetype_family == "expiry_drift"]
    assert expiry
    assert expiry[0].context["observed_expiry"] == "2026-03-04"
    assert len(expiry[0].artifact_id) == 64


def test_innate_alarm_evidence_has_detector_fields() -> None:
    events = [
        _receipt(START),
        _receipt(START + timedelta(minutes=2), serial="SER-1"),
        _receipt(START + timedelta(minutes=4), gtin="02345678901234", serial="SER-1"),
    ]
    state = _state(events)
    result = next(
        row for row in _results(state, events) if row.archetype_family == "duplicate_serial"
    )
    result = replace(result, calibrated_probability=Decimal("0.700000"))
    alarm_repository = InMemoryDetectionAlarmRepository()
    case_repository = InMemoryCaseRepository()
    service = DetectionAlarmService(
        alarm_repository, case_repository, FixedClock(START + timedelta(minutes=4))
    )
    alarm = service.record(run_id=RUN, result=result, raised_at=START + timedelta(minutes=4))
    assert alarm.result.family is DetectorFamily.INNATE
    cards = case_repository.list_evidence(case_repository.list_cases(RUN)[0].case_id, limit=10)
    card = cards[0]
    assert card.detector_family == "innate"
    assert card.alarm_id == alarm.alarm_id
    assert card.calibrated_probability == Decimal("0.700000")
    assert card.feature_window_ids
    assert "detector" in card.canonical_dict_v2()


def test_retired_family_is_skipped_by_the_alarm_writer() -> None:
    events = [
        _receipt(START),
        _receipt(START + timedelta(minutes=2), serial="SER-1"),
        _receipt(START + timedelta(minutes=4), gtin="02345678901234", serial="SER-1"),
    ]
    result = next(
        row
        for row in _results(_state(events), events)
        if row.archetype_family == "duplicate_serial"
    )
    result = replace(result, calibrated_probability=Decimal("0.700000"))
    alarm_repository = InMemoryDetectionAlarmRepository()
    case_repository = InMemoryCaseRepository()
    service = DetectionAlarmService(
        alarm_repository,
        case_repository,
        FixedClock(START + timedelta(minutes=4)),
        family_state_lookup=lambda run_id, family: "retired",
    )
    saved = service.record(run_id=RUN, result=result, raised_at=START + timedelta(minutes=4))
    assert saved is None
    assert alarm_repository.list_alarms(RUN) == ()
    assert case_repository.list_cases(RUN) == ()

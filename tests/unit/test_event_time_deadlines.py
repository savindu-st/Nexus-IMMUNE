from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.application.canonical import event_hash
from immune.application.cases_v2 import Phase2CaseService
from immune.application.event_time import EventTimeEngine
from immune.application.ports import EventRecord
from immune.domain.events import parse_event
from immune.domain.ids import simulated_event_id
from immune.domain.time import format_utc
from immune.domain.twin_v2 import (
    SourceClass,
    SourcePolicy,
    TwinPolicyV2,
)

pytestmark = pytest.mark.unit

START = datetime(2026, 5, 4, 6, 0, tzinfo=UTC)


def _event(
    event_type: str,
    seq: int,
    at: datetime,
    *,
    event_class: str = "observation",
    source_id: str = "wms.receiving",
    **fields: object,
):
    return parse_event(
        {
            "event_id": str(simulated_event_id("run-deadline", source_id, seq)),
            "run_id": "run-deadline",
            "type": event_type,
            "event_class": event_class,
            "occurred_at": format_utc(at),
            "source_id": source_id,
            "source_seq": seq,
            "schema_version": 1,
            "supersedes_event_id": None,
            **fields,
        }
    )


def _record(event, offset: int, at: datetime) -> EventRecord:
    return EventRecord(
        event=event,
        offset=offset,
        ingested_at=at,
        canonical_hash=event_hash(event),
    )


class RecordingCaseService:
    def __init__(self) -> None:
        self.alarms: list[object] = []

    def handle(self, alarm: object, state: object) -> None:
        self.alarms.append(alarm)

    def list_cases(self, run_id: str) -> tuple[object, ...]:
        return ()

    def initial_evidence(self, case_id: object) -> None:
        return None


def _engine(case_service: RecordingCaseService) -> EventTimeEngine:
    return EventTimeEngine(
        "run-deadline",
        policy=TwinPolicyV2(),
        source_registry={
            "wms.receiving": SourcePolicy(
                source_id="wms.receiving",
                source_class=SourceClass.SCANNER,
                allowed_lateness=timedelta(0),
                max_idle=timedelta(days=30),
                heartbeat=timedelta(days=30),
            ),
            "clock": SourcePolicy(
                source_id="clock",
                source_class=SourceClass.CLOCK,
                allowed_lateness=timedelta(0),
                max_idle=timedelta(minutes=2),
                heartbeat=timedelta(minutes=1),
            ),
        },
        case_service=case_service,  # type: ignore[arg-type]
    )


def _receipt(seq: int, at: datetime, *, gtin: str = "01234567890123", lot: str = "LOT-1"):
    return _event(
        "receipt",
        seq,
        at,
        gtin=gtin,
        lot_id=lot,
        to_location="DOCK-1",
        qty="5.000",
        uom="EA",
    )


def _tick(seq: int, at: datetime):
    return _event("tick", seq, at, event_class="clock", source_id="clock")


def test_deadline_heap_alarms_once_when_due() -> None:
    service = RecordingCaseService()
    engine = _engine(service)
    receipt = _receipt(1, START)
    engine.process(_record(receipt, 1, START))
    engine.process(_record(_tick(30, START + timedelta(minutes=30)), 2, START))
    assert service.alarms == []
    engine.process(_record(_tick(60, START + timedelta(hours=1)), 3, START))
    assert len(service.alarms) == 1
    engine.process(_record(_tick(61, START + timedelta(minutes=61)), 4, START))
    assert len(service.alarms) == 1


def test_deadline_heap_uses_deadline_then_obligation_id_order() -> None:
    service = RecordingCaseService()
    engine = _engine(service)
    engine.process(_record(_receipt(1, START, gtin="01234567890123"), 1, START))
    engine.process(_record(_receipt(2, START, gtin="01234567890124", lot="LOT-2"), 2, START))
    engine.process(_record(_tick(60, START + timedelta(hours=1)), 3, START))
    assert len(service.alarms) == 2
    identifiers = [str(alarm.obligation_id) for alarm in service.alarms]  # type: ignore[attr-defined]
    assert identifiers == sorted(identifiers)


def test_deadline_heap_skips_an_obligation_closed_before_the_deadline() -> None:
    service = RecordingCaseService()
    engine = _engine(service)
    engine.process(_record(_receipt(1, START), 1, START))
    putaway = _event(
        "putaway",
        2,
        START + timedelta(minutes=5),
        gtin="01234567890123",
        lot_id="LOT-1",
        from_location="DOCK-1",
        to_location="BIN-A-01",
        qty="5.000",
        uom="EA",
    )
    engine.process(_record(putaway, 2, START))
    engine.process(_record(_tick(60, START + timedelta(hours=1)), 3, START))
    assert service.alarms == []


def test_deadline_entry_survives_a_source_gap_and_fires_after_recovery() -> None:
    service = RecordingCaseService()
    engine = EventTimeEngine(
        "run-deadline",
        policy=TwinPolicyV2(),
        source_registry={
            "wms.receiving": SourcePolicy(
                source_id="wms.receiving",
                source_class=SourceClass.SCANNER,
                allowed_lateness=timedelta(0),
                max_idle=timedelta(minutes=30),
                heartbeat=timedelta(minutes=10),
            ),
            "clock": SourcePolicy(
                source_id="clock",
                source_class=SourceClass.CLOCK,
                allowed_lateness=timedelta(0),
                max_idle=timedelta(minutes=2),
                heartbeat=timedelta(minutes=1),
            ),
        },
        case_service=service,  # type: ignore[arg-type]
    )
    engine.process(_record(_receipt(1, START), 1, START))
    engine.process(_record(_tick(31, START + timedelta(minutes=31)), 2, START))
    assert service.alarms == []
    engine.process(_record(_receipt(2, START + timedelta(minutes=62), lot="LOT-2"), 3, START))
    engine.process(_record(_tick(63, START + timedelta(minutes=63)), 4, START))
    assert len(service.alarms) == 1


def test_real_case_service_opens_no_case_during_a_gap_and_one_after_recovery() -> None:
    repository = InMemoryCaseRepository()
    case_service = Phase2CaseService(repository, FixedClock(START), policy=TwinPolicyV2())
    engine = EventTimeEngine(
        "run-deadline",
        policy=TwinPolicyV2(),
        source_registry={
            "wms.receiving": SourcePolicy(
                source_id="wms.receiving",
                source_class=SourceClass.SCANNER,
                allowed_lateness=timedelta(0),
                max_idle=timedelta(minutes=30),
                heartbeat=timedelta(minutes=10),
            ),
            "clock": SourcePolicy(
                source_id="clock",
                source_class=SourceClass.CLOCK,
                allowed_lateness=timedelta(0),
                max_idle=timedelta(minutes=2),
                heartbeat=timedelta(minutes=1),
            ),
        },
        case_service=case_service,
    )
    engine.process(_record(_receipt(1, START), 1, START))
    engine.process(_record(_tick(31, START + timedelta(minutes=31)), 2, START))
    assert repository.list_cases("run-deadline") == ()
    engine.process(_record(_receipt(2, START + timedelta(minutes=62), lot="LOT-2"), 3, START))
    engine.process(_record(_tick(63, START + timedelta(minutes=63)), 4, START))
    cases = repository.list_cases("run-deadline")
    assert len(cases) == 1
    assert len(repository.list_evidence(cases[0].case_id)) == 1


def test_restore_rebuilds_the_deadline_heap() -> None:
    first_service = RecordingCaseService()
    first = _engine(first_service)
    first.process(_record(_receipt(1, START), 1, START))
    first.process(_record(_tick(31, START + timedelta(minutes=31)), 2, START))
    assert first_service.alarms == []

    restored_service = RecordingCaseService()
    restored = _engine(restored_service)
    restored.restore(first.state)
    restored.process(_record(_tick(60, START + timedelta(hours=1)), 3, START))
    assert len(restored_service.alarms) == 1
    assert first_service.alarms == []

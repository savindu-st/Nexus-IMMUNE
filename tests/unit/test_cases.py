from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.application.canonical import action_log_hash
from immune.application.cases import CaseService
from immune.domain.errors import EvidenceConflict
from immune.domain.events import parse_event
from immune.domain.ids import simulated_event_id
from immune.domain.innate import overdue_putaway_alarms
from immune.domain.twin import TwinProjection

pytestmark = pytest.mark.unit

RUN = "run-case-a"
START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)


def _stamp(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


def _state_with_alarm():
    projection = TwinProjection(RUN)
    receipt = parse_event(
        {
            "event_id": str(simulated_event_id(RUN, "wms.receiving", 1)),
            "run_id": RUN,
            "type": "receipt",
            "event_class": "observation",
            "occurred_at": _stamp(START),
            "source_id": "wms.receiving",
            "source_seq": 1,
            "schema_version": 1,
            "supersedes_event_id": None,
            "gtin": "01234567890123",
            "lot_id": "LOT-8842",
            "to_location": "DOCK-1",
            "qty": "12.000",
            "uom": "EA",
        }
    )
    tick = parse_event(
        {
            "event_id": str(simulated_event_id(RUN, "clock", 61)),
            "run_id": RUN,
            "type": "tick",
            "event_class": "clock",
            "occurred_at": _stamp(START + timedelta(minutes=61)),
            "source_id": "clock",
            "source_seq": 61,
            "schema_version": 1,
            "supersedes_event_id": None,
        }
    )
    projection.apply(receipt, offset=1)
    projection.apply(tick, offset=2)
    alarms = overdue_putaway_alarms(
        projection.state,
        at=START + timedelta(minutes=61),
        fired_by_event_id=tick.event_id,
    )
    assert len(alarms) == 1
    return projection.state, alarms[0]


def test_case_service_is_idempotent_and_records_shadow_without_approval() -> None:
    state, alarm = _state_with_alarm()
    repository = InMemoryCaseRepository()
    clock = FixedClock(START + timedelta(minutes=61))
    service = CaseService(repository, clock)

    first = service.handle(alarm, state)
    second = service.handle(alarm, state)

    assert first.created is True
    assert second.created is False
    assert first.case.case_id == second.case.case_id
    assert first.case.case_key.endswith("|phantom_receipt")
    assert first.case.provisional_basis is True
    assert first.case.evidence_version == 1
    assert repository.list_evidence(first.case.case_id) == (first.evidence,)
    shadows = repository.list_shadow_actions(first.case.case_id)
    assert len(shadows) == 1
    shadow = shadows[0].canonical_dict()
    assert shadow["execution_mode"] == "shadow"
    assert shadow["approval_reserved"] is False
    assert shadow["approval_consumed"] is False
    assert shadow["wms_called"] is False
    assert first.evidence.qty == Decimal("12.000")
    assert len(first.evidence.state_hash) == 64


def test_evidence_is_immutable() -> None:
    state, alarm = _state_with_alarm()
    repository = InMemoryCaseRepository()
    service = CaseService(repository, FixedClock(START + timedelta(minutes=61)))
    outcome = service.handle(alarm, state)
    with pytest.raises(EvidenceConflict):
        repository.append_evidence(outcome.evidence)


def test_action_log_hash_excludes_wall_clock_and_covers_state() -> None:
    state, alarm = _state_with_alarm()
    repository = InMemoryCaseRepository()
    outcome = CaseService(repository, FixedClock(START + timedelta(minutes=61))).handle(
        alarm, state
    )
    records = [
        dict(outcome.case.canonical_dict()),
        outcome.evidence.canonical_dict(),
        outcome.shadow.canonical_dict(),
    ]
    baseline = action_log_hash(records)
    wall_clock_changed = [dict(record) for record in records]
    wall_clock_changed[0]["created_at"] = "2030-01-01T00:00:00Z"
    wall_clock_changed[1]["created_at"] = "2030-01-01T00:00:00Z"
    wall_clock_changed[2]["created_at"] = "2030-01-01T00:00:00Z"
    assert action_log_hash(wall_clock_changed) == baseline
    mutated = [dict(record) for record in records]
    mutated[1]["qty"] = "13.000"
    assert action_log_hash(mutated) != baseline

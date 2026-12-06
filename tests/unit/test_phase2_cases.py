from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.application.cases_v2 import Phase2CaseService
from immune.domain.cases import ArchetypeFamily, EvidenceReason
from immune.domain.ids import alarm_id_for, obligation_id_for, simulated_event_id
from immune.domain.innate import Alarm
from immune.domain.twin import StockKey
from immune.domain.twin_v2 import (
    Obligation,
    ObligationKind,
    SourceClass,
    SourceState,
    SourceStatus,
    StockBalance,
    TwinPolicyV2,
    TwinStateV2,
)

pytestmark = pytest.mark.unit
START = datetime(2026, 2, 2, 8, 0, tzinfo=UTC)


def _state() -> tuple[TwinStateV2, Obligation]:
    opening_id = simulated_event_id("run-case-p2", "wms.receiving", 1)
    obligation_id = obligation_id_for("run-case-p2", opening_id)
    obligation = Obligation(
        obligation_id=obligation_id,
        run_id="run-case-p2",
        kind=ObligationKind.PUTAWAY,
        gtin="01234567890123",
        lot_id="LOT-1",
        location_id="DOCK-1",
        qty=Decimal("5.000"),
        remaining_qty=Decimal("5.000"),
        source_id="wms.receiving",
        opened_by_event_id=opening_id,
        opened_at=START,
        deadline=START + timedelta(hours=1),
        policy_version="obligations.v1",
    )
    key = StockKey("run-case-p2", "01234567890123", "DOCK-1", "LOT-1")
    state = TwinStateV2(
        run_id="run-case-p2",
        state_revision=10,
        balances={key: StockBalance(key=key, on_hand=Decimal("5.000"))},
        obligations={obligation_id: obligation},
    )
    state.sources["wms.receiving"] = SourceState(
        source_id="wms.receiving",
        source_class=SourceClass.SCANNER,
        allowed_lateness=timedelta(minutes=15),
        max_idle=timedelta(minutes=30),
        status=SourceStatus.HEALTHY,
        last_seen=START,
    )
    return state, obligation


def _alarm(obligation: Obligation) -> Alarm:
    alarm_id = alarm_id_for(
        "run-case-p2", obligation.obligation_id, EvidenceReason.PHANTOM_RECEIPT.value
    )
    return Alarm(
        alarm_id=alarm_id,
        run_id="run-case-p2",
        gtin=obligation.gtin,
        location_key=obligation.location_id,
        archetype_family=ArchetypeFamily.PHANTOM_RECEIPT,
        reason_code=EvidenceReason.PHANTOM_RECEIPT,
        obligation_id=obligation.obligation_id,
        opened_at=obligation.opened_at,
        deadline=obligation.deadline,
        fired_at=obligation.deadline,
        fired_by_event_id=simulated_event_id("run-case-p2", "clock", 60),
        state_revision=10,
    )


def test_promotion_is_final_once_and_keeps_immutable_evidence() -> None:
    state, obligation = _state()
    repository = InMemoryCaseRepository()
    service = Phase2CaseService(repository, FixedClock(START), policy=TwinPolicyV2())
    case = service.handle(_alarm(obligation), state)
    assert case.provisional_basis is True

    promoted = service.promote(case, state, at=obligation.deadline)
    assert promoted.provisional_basis is False
    assert promoted.canonical_state_revision == 10
    assert promoted.finalized_at == obligation.deadline
    evidence = repository.list_evidence(case.case_id)
    assert evidence[0].state_basis == "provisional"
    assert evidence[-1].state_basis == "canonical"

    again = service.promote(promoted, state, at=obligation.deadline)
    assert again.version == promoted.version
    assert len(repository.list_evidence(case.case_id)) == len(evidence)


def test_supersession_keeps_case_identity_and_does_not_cooldown() -> None:
    state, obligation = _state()
    repository = InMemoryCaseRepository()
    service = Phase2CaseService(repository, FixedClock(START), policy=TwinPolicyV2())
    case = service.handle(_alarm(obligation), state)
    correction_id = UUID(int=123)
    closed = Obligation.from_canonical_dict(
        {
            **obligation.canonical_dict(),
            "status": "cancelled",
            "closed_at": "2026-02-02T09:01:00Z",
            "close_reason": "correction",
        }
    )
    state.obligations[obligation.obligation_id] = closed
    superseded = service.supersede(
        case, state, correction_id=correction_id, at=closed.closed_at or START
    )
    assert superseded.case_id == case.case_id
    assert superseded.status == "SUPERSEDED"
    assert superseded.superseded_by_correction_id == correction_id
    assert len(repository.list_cases("run-case-p2")) == 1

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from time import perf_counter
from uuid import uuid4

import pytest

from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryAuditRepository, InMemoryTriageRepository
from immune.application.ports import CaseRecord
from immune.application.triage import TriageService
from immune.application.triage_config import (
    load_control_policy,
    load_cost_policy,
    load_triage_policy,
    load_valuation_policy,
)
from immune.domain.cases import EvidenceCard, EvidenceReason
from immune.domain.ids import case_id_for, evidence_id_for

pytestmark = pytest.mark.perf

NOW = datetime(2026, 1, 5, 17, 0, tzinfo=UTC)


class FixedClock:
    def now(self) -> datetime:
        return NOW


def test_triage_plan_5000_cases_under_five_seconds() -> None:
    cases = InMemoryCaseRepository()
    for index in range(5000):
        key = f"run-perf|01234567890123|BIN-{index:05d}|phantom_receipt"
        case_id = case_id_for(key)
        stamp = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
        cases.create(
            CaseRecord(
                case_id=case_id,
                run_id="run-perf",
                case_key=key,
                status="OPEN",
                version=0,
                primary_archetype="phantom_receipt",
                created_at=stamp,
                first_seen=stamp,
                last_seen=stamp,
            )
        )
        cases.append_evidence(
            EvidenceCard(
                evidence_id=evidence_id_for(case_id, 1),
                case_id=case_id,
                run_id="run-perf",
                version=1,
                reason_code=EvidenceReason.PHANTOM_RECEIPT,
                state_revision=1,
                aggregate_version=1,
                state_hash="0" * 64,
                event_ids=(uuid4(),),
                obligation_id=uuid4(),
                gtin="01234567890123",
                location_id=f"BIN-{index:05d}",
                lot_id="LOT-1",
                qty=Decimal("1.000"),
                deadline=stamp,
                observed_at=stamp,
                provisional=False,
                policy_version="policy.triage.v1",
                created_at=stamp,
                calibrated_probability=Decimal("0.8"),
            )
        )
    triage = InMemoryTriageRepository()
    service = TriageService(
        case_repository=cases,
        triage_repository=triage,
        audit_repository=InMemoryAuditRepository(),
        event_sink=InMemoryEventLog(FixedClock()),
        clock=FixedClock(),
        triage_policy=load_triage_policy(),
        cost_policy=load_cost_policy(),
        control_policy=load_control_policy(),
        valuation_policy=load_valuation_policy(),
    )
    started = perf_counter()
    plan = service.plan_shift("run-perf", at=NOW, watermark=NOW)
    elapsed = perf_counter() - started
    assert plan is not None
    assert len(plan.items) == 5000
    assert elapsed < 5.0, f"planning 5000 cases took {elapsed:.3f}s"

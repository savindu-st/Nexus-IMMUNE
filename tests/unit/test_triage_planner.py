from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryAuditRepository, InMemoryTriageRepository
from immune.application.action_log import build_finalized_action_log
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
from immune.domain.triage import PlanDisposition, TriageAction


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def _case(
    repository: InMemoryCaseRepository,
    *,
    run_id: str = "run-2026-01-05-a",
    family: str = "cold_chain",
    location: str = "BIN-A-01",
    provisional: bool = False,
    created_at: datetime | None = None,
) -> CaseRecord:
    stamp = created_at or datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
    key = f"{run_id}|01234567890123|{location}|{family}"
    case_id = case_id_for(key)
    case = repository.create(
        CaseRecord(
            case_id=case_id,
            run_id=run_id,
            case_key=key,
            status="OPEN",
            version=0,
            primary_archetype=family,
            provisional_basis=provisional,
            created_at=stamp,
            first_seen=stamp,
            last_seen=stamp,
        )
    )
    repository.append_evidence(
        EvidenceCard(
            evidence_id=evidence_id_for(case_id, 1),
            case_id=case_id,
            run_id=run_id,
            version=1,
            reason_code=(
                EvidenceReason.COLD_CHAIN
                if family == "cold_chain"
                else EvidenceReason.NEGATIVE_AVAILABLE
                if family == "negative_available"
                else EvidenceReason.PHANTOM_RECEIPT
            ),
            state_revision=1,
            aggregate_version=1,
            state_hash="0" * 64,
            event_ids=(uuid4(),),
            obligation_id=uuid4(),
            gtin="01234567890123",
            location_id=location,
            lot_id="LOT-1",
            qty=Decimal("10.000"),
            deadline=stamp,
            observed_at=stamp,
            provisional=provisional,
            policy_version="policy.triage.v1",
            created_at=stamp,
            calibrated_probability=Decimal("0.9"),
            detector_score=Decimal("2.000000"),
        )
    )
    return case


def _service(
    cases: InMemoryCaseRepository,
    triage: InMemoryTriageRepository,
    audit: InMemoryAuditRepository,
    clock: FixedClock,
    *,
    triage_policy=None,
) -> TriageService:
    return TriageService(
        case_repository=cases,
        triage_repository=triage,
        audit_repository=audit,
        event_sink=InMemoryEventLog(clock),
        clock=clock,
        triage_policy=triage_policy or load_triage_policy(),
        cost_policy=load_cost_policy(),
        control_policy=load_control_policy(),
        valuation_policy=load_valuation_policy(),
    )


def test_plan_emits_selected_guardrail_and_case_awaits_approval() -> None:
    now = datetime(2026, 1, 5, 17, 0, tzinfo=UTC)
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    case = _case(cases)
    service = _service(cases, triage, audit, FixedClock(now))

    plan = service.plan_shift("run-2026-01-05-a", at=now, watermark=now)

    assert plan is not None
    assert plan.revision == 1
    assert plan.shift_key == "2026-01-05|evening"
    assert len(plan.items) == 1
    item = plan.items[0]
    assert item.disposition is PlanDisposition.SELECTED
    assert item.action is TriageAction.L3_QUARANTINE
    assert item.reason.value == "guardrail"
    updated = cases.get(case.case_id)
    assert updated is not None
    assert updated.status == "AWAITING_APPROVAL"
    assert updated.last_plan_id == plan.plan_id
    assert updated.approval_due_at is not None
    assert audit.verify("run-2026-01-05-a") is True


def test_plan_hash_is_reproducible() -> None:
    now = datetime(2026, 1, 5, 17, 0, tzinfo=UTC)

    def run() -> tuple[str, int]:
        cases = InMemoryCaseRepository()
        triage = InMemoryTriageRepository()
        audit = InMemoryAuditRepository()
        _case(cases)
        service = _service(cases, triage, audit, FixedClock(now))
        plan = service.plan_shift("run-2026-01-05-a", at=now, watermark=now)
        assert plan is not None
        return plan.plan_hash(), len(plan.items)

    assert run() == run()


def test_plan_revision_does_not_mutate_the_old_plan() -> None:
    now = datetime(2026, 1, 5, 17, 0, tzinfo=UTC)
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    case = _case(cases)
    service = _service(cases, triage, audit, FixedClock(now))
    first = service.plan_shift("run-2026-01-05-a", at=now, watermark=now)
    assert first is not None
    original_hash = first.plan_hash()
    current = cases.get(case.case_id)
    assert current is not None
    cases.update(replace(current, plan_revision_required=True), expected_version=current.version)

    second = service.plan_shift(
        "run-2026-01-05-a",
        at=datetime(2026, 1, 5, 17, 10, tzinfo=UTC),
        watermark=datetime(2026, 1, 5, 17, 10, tzinfo=UTC),
    )

    assert second is not None
    assert second.revision == 2
    assert second.previous_plan_id == first.plan_id
    assert triage.get_plan(first.plan_id).plan_hash() == original_hash  # type: ignore[union-attr]


def test_tight_budget_defers_a_second_case() -> None:
    now = datetime(2026, 1, 5, 17, 0, tzinfo=UTC)
    policy = replace(
        load_triage_policy(),
        controller_minutes=30,
        qa_minutes=20,
        alert_cap=1,
        audit_reserve_share=Decimal("0"),
    )
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    _case(cases, family="phantom_receipt", location="BIN-A-01")
    _case(cases, family="phantom_receipt", location="BIN-A-02")
    service = _service(cases, triage, audit, FixedClock(now), triage_policy=policy)

    plan = service.plan_shift("run-2026-01-05-a", at=now, watermark=now)

    assert plan is not None
    dispositions = sorted(item.disposition.value for item in plan.items)
    assert dispositions == ["deferred", "selected"]
    deferred = next(item for item in plan.items if item.disposition is PlanDisposition.DEFERRED)
    assert deferred.reason.value == "capacity"


def test_data_gap_case_is_suppressed_not_planned() -> None:
    now = datetime(2026, 1, 5, 17, 0, tzinfo=UTC)
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    _case(cases, family="data_gap")
    service = _service(cases, triage, audit, FixedClock(now))

    plan = service.plan_shift("run-2026-01-05-a", at=now, watermark=now)

    assert plan is not None
    assert len(plan.items) == 1
    assert plan.items[0].disposition is PlanDisposition.SUPPRESSED
    assert plan.items[0].reason.value == "data_gap"


def test_finalized_action_log_includes_phase5_plan() -> None:
    now = datetime(2026, 1, 5, 17, 0, tzinfo=UTC)
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    _case(cases)
    service = _service(cases, triage, audit, FixedClock(now))
    plan = service.plan_shift("run-2026-01-05-a", at=now, watermark=now)
    assert plan is not None

    records = build_finalized_action_log(cases, "run-2026-01-05-a", triage_repository=triage)

    assert any(record.get("record_type") == "triage_plan" for record in records)

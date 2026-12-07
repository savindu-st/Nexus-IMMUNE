from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryAuditRepository, InMemoryTriageRepository
from immune.adapters.wms.stub import StubWmsWriter
from immune.application.control import ControlWriterService
from immune.application.ports import AppendResult, CaseRecord, CommandState, WmsResult
from immune.application.triage import TriageService
from immune.application.triage_config import (
    load_control_policy,
    load_cost_policy,
    load_triage_policy,
    load_valuation_policy,
)
from immune.domain.cases import EvidenceCard, EvidenceReason
from immune.domain.errors import ApprovalAlreadyUsed, ApprovalPolicyError, ContractViolation
from immune.domain.events import ActionLevel, ActionType, OutcomeKind, OutcomeReason
from immune.domain.ids import case_id_for, evidence_id_for
from immune.domain.triage import ControlState, ExecutionMode, ReconciliationState


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class FakeControlSink:
    def __init__(self) -> None:
        self.events: list[tuple[object, bytes, bytes]] = []

    def append_control(self, event, *, target_hash, parameters_hash):  # type: ignore[no-untyped-def]
        self.events.append((event, target_hash, parameters_hash))
        return AppendResult(event_id=event.event_id, offset=len(self.events), duplicate=False)


class UnknownWms:
    def write(self, command):  # type: ignore[no-untyped-def]
        return WmsResult(command_id=command.command_id, state=CommandState.UNKNOWN)

    def get(self, command_id):  # type: ignore[no-untyped-def]
        return None


class FailedWms:
    def write(self, command):  # type: ignore[no-untyped-def]
        return WmsResult(command_id=command.command_id, state=CommandState.FAILED)

    def get(self, command_id):  # type: ignore[no-untyped-def]
        return None


def _setup(
    *,
    mode: ExecutionMode = ExecutionMode.SHADOW,
    wms=None,
    control_sink=None,
    now: datetime | None = None,
):
    current = now or datetime(2026, 1, 5, 17, 0, tzinfo=UTC)
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    clock = FixedClock(current)
    key = "run-2026-01-05-a|01234567890123|BIN-A-01|cold_chain"
    case_id = case_id_for(key)
    cases.create(
        CaseRecord(
            case_id=case_id,
            run_id="run-2026-01-05-a",
            case_key=key,
            status="OPEN",
            version=0,
            primary_archetype="cold_chain",
            provisional_basis=False,
            created_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            first_seen=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            last_seen=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
        )
    )
    cases.append_evidence(
        EvidenceCard(
            evidence_id=evidence_id_for(case_id, 1),
            case_id=case_id,
            run_id="run-2026-01-05-a",
            version=1,
            reason_code=EvidenceReason.COLD_CHAIN,
            state_revision=1,
            aggregate_version=1,
            state_hash="0" * 64,
            event_ids=(uuid4(),),
            obligation_id=uuid4(),
            gtin="01234567890123",
            location_id="BIN-A-01",
            lot_id="LOT-1",
            qty=Decimal("10.000"),
            deadline=datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
            observed_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            provisional=False,
            policy_version="policy.triage.v1",
            created_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            calibrated_probability=Decimal("0.9"),
            detector_score=Decimal("2.000000"),
        )
    )
    control_policy = replace(load_control_policy(), mode=mode)
    service = TriageService(
        case_repository=cases,
        triage_repository=triage,
        audit_repository=audit,
        event_sink=InMemoryEventLog(clock),
        clock=clock,
        triage_policy=load_triage_policy(),
        cost_policy=load_cost_policy(),
        control_policy=control_policy,
        valuation_policy=load_valuation_policy(),
    )
    plan = service.plan_shift("run-2026-01-05-a", at=current, watermark=current)
    assert plan is not None
    writer = ControlWriterService(
        triage_repository=triage,
        case_repository=cases,
        wms_writer=wms or StubWmsWriter(),
        event_sink=control_sink,
        audit_repository=audit,
        clock=clock,
        control_policy=control_policy,
    )
    return cases, triage, audit, service, writer, plan, case_id


def _approve(service, plan, case_id, *, role="QA", ref="user-1", key="decision-1"):
    case = service._cases.get(case_id)
    assert case is not None
    return service.decide(
        case_id=case_id,
        plan_id=plan.plan_id,
        action_level=ActionLevel.L3,
        action_type=ActionType.QUARANTINE,
        decision="approve",
        approver_ref=ref,
        approver_role=role,
        expected_case_version=case.version,
        idempotency_key=key,
        at=datetime(2026, 1, 5, 17, 5, tzinfo=UTC),
    )


def test_approval_binds_action_and_is_single_use() -> None:
    _cases, triage, audit, service, _writer, plan, case_id = _setup()
    case, approval, command = _approve(service, plan, case_id)

    assert case.status == "ACTIONED"
    assert approval is not None
    assert command is not None
    assert approval.action_level is ActionLevel.L3
    assert approval.action_type is ActionType.QUARANTINE
    assert command.state is ControlState.PENDING
    assert approval.approved_by_role == "QA"
    assert audit.verify("run-2026-01-05-a") is True

    triage.reserve_approval(
        approval.approval_id,
        command.command_id,
        reserved_at=datetime(2026, 1, 5, 17, 6, tzinfo=UTC),
    )
    with pytest.raises(ApprovalAlreadyUsed):
        triage.reserve_approval(
            approval.approval_id,
            uuid4(),
            reserved_at=datetime(2026, 1, 5, 17, 7, tzinfo=UTC),
        )


def test_self_approval_and_admin_approval_are_rejected() -> None:
    _cases, _triage, _audit, service, _writer, plan, case_id = _setup()
    with pytest.raises(ApprovalPolicyError):
        _approve(service, plan, case_id, ref="triage")
    with pytest.raises(ApprovalPolicyError):
        _approve(service, plan, case_id, role="admin")


def test_idempotent_decision_returns_the_same_approval() -> None:
    _cases, _triage, _audit, service, _writer, plan, case_id = _setup()
    _case, approval, command = _approve(service, plan, case_id)
    again = _approve(service, plan, case_id, key="decision-1")
    assert again[1].approval_id == approval.approval_id  # type: ignore[union-attr]
    assert again[2].command_id == command.command_id  # type: ignore[union-attr]
    with pytest.raises(ContractViolation):
        _approve(service, plan, case_id, key="decision-2")


def test_shadow_mode_does_not_reserve_or_call_wms() -> None:
    wms = StubWmsWriter()
    _cases, triage, _audit, service, writer, plan, case_id = _setup(wms=wms)
    _, approval, command = _approve(service, plan, case_id)
    assert approval is not None and command is not None

    result = writer.execute(command.command_id, at=datetime(2026, 1, 5, 17, 6, tzinfo=UTC))

    assert result.state is ControlState.SHADOWED
    assert triage.approval_reservation(approval.approval_id) is None
    assert wms.calls == 0


def test_assisted_mode_consumes_approval_and_writes_control_event() -> None:
    sink = FakeControlSink()
    wms = StubWmsWriter()
    _cases, triage, _audit, service, writer, plan, case_id = _setup(
        mode=ExecutionMode.ASSISTED, wms=wms, control_sink=sink
    )
    _, approval, command = _approve(service, plan, case_id)
    assert approval is not None and command is not None

    result = writer.execute(command.command_id, at=datetime(2026, 1, 5, 17, 6, tzinfo=UTC))

    assert result.state is ControlState.APPLIED
    reservation = triage.approval_reservation(approval.approval_id)
    assert reservation is not None
    assert reservation["consumed_at"] is not None
    assert len(sink.events) == 1
    _, target_hash, parameters_hash = sink.events[0]
    assert target_hash.hex() == approval.target_hash
    assert parameters_hash.hex() == approval.parameters_hash


def test_timeout_opens_reconciliation_without_consuming_approval() -> None:
    _cases, triage, _audit, service, writer, plan, case_id = _setup(
        mode=ExecutionMode.ASSISTED, wms=UnknownWms()
    )
    _, approval, command = _approve(service, plan, case_id)
    assert approval is not None and command is not None

    result = writer.execute(command.command_id, at=datetime(2026, 1, 5, 17, 6, tzinfo=UTC))

    assert result.state is ControlState.UNKNOWN
    reservations = triage.list_reconciliations("run-2026-01-05-a")
    assert len(reservations) == 1
    assert reservations[0].status is ReconciliationState.OPEN
    reservation = triage.approval_reservation(approval.approval_id)
    assert reservation is not None
    assert reservation["consumed_at"] is None


def test_failed_wms_opens_reconciliation() -> None:
    _cases, triage, _audit, service, writer, plan, case_id = _setup(
        mode=ExecutionMode.ASSISTED, wms=FailedWms()
    )
    _, approval, command = _approve(service, plan, case_id)
    assert approval is not None and command is not None

    result = writer.execute(command.command_id, at=datetime(2026, 1, 5, 17, 6, tzinfo=UTC))

    assert result.state is ControlState.FAILED
    assert len(triage.list_reconciliations("run-2026-01-05-a")) == 1


def test_outcome_closes_actioned_case() -> None:
    _cases, _triage, audit, service, _writer, plan, case_id = _setup()
    case, _, _ = _approve(service, plan, case_id)
    updated, decision = service.record_outcome(
        case_id=case_id,
        outcome=OutcomeKind.CONFIRMED,
        reason_code=OutcomeReason.COUNT_MATCHED,
        source="human",
        expected_case_version=case.version,
        idempotency_key="outcome-1",
        at=datetime(2026, 1, 5, 18, 0, tzinfo=UTC),
    )
    assert updated.status == "CLOSED_CONFIRMED"
    assert decision.decision == "outcome"
    assert audit.verify("run-2026-01-05-a") is True

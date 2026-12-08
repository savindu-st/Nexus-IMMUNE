"""Phase 5 case lifecycle, capacity triage and approval use cases."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from time import perf_counter
from typing import Any, cast
from uuid import UUID

from immune.application.ports import (
    CaseRecord,
    CaseRepository,
    Clock,
    ControlEventSink,
    EventSink,
    TriageRepository,
)
from immune.domain.cases import ArchetypeFamily, CaseStatus, EvidenceCard
from immune.domain.errors import (
    AggregateVersionConflict,
    ApprovalPolicyError,
    CaseNotFound,
    ContractViolation,
)
from immune.domain.events import (
    ActionLevel,
    ActionType,
    ApprovalEvent,
    EventClass,
    OutcomeEvent,
    OutcomeKind,
    OutcomeReason,
    RejectionEvent,
    RejectionReason,
)
from immune.domain.ids import (
    approval_id_for,
    command_id_for,
    decision_id_for,
    outcome_id_for,
    plan_id_for,
    simulated_event_id,
    task_id_for,
)
from immune.domain.triage import (
    ActionTask,
    ApprovalRecord,
    AuditEventType,
    CaseCloseReason,
    CaseDecisionRecord,
    CaseOutcomeRecord,
    ControlCommandRecord,
    ControlPolicy,
    ControlState,
    CostPolicy,
    OutcomeSource,
    PlanDisposition,
    PlanItem,
    ReconciliationRecord,
    ReconciliationState,
    TaskStatus,
    TriageAction,
    TriageDecision,
    TriageInput,
    TriageLevel,
    TriagePlan,
    TriagePolicy,
    TriageReason,
    ValuationPolicy,
    assert_case_transition,
    canonical_hash,
    case_cooldown_until,
    decide_action,
    event_action_type,
    level_for_action,
    parameters_hash_for,
    target_hash_for,
    triage_level_for_action,
)
from immune.observability.metrics import (
    APPROVALS,
    TRIAGE_PLAN_ITEMS,
    TRIAGE_PLAN_SECONDS,
    TRIAGE_PLANS,
)
from immune.policy.rbac import ApprovalRequest, Role, validate_approval

_SEVERITY_ORDER = {"L3": 3, "L4": 4}


def _status(value: str) -> CaseStatus:
    return CaseStatus(value)


def _latest_evidence(repository: CaseRepository, case: CaseRecord) -> EvidenceCard | None:
    rows = repository.list_evidence(case.case_id, limit=10_000)
    return rows[-1] if rows else None


def _probability(case: CaseRecord, evidence: EvidenceCard | None) -> Decimal:
    if evidence is not None and evidence.calibrated_probability is not None:
        return evidence.calibrated_probability
    raw = case.metadata.get("case_probability")
    if raw is not None:
        return Decimal(str(raw))
    return Decimal("0.5")


def _perishability(family: str | None) -> Decimal:
    if family in {ArchetypeFamily.COLD_CHAIN.value, ArchetypeFamily.EXPIRY_DRIFT.value}:
        return Decimal("0.9")
    return Decimal("0.2")


def _zone_criticality(location: str | None, zone: str | None) -> Decimal:
    candidates = [value for value in (location, zone) if value]
    if any(value and value.upper().startswith("COLD") for value in candidates):
        return Decimal("1.0")
    return Decimal("0.5")


def _action_minutes(item_action: TriageAction, term_minutes: int, policy: TriagePolicy) -> int:
    level = level_for_action(item_action)
    if level is ActionLevel.L3:
        return term_minutes + policy.approval_minutes_l3
    if level is ActionLevel.L4:
        return term_minutes + policy.approval_minutes_l4
    return term_minutes


def _budget_for(action: TriageAction, minutes: int, policy: TriagePolicy) -> tuple[int, int]:
    """Return (controller minutes, qa minutes) consumed by one action."""
    level = triage_level_for_action(action)
    if level is TriageLevel.L2:
        return minutes, 0
    if level is TriageLevel.L3:
        return minutes - policy.approval_minutes_l3, policy.approval_minutes_l3
    if level is TriageLevel.L4:
        return minutes - policy.approval_minutes_l4, policy.approval_minutes_l4
    return 0, 0


class TriageService:
    """The single case/plan/approval service used by the API and demos."""

    def __init__(
        self,
        *,
        case_repository: CaseRepository,
        triage_repository: TriageRepository,
        audit_repository: object,
        event_sink: EventSink | ControlEventSink | None,
        clock: Clock,
        triage_policy: TriagePolicy,
        cost_policy: CostPolicy,
        control_policy: ControlPolicy,
        valuation_policy: ValuationPolicy,
        memory_lookup: Callable[[CaseRecord, EvidenceCard, str], Any] | None = None,
        outcome_hook: Callable[[CaseOutcomeRecord], Any] | None = None,
    ) -> None:
        self._cases = case_repository
        self._triage = triage_repository
        self._audit = audit_repository
        self._events = event_sink
        self._clock = clock
        self._triage_policy = triage_policy
        self._cost_policy = cost_policy
        self._control_policy = control_policy
        self._valuation = valuation_policy
        self._memory_lookup = memory_lookup
        self._outcome_hook = outcome_hook

    # ------------------------------------------------------------------
    # Audit / events
    # ------------------------------------------------------------------

    def _audit_event(
        self,
        *,
        run_id: str,
        event_type: AuditEventType,
        payload: Mapping[str, object],
        actor_role: str,
        at: datetime,
    ) -> None:
        append = getattr(self._audit, "append", None)
        if append is None:
            return
        append(
            run_id=run_id,
            event_type=event_type.value,
            actor_role=actor_role,
            payload=payload,
            occurred_at=at,
        )

    def _append_event(self, event: object) -> None:
        if self._events is None:
            return
        append = getattr(self._events, "append", None)
        if append is None:
            raise ContractViolation("event sink does not support decision events")
        append(event)

    def _decision_event_id(self, run_id: str, source_id: str, seq: int) -> UUID:
        return simulated_event_id(run_id, source_id, seq)

    # ------------------------------------------------------------------
    # Case transitions
    # ------------------------------------------------------------------

    def transition_case(
        self,
        case: CaseRecord,
        target: CaseStatus,
        *,
        at: datetime,
        reason: str,
        actor_role: str = "triage",
        patch: Mapping[str, object] | None = None,
    ) -> CaseRecord:
        assert_case_transition(case.status, target)
        values: dict[str, object] = {
            "status": target.value,
            "last_seen": at,
        }
        if patch:
            values.update(patch)
        updated = replace(case, **values)  # type: ignore[arg-type]
        updated = self._cases.update(updated, expected_version=case.version)
        self._audit_event(
            run_id=case.run_id,
            event_type=AuditEventType.CASE_TRANSITIONED,
            payload={
                "case_id": str(case.case_id),
                "from": case.status,
                "to": target.value,
                "reason": reason,
            },
            actor_role=actor_role,
            at=at,
        )
        return updated

    def _ensure_triaged(self, case: CaseRecord, *, at: datetime) -> CaseRecord:
        if _status(case.status) is CaseStatus.OPEN:
            return self.transition_case(case, CaseStatus.TRIAGED, at=at, reason="scored")
        return case

    # ------------------------------------------------------------------
    # Planning
    # ------------------------------------------------------------------

    def plan_shift(
        self,
        run_id: str,
        *,
        at: datetime,
        watermark: datetime,
    ) -> TriagePlan | None:
        started = perf_counter()
        window = self._triage_policy.planning_shift(at)
        barrier = self._triage_policy.barrier_for(window)
        if at < barrier or watermark < barrier:
            return None
        latest = self._triage.latest_plan(run_id, window.shift_key)
        cases = list(self._cases.list_open(run_id, limit=10_000))
        if latest is not None and not any(case.plan_revision_required for case in cases):
            planned = {item.case_id for item in latest.items}
            if all(case.case_id in planned for case in cases):
                return latest
        revision = latest.revision + 1 if latest is not None else 1
        plan_id = plan_id_for(run_id, window.shift_key, revision)
        expires_at = window.end + timedelta(minutes=self._triage_policy.plan_expiry_minutes)

        candidates: list[tuple[CaseRecord, EvidenceCard, TriageDecision, int, int, bool]] = []
        suppressed_rows: list[tuple[CaseRecord, EvidenceCard, TriageReason]] = []
        memory_apps: dict[UUID, Any] = {}
        for case in sorted(cases, key=lambda row: str(row.case_id)):
            if case.created_at is not None and case.created_at > barrier:
                continue
            evidence = _latest_evidence(self._cases, case)
            if evidence is None:
                continue
            family = case.primary_archetype
            probability = _probability(case, evidence)
            if family == ArchetypeFamily.DATA_GAP.value:
                suppressed_rows.append((case, evidence, TriageReason.DATA_GAP))
                continue
            if case.suppression_expires_at is not None and at < case.suppression_expires_at:
                suppressed_rows.append((case, evidence, TriageReason.COOLDOWN))
                continue
            if self._memory_lookup is not None:
                application = self._memory_lookup(case, evidence, window.shift_id)
                if application is not None:
                    memory_apps[case.case_id] = application
            qty = evidence.qty if evidence.qty > 0 else Decimal("1")
            value = self._valuation.value_at_risk_cents(gtin=evidence.gtin, family=family, qty=qty)
            robust = evidence.detector_score or Decimal("0")
            decision = decide_action(
                TriageInput(
                    probability=probability,
                    value_at_risk_cents=value,
                    perishability=_perishability(family),
                    zone_criticality=_zone_criticality(evidence.location_id, case.zone_id),
                    robust_score=robust,
                    provisional=case.provisional_basis,
                    cold_chain=family == ArchetypeFamily.COLD_CHAIN.value,
                    negative_available=family == ArchetypeFamily.NEGATIVE_AVAILABLE.value,
                ),
                self._cost_policy,
            )
            if decision.chosen is None:
                candidates.append((case, evidence, decision, 0, 0, False))
                continue
            minutes = _action_minutes(
                decision.chosen.action, decision.chosen.minutes, self._triage_policy
            )
            age_hours = 0
            if case.first_seen is not None:
                age_hours = max(0, int((at - case.first_seen).total_seconds() // 3600))
            boost = (
                min(
                    self._triage_policy.aging_cap_hours,
                    age_hours,
                )
                * self._triage_policy.aging_rate_cents_per_hour
            )
            candidates.append((case, evidence, decision, minutes, boost, decision.guardrail))

        # First pass: hard guardrails. Second pass: fairness reserve. Third: rank.
        selected: list[tuple[CaseRecord, EvidenceCard, TriageDecision, int, int, bool, int]] = []
        remaining = {
            "controller": self._triage_policy.controller_minutes
            - int(self._triage_policy.controller_minutes * self._triage_policy.audit_reserve_share),
            "qa": self._triage_policy.qa_minutes,
            "alerts": self._triage_policy.alert_cap,
        }
        guardrails = [row for row in candidates if row[5]]
        guardrails.sort(
            key=lambda row: (
                -row[2].chosen.benefit_cents if row[2].chosen else 0,
                str(row[0].case_id),
            )
        )
        selected_ids: set[UUID] = set()
        for row in guardrails:
            case, evidence, decision, minutes, boost, _ = row
            if decision.chosen is None:
                continue
            controller, qa = _budget_for(decision.chosen.action, minutes, self._triage_policy)
            overrun = controller > remaining["controller"] or qa > remaining["qa"]
            remaining["controller"] -= controller
            remaining["qa"] -= qa
            remaining["alerts"] -= 1
            selected.append((case, evidence, decision, minutes, boost, overrun, 0))
            selected_ids.add(case.case_id)

        normal = [row for row in candidates if not row[5] and row[0].case_id not in selected_ids]
        normal.sort(
            key=lambda row: (
                -self._priority(row[2], row[3], row[4]),
                -row[2].severity,
                row[0].first_seen or at,
                str(row[0].case_id),
            )
        )
        fairness_minutes = int(
            self._triage_policy.controller_minutes * self._triage_policy.fairness_share
        )
        fairness_used = 0
        deferred: list[tuple[CaseRecord, EvidenceCard, TriageDecision, int, int, bool]] = []
        for row in normal:
            case, evidence, decision, minutes, boost, _ = row
            if decision.chosen is None:
                deferred.append(row)
                continue
            controller, qa = _budget_for(decision.chosen.action, minutes, self._triage_policy)
            old = case.first_seen is not None and (at - case.first_seen) >= timedelta(
                hours=self._triage_policy.fairness_age_hours
            )
            fairness = old and fairness_used + controller <= fairness_minutes
            fits = fairness or (
                controller <= remaining["controller"]
                and qa <= remaining["qa"]
                and remaining["alerts"] > 0
            )
            if not fits:
                deferred.append(row)
                continue
            remaining["controller"] -= controller
            remaining["qa"] -= qa
            remaining["alerts"] -= 1
            if fairness:
                fairness_used += controller
            selected.append((case, evidence, decision, minutes, boost, False, 0))
            selected_ids.add(case.case_id)

        items: list[PlanItem] = []
        selected.sort(
            key=lambda row: (
                -self._priority(row[2], row[3], row[4]),
                -row[2].severity,
                row[0].first_seen or at,
                str(row[0].case_id),
            )
        )
        for rank, (case, _evidence, decision, minutes, boost, overrun, _) in enumerate(
            selected, start=1
        ):
            assert decision.chosen is not None
            adjusted = decision.chosen.benefit_cents + boost
            priority = self._priority(decision, minutes, boost)
            memory_hits, uplift, prefill_action, prefill_level = self._memory_fields(
                memory_apps.get(case.case_id)
            )
            items.append(
                PlanItem(
                    case_id=case.case_id,
                    disposition=PlanDisposition.SELECTED,
                    rank=rank,
                    priority=priority,
                    benefit_cents=decision.chosen.benefit_cents,
                    adjusted_benefit_cents=adjusted,
                    minutes=minutes,
                    action=decision.chosen.action,
                    reason=decision.reason,
                    severity=decision.severity + uplift,
                    probability=decision.probability,
                    value_at_risk_cents=decision.value_at_risk_cents,
                    cost_none_cents=decision.cost_none_cents,
                    cost_action_cents=decision.chosen.expected_cost_cents,
                    expires_at=expires_at,
                    near_tie=decision.near_tie,
                    capacity_overrun=overrun,
                    alternatives=decision.alternatives,
                    memory_hits=memory_hits,
                    severity_uplift=uplift,
                    prefill_action=prefill_action,
                    prefill_level=prefill_level,
                )
            )
        for case, _evidence, reason in suppressed_rows:
            items.append(
                PlanItem(
                    case_id=case.case_id,
                    disposition=PlanDisposition.SUPPRESSED,
                    rank=0,
                    priority=Decimal("0"),
                    benefit_cents=0,
                    adjusted_benefit_cents=0,
                    minutes=0,
                    action=TriageAction.L1_OBSERVE,
                    reason=reason,
                    severity=Decimal("0"),
                    probability=Decimal("0"),
                    value_at_risk_cents=0,
                    cost_none_cents=0,
                    cost_action_cents=0,
                    expires_at=expires_at,
                    alternatives=(),
                )
            )
        for case, _evidence, decision, minutes, boost, _ in deferred:
            if decision.chosen is None:
                disposition = PlanDisposition.DEFERRED
                reason = decision.reason
                action = TriageAction.L1_OBSERVE
                priority = Decimal("0")
                benefit = Decimal("0")
            else:
                disposition = PlanDisposition.DEFERRED
                reason = TriageReason.CAPACITY
                action = decision.chosen.action
                priority = self._priority(decision, minutes, boost)
                benefit = Decimal(decision.chosen.benefit_cents)
            items.append(
                PlanItem(
                    case_id=case.case_id,
                    disposition=disposition,
                    rank=0,
                    priority=priority,
                    benefit_cents=int(benefit),
                    adjusted_benefit_cents=int(benefit) + boost,
                    minutes=minutes,
                    action=action,
                    reason=reason,
                    severity=decision.severity
                    + self._memory_fields(memory_apps.get(case.case_id))[1],
                    probability=decision.probability,
                    value_at_risk_cents=decision.value_at_risk_cents,
                    cost_none_cents=decision.cost_none_cents,
                    cost_action_cents=(
                        decision.chosen.expected_cost_cents if decision.chosen else 0
                    ),
                    expires_at=expires_at,
                    near_tie=decision.near_tie,
                    alternatives=decision.alternatives,
                    memory_hits=self._memory_fields(memory_apps.get(case.case_id))[0],
                    severity_uplift=self._memory_fields(memory_apps.get(case.case_id))[1],
                    prefill_action=self._memory_fields(memory_apps.get(case.case_id))[2],
                    prefill_level=self._memory_fields(memory_apps.get(case.case_id))[3],
                )
            )

        capacity = {
            "controller_minutes": self._triage_policy.controller_minutes,
            "supervisor_minutes": self._triage_policy.supervisor_minutes,
            "qa_minutes": self._triage_policy.qa_minutes,
            "alert_cap": self._triage_policy.alert_cap,
            "audit_reserve_minutes": int(
                self._triage_policy.controller_minutes * self._triage_policy.audit_reserve_share
            ),
            "controller_overrun_minutes": max(0, -remaining["controller"]),
            "qa_overrun_minutes": max(0, -remaining["qa"]),
        }
        plan = TriagePlan(
            plan_id=plan_id,
            run_id=run_id,
            shift_key=window.shift_key,
            shift_start=window.start,
            shift_end=window.end,
            revision=revision,
            previous_plan_id=latest.plan_id if latest else None,
            policy_version=self._triage_policy.policy_version,
            policy_hash=canonical_hash(
                {
                    "triage": self._triage_policy.canonical_dict(),
                    "costs": self._cost_policy.canonical_dict(),
                }
            ),
            capacity=capacity,
            items=tuple(items),
            created_at=at,
        )
        plan = self._triage.save_plan(plan)
        self._audit_event(
            run_id=run_id,
            event_type=(AuditEventType.PLAN_REVISED if latest else AuditEventType.PLAN_EMITTED),
            payload={
                "plan_id": str(plan.plan_id),
                "shift_key": plan.shift_key,
                "revision": plan.revision,
                "selected": sum(
                    1 for item in plan.items if item.disposition is PlanDisposition.SELECTED
                ),
                "deferred": sum(
                    1 for item in plan.items if item.disposition is PlanDisposition.DEFERRED
                ),
                "suppressed": sum(
                    1 for item in plan.items if item.disposition is PlanDisposition.SUPPRESSED
                ),
            },
            actor_role="triage",
            at=at,
        )
        for item in plan.items:
            TRIAGE_PLAN_ITEMS.labels(item.disposition.value, item.reason.value).inc()
        TRIAGE_PLANS.labels("revised" if latest else "emitted").inc()
        TRIAGE_PLAN_SECONDS.observe(perf_counter() - started)
        self._apply_plan_to_cases(plan, at=at)
        return plan

    @staticmethod
    def _priority(decision: TriageDecision, minutes: int, boost: int) -> Decimal:
        if decision.chosen is None or minutes <= 0:
            return Decimal("0")
        value = Decimal(decision.chosen.benefit_cents + boost) / Decimal(minutes)
        return value.quantize(Decimal("0.000001"))

    @staticmethod
    def _memory_fields(
        application: Any,
    ) -> tuple[int, Decimal, TriageAction | None, TriageLevel | None]:
        if application is None:
            return 0, Decimal("0"), None, None
        return (
            int(application.hits),
            Decimal(application.severity_uplift),
            TriageAction(str(application.prefill_action)),
            TriageLevel(str(application.prefill_level)),
        )

    def _apply_plan_to_cases(self, plan: TriagePlan, *, at: datetime) -> None:
        by_case = {item.case_id: item for item in plan.items}
        for case in self._cases.list_open(plan.run_id, limit=10_000):
            item = by_case.get(case.case_id)
            if item is None:
                continue
            patches: dict[str, object] = {
                "severity": item.severity,
                "priority": item.priority,
                "last_plan_id": plan.plan_id,
                "action": item.action.value,
                "plan_revision_required": False,
            }
            if item.disposition is not PlanDisposition.SELECTED:
                if _status(case.status) is CaseStatus.OPEN:
                    self._ensure_triaged(case, at=at)
                current = self._cases.get(case.case_id)
                if current is not None:
                    self._cases.update(
                        replace(current, **cast(Any, patches)),
                        expected_version=current.version,
                    )
                continue
            target = (
                CaseStatus.AWAITING_APPROVAL
                if item.action in {TriageAction.L3_QUARANTINE, TriageAction.L4_FREEZE}
                else CaseStatus.ACTIONED
            )
            current = self._ensure_triaged(case, at=at)
            if _status(current.status) is not target:
                patches["approval_due_at"] = (
                    at + timedelta(minutes=self._triage_policy.approval_ttl_minutes)
                    if target is CaseStatus.AWAITING_APPROVAL
                    else None
                )
                patches["execution_mode"] = (
                    self._control_policy.mode.value if target is CaseStatus.ACTIONED else None
                )
                current = self.transition_case(
                    current,
                    target,
                    at=at,
                    reason=item.reason.value,
                    patch=patches,
                )
            else:
                current = self._cases.update(
                    replace(current, **cast(Any, patches)),
                    expected_version=current.version,
                )
            if item.action is not TriageAction.L1_OBSERVE:
                role = (
                    "QA"
                    if item.action is TriageAction.L3_QUARANTINE
                    else "manager"
                    if item.action is TriageAction.L4_FREEZE
                    else "controller"
                )
                task = ActionTask(
                    task_id=task_id_for(plan.plan_id, case.case_id, item.action.value),
                    run_id=plan.run_id,
                    case_id=case.case_id,
                    plan_id=plan.plan_id,
                    action=item.action,
                    assigned_role=role,
                    status=TaskStatus.OPEN,
                    due_at=item.expires_at,
                    created_at=at,
                )
                self._triage.save_task(task)

    # ------------------------------------------------------------------
    # Approval decisions
    # ------------------------------------------------------------------

    def decide(
        self,
        *,
        case_id: UUID,
        plan_id: UUID,
        action_level: ActionLevel,
        action_type: ActionType,
        decision: str,
        approver_ref: str,
        approver_role: str,
        expected_case_version: int,
        idempotency_key: str,
        reason_code: RejectionReason | None = None,
        at: datetime | None = None,
    ) -> tuple[CaseRecord, ApprovalRecord | None, ControlCommandRecord | None]:
        decide_at = at or self._clock.now()
        case = self._cases.get(case_id)
        if case is None:
            raise CaseNotFound("case does not exist", case_id=str(case_id))
        request_hash = canonical_hash(
            {
                "case_id": str(case_id),
                "plan_id": str(plan_id),
                "action_level": action_level.value,
                "action_type": action_type.value,
                "decision": decision,
                "approver_ref": approver_ref,
                "approver_role": approver_role,
                "reason_code": reason_code.value if reason_code else None,
            }
        )
        existing = self._triage.get_decision(case.run_id, idempotency_key)
        if existing is not None:
            if existing.request_hash != request_hash:
                raise ContractViolation(
                    "idempotency key reused with a different request",
                    idempotency_key=idempotency_key,
                )
            approval = (
                self._triage.get_approval(existing.approval_id) if existing.approval_id else None
            )
            command = self._triage.get_command(existing.command_id) if existing.command_id else None
            return case, approval, command
        if case.version != expected_case_version:
            raise AggregateVersionConflict(
                "case version mismatch",
                case_id=str(case_id),
                expected_version=expected_case_version,
                actual_version=case.version,
            )
        plan = self._triage.get_plan(plan_id)
        if plan is None:
            raise CaseNotFound("plan does not exist", plan_id=str(plan_id))
        item = next((row for row in plan.items if row.case_id == case_id), None)
        if item is None or item.disposition is not PlanDisposition.SELECTED:
            raise ContractViolation("case has no selected plan action", case_id=str(case_id))
        expected_level = level_for_action(item.action)
        expected_type = event_action_type(item.action)
        if expected_level is not action_level or expected_type is not action_type:
            raise ContractViolation(
                "approval action does not match the plan item",
                case_id=str(case_id),
                plan_id=str(plan_id),
            )
        if decision not in {"approve", "reject"}:
            raise ContractViolation("decision must be approve or reject")
        try:
            role = Role(approver_role)
        except ValueError as exc:
            raise ApprovalPolicyError("unknown approver role") from exc
        validate_approval(
            ApprovalRequest(
                action_level=action_level,
                action_type=action_type,
                requested_by_ref="triage",
                approved_by_ref=approver_ref,
                approved_by_role=role,
            )
        )
        status = _status(case.status)
        if status is not CaseStatus.AWAITING_APPROVAL:
            raise ContractViolation(
                "case is not awaiting approval", case_id=str(case_id), status=case.status
            )
        if case.approval_due_at is not None and decide_at >= case.approval_due_at:
            raise ContractViolation("approval deadline has expired", case_id=str(case_id))
        evidence = _latest_evidence(self._cases, case)
        if evidence is None:
            raise ContractViolation("case has no evidence", case_id=str(case_id))
        target_hash = target_hash_for(
            run_id=case.run_id,
            action=item.action,
            gtin=evidence.gtin,
            lot_id=evidence.lot_id,
            location=evidence.location_id,
        )
        parameters_hash = parameters_hash_for(
            action=item.action,
            action_level=action_level,
            policy_version=plan.policy_version,
            qty=evidence.qty,
        )
        decision_id = decision_id_for(case.run_id, idempotency_key)
        if decision == "reject":
            self._triage.save_decision(
                CaseDecisionRecord(
                    decision_id=decision_id,
                    run_id=case.run_id,
                    case_id=case.case_id,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    decision="reject",
                    approval_id=None,
                    command_id=None,
                    created_at=decide_at,
                )
            )
            seq = self._triage.next_event_seq(case.run_id, "triage")
            event = RejectionEvent(
                event_id=self._decision_event_id(case.run_id, "triage", seq),
                run_id=case.run_id,
                type="rejection",
                event_class=EventClass.DECISION,
                occurred_at=decide_at,
                source_id="triage",
                source_seq=seq,
                schema_version=1,
                supersedes_event_id=None,
                case_id=case.case_id,
                approval_id=None,
                reason_code=reason_code or RejectionReason.POLICY,
            )
            self._append_event(event)
            closed = self.transition_case(
                case,
                CaseStatus.CLOSED_REJECTED,
                at=decide_at,
                reason="approval_rejected",
                actor_role=approver_role,
                patch={
                    "closed_at": decide_at,
                    "close_reason": CaseCloseReason.REJECTED.value,
                    "cooldown_until": case_cooldown_until(
                        decide_at, CaseStatus.CLOSED_REJECTED, self._triage_policy
                    ),
                    "approval_due_at": None,
                },
            )
            self._audit_event(
                run_id=case.run_id,
                event_type=AuditEventType.APPROVAL_REJECTED,
                payload={
                    "case_id": str(case.case_id),
                    "plan_id": str(plan.plan_id),
                    "reason_code": (reason_code or RejectionReason.POLICY).value,
                },
                actor_role=approver_role,
                at=decide_at,
            )
            APPROVALS.labels(item.action.value, "reject").inc()
            return closed, None, None

        approval = ApprovalRecord(
            approval_id=approval_id_for(case.case_id, plan.plan_id, item.action.value),
            run_id=case.run_id,
            case_id=case.case_id,
            plan_id=plan.plan_id,
            action=item.action,
            action_level=action_level,
            action_type=action_type,
            target_hash=target_hash,
            parameters_hash=parameters_hash,
            policy_version=plan.policy_version,
            requested_by_ref="triage",
            approved_by_ref=approver_ref,
            approved_by_role=approver_role,
            expires_at=decide_at + timedelta(minutes=self._triage_policy.approval_ttl_minutes),
            created_at=decide_at,
        )
        approval = self._triage.save_approval(approval)
        command = ControlCommandRecord(
            command_id=command_id_for(approval.approval_id),
            run_id=case.run_id,
            case_id=case.case_id,
            plan_id=plan.plan_id,
            approval_id=approval.approval_id,
            idempotency_key=f"control:{approval.approval_id}",
            mode=self._control_policy.mode,
            action=item.action,
            action_level=action_level,
            action_type=action_type,
            target_hash=target_hash,
            parameters_hash=parameters_hash,
            payload={
                "gtin": evidence.gtin,
                "lot_id": evidence.lot_id,
                "location": evidence.location_id,
                "qty": f"{evidence.qty:f}",
            },
            state=ControlState.PENDING,
            attempts=0,
            external_ref=None,
            error_code=None,
            created_at=decide_at,
        )
        self._triage.save_command(command)
        seq = self._triage.next_event_seq(case.run_id, "triage")
        approval_event = ApprovalEvent(
            event_id=self._decision_event_id(case.run_id, "triage", seq),
            run_id=case.run_id,
            type="approval",
            event_class=EventClass.DECISION,
            occurred_at=decide_at,
            source_id="triage",
            source_seq=seq,
            schema_version=1,
            supersedes_event_id=None,
            case_id=case.case_id,
            approval_id=approval.approval_id,
            action_level=action_level,
            action_type=action_type,
            policy_version=plan.policy_version,
        )
        self._append_event(approval_event)
        updated = self.transition_case(
            case,
            CaseStatus.ACTIONED,
            at=decide_at,
            reason="approval_approved",
            actor_role=approver_role,
            patch={
                "approval_ref": approval.approval_id,
                "approver_role": approver_role,
                "execution_mode": command.mode.value,
                "approval_due_at": None,
            },
        )
        self._triage.save_decision(
            CaseDecisionRecord(
                decision_id=decision_id,
                run_id=case.run_id,
                case_id=case.case_id,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                decision="approve",
                approval_id=approval.approval_id,
                command_id=command.command_id,
                created_at=decide_at,
            )
        )
        self._audit_event(
            run_id=case.run_id,
            event_type=AuditEventType.APPROVAL_CREATED,
            payload={
                "case_id": str(case.case_id),
                "plan_id": str(plan.plan_id),
                "approval_id": str(approval.approval_id),
                "action": item.action.value,
                "action_level": action_level.value,
                "action_type": action_type.value,
                "target_hash": target_hash,
                "parameters_hash": parameters_hash,
            },
            actor_role=approver_role,
            at=decide_at,
        )
        APPROVALS.labels(item.action.value, "approve").inc()
        return updated, approval, command

    # ------------------------------------------------------------------
    # Outcomes and deadlines
    # ------------------------------------------------------------------

    def record_outcome(
        self,
        *,
        case_id: UUID,
        outcome: OutcomeKind,
        reason_code: OutcomeReason | None,
        source: str,
        expected_case_version: int,
        idempotency_key: str,
        at: datetime | None = None,
    ) -> tuple[CaseRecord, CaseDecisionRecord]:
        recorded_at = at or self._clock.now()
        case = self._cases.get(case_id)
        if case is None:
            raise CaseNotFound("case does not exist", case_id=str(case_id))
        if case.version != expected_case_version:
            raise AggregateVersionConflict(
                "case version mismatch",
                case_id=str(case_id),
                expected_version=expected_case_version,
                actual_version=case.version,
            )
        if source not in {"human", "sim_operator"}:
            raise ContractViolation("outcome source must be human or sim_operator")
        request_hash = canonical_hash(
            {
                "case_id": str(case_id),
                "outcome": outcome.value,
                "reason_code": reason_code.value if reason_code else None,
                "source": source,
            }
        )
        existing = self._triage.get_decision(case.run_id, idempotency_key)
        if existing is not None:
            if existing.request_hash != request_hash:
                raise ContractViolation("idempotency key reused with a different request")
            return case, existing
        record = CaseOutcomeRecord(
            outcome_id=outcome_id_for(case.case_id, outcome.value),
            run_id=case.run_id,
            case_id=case.case_id,
            outcome=outcome,
            reason_code=reason_code,
            source=OutcomeSource(source),
            recorded_at=recorded_at,
            approval_id=case.approval_ref,
        )
        self._triage.save_outcome(record)
        if self._outcome_hook is not None:
            self._outcome_hook(record)
        for task in self._triage.list_tasks(case.case_id):
            if task.status not in {
                TaskStatus.DONE,
                TaskStatus.CANCELLED,
                TaskStatus.EXPIRED,
            }:
                self._triage.update_task(
                    replace(task, status=TaskStatus.DONE, outcome_id=record.outcome_id)
                )
        decision = CaseDecisionRecord(
            decision_id=decision_id_for(case.run_id, idempotency_key),
            run_id=case.run_id,
            case_id=case.case_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            decision="outcome",
            approval_id=case.approval_ref,
            command_id=None,
            created_at=recorded_at,
        )
        self._triage.save_decision(decision)
        seq = self._triage.next_event_seq(case.run_id, "triage")
        event = OutcomeEvent(
            event_id=self._decision_event_id(case.run_id, "triage", seq),
            run_id=case.run_id,
            type="outcome",
            event_class=EventClass.DECISION,
            occurred_at=recorded_at,
            source_id="triage",
            source_seq=seq,
            schema_version=1,
            supersedes_event_id=None,
            case_id=case.case_id,
            outcome=outcome,
            reason_code=reason_code,
        )
        self._append_event(event)
        target = (
            CaseStatus.CLOSED_CONFIRMED
            if outcome is OutcomeKind.CONFIRMED
            else CaseStatus.CLOSED_REJECTED
        )
        if _status(case.status) is CaseStatus.ACTIONED:
            updated = self.transition_case(
                case,
                target,
                at=recorded_at,
                reason=f"outcome_{outcome.value}",
                actor_role=source,
                patch={
                    "closed_at": recorded_at,
                    "close_reason": (
                        CaseCloseReason.CONFIRMED.value
                        if target is CaseStatus.CLOSED_CONFIRMED
                        else CaseCloseReason.REJECTED.value
                    ),
                    "cooldown_until": case_cooldown_until(recorded_at, target, self._triage_policy),
                },
            )
        else:
            updated = case
        self._audit_event(
            run_id=case.run_id,
            event_type=AuditEventType.CASE_OUTCOME,
            payload={
                "case_id": str(case.case_id),
                "outcome": outcome.value,
                "reason_code": reason_code.value if reason_code else None,
                "source": source,
            },
            actor_role=source,
            at=recorded_at,
        )
        return updated, decision

    def resolve_reconciliation(
        self,
        reconciliation_id: UUID,
        *,
        resolution_code: str,
        at: datetime | None = None,
    ) -> ReconciliationRecord:
        resolved_at = at or self._clock.now()
        record = self._triage.get_reconciliation(reconciliation_id)
        if record is None:
            raise CaseNotFound(
                "reconciliation does not exist",
                reconciliation_id=str(reconciliation_id),
            )
        if not resolution_code:
            raise ContractViolation("resolution_code is required")
        resolved = replace(
            record,
            status=ReconciliationState.RESOLVED,
            resolution_code=resolution_code,
            resolved_at=resolved_at,
        )
        resolved = self._triage.update_reconciliation(resolved)
        self._audit_event(
            run_id=resolved.run_id,
            event_type=AuditEventType.RECONCILIATION_RESOLVED,
            payload={
                "reconciliation_id": str(resolved.reconciliation_id),
                "resolution_code": resolution_code,
            },
            actor_role="triage",
            at=resolved_at,
        )
        return resolved

    def process_deadlines(self, run_id: str, *, at: datetime) -> int:
        expired = 0
        for case in self._cases.list_open(run_id, limit=10_000):
            if _status(case.status) is not CaseStatus.AWAITING_APPROVAL:
                continue
            if case.approval_due_at is None:
                continue
            ttl = timedelta(minutes=self._triage_policy.approval_ttl_minutes)
            escalated = bool(case.metadata.get("escalated_at"))
            if not escalated and at >= case.approval_due_at:
                metadata = dict(case.metadata)
                metadata["escalated_at"] = at.isoformat()
                self._cases.update(replace(case, metadata=metadata), expected_version=case.version)
                self._audit_event(
                    run_id=run_id,
                    event_type=AuditEventType.APPROVAL_ESCALATED,
                    payload={
                        "case_id": str(case.case_id),
                        "escalation_role": self._triage_policy.escalation_role,
                    },
                    actor_role="triage",
                    at=at,
                )
            if at >= case.approval_due_at + ttl:
                self.transition_case(
                    case,
                    CaseStatus.EXPIRED,
                    at=at,
                    reason="approval_expired",
                    patch={
                        "closed_at": at,
                        "close_reason": CaseCloseReason.EXPIRED.value,
                        "approval_due_at": None,
                    },
                )
                self._audit_event(
                    run_id=run_id,
                    event_type=AuditEventType.APPROVAL_EXPIRED,
                    payload={"case_id": str(case.case_id)},
                    actor_role="triage",
                    at=at,
                )
                expired += 1
        return expired


__all__ = ["TriageService"]

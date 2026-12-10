"""Phase 5 triage, approval and control domain values (architecture §7).

Pure types only: no YAML, database, environment or wall clock. Every canonical record uses
integer cents and decimal strings; floats are rejected by the canonical JSON helper.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from enum import StrEnum
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import rfc8785

from immune.domain.cases import CaseStatus
from immune.domain.events import ActionLevel, ActionType, OutcomeKind, OutcomeReason
from immune.domain.ids import validate_run_id
from immune.domain.time import ensure_utc, format_utc

SCALE = Decimal("0.000001")
ZERO = Decimal("0")
ONE = Decimal("1")
_DECIMAL_PATTERN = re.compile(r"^-?[0-9]+(?:\.[0-9]{1,12})?$")


class TriageAction(StrEnum):
    L1_OBSERVE = "L1_observe"
    L2_COUNT = "L2_count"
    L3_QUARANTINE = "L3_quarantine"
    L4_FREEZE = "L4_freeze"


class TriageLevel(StrEnum):
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"


class PlanDisposition(StrEnum):
    SELECTED = "selected"
    DEFERRED = "deferred"
    SUPPRESSED = "suppressed"


class TriageReason(StrEnum):
    RANKED = "ranked"
    GUARDRAIL = "guardrail"
    AGING = "aging"
    CAPACITY = "capacity"
    SUPPRESSED = "suppressed"
    COOLDOWN = "cooldown"
    PROVISIONAL = "provisional"
    NO_ACTION = "no_action"
    DATA_GAP = "data_gap"
    POLICY = "policy"
    DUPLICATE = "duplicate"


class CaseCloseReason(StrEnum):
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"
    COOLDOWN = "cooldown"


class ExecutionMode(StrEnum):
    SHADOW = "shadow"
    ASSISTED = "assisted"


class OutcomeSource(StrEnum):
    HUMAN = "human"
    SIM_OPERATOR = "sim_operator"


class TaskStatus(StrEnum):
    OPEN = "open"
    CLAIMED = "claimed"
    DONE = "done"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ControlState(StrEnum):
    PENDING = "pending"
    APPLIED = "applied"
    FAILED = "failed"
    UNKNOWN = "unknown"
    SHADOWED = "shadowed"


class ReconciliationState(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class LinkRelation(StrEnum):
    CHILD = "child"
    REOPEN = "reopen"
    CONTRADICTION = "contradiction"
    RECURRENCE = "recurrence"


class AuditEventType(StrEnum):
    CASE_OPENED = "case.opened"
    CASE_TRANSITIONED = "case.transitioned"
    CASE_OUTCOME = "case.outcome_recorded"
    PLAN_EMITTED = "plan.emitted"
    PLAN_REVISED = "plan.revised"
    APPROVAL_CREATED = "approval.created"
    APPROVAL_REJECTED = "approval.rejected"
    APPROVAL_EXPIRED = "approval.expired"
    APPROVAL_ESCALATED = "approval.escalated"
    CONTROL_PENDING = "control.pending"
    CONTROL_SHADOWED = "control.shadowed"
    CONTROL_APPLIED = "control.applied"
    CONTROL_FAILED = "control.failed"
    CONTROL_UNKNOWN = "control.unknown"
    RECONCILIATION_OPENED = "reconciliation.opened"
    RECONCILIATION_RESOLVED = "reconciliation.resolved"
    LEARNING_LABEL = "learning.label"
    LEARNING_CHECKPOINT = "learning.checkpoint"
    LEARNING_PROMOTION = "learning.promotion"
    LEARNING_ROLLBACK = "learning.rollback"
    LEARNING_RETIREMENT = "learning.retirement"
    LEARNING_REINSTATEMENT = "learning.reinstatement"
    LEARNING_AUDIT_LABEL = "learning.audit_label"
    DEMO_SCENARIO_STARTED = "demo.scenario_started"
    DEMO_SCENARIO_PAUSED = "demo.scenario_paused"
    DEMO_SCENARIO_RESUMED = "demo.scenario_resumed"
    DEMO_SCENARIO_RESET = "demo.scenario_reset"
    DEMO_SCENARIO_COMPLETED = "demo.scenario_completed"
    DEMO_SCENARIO_FAILED = "demo.scenario_failed"
    MAINTENANCE_RETENTION = "maintenance.retention"
    MAINTENANCE_AUDIT_ANCHOR = "maintenance.audit_anchor"
    MAINTENANCE_PROJECTION_SWAP = "maintenance.projection_swap"
    MAINTENANCE_BACKUP_RESTORE = "maintenance.backup_restore"
    MAINTENANCE_RUNBOOK_DRILL = "maintenance.runbook_drill"


# ---------------------------------------------------------------------------
# Canonical helpers and validation
# ---------------------------------------------------------------------------


def _decimal(value: object, *, name: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a decimal string") from exc
    if not parsed.is_finite():
        raise ValueError(f"{name} must be finite")
    return parsed


def _quantized(value: object, *, name: str, places: int = 6) -> Decimal:
    quantum = Decimal(1).scaleb(-places)
    return _decimal(value, name=name).quantize(quantum, rounding=ROUND_HALF_EVEN)


def _probability(value: object, *, name: str) -> Decimal:
    parsed = _quantized(value, name=name)
    if parsed < ZERO or parsed > ONE:
        raise ValueError(f"{name} must be in [0, 1]")
    return parsed


def _int(value: object, *, name: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return value


def _text(value: object, *, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _hex64(value: str, *, name: str) -> str:
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError(f"{name} must be 64 lowercase hex characters")
    return value


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        raise ValueError("floats cannot appear in canonical triage records")
    if isinstance(value, Decimal):
        return f"{value:f}"
    if isinstance(value, datetime):
        return format_utc(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    raise ValueError(f"unsupported canonical value: {type(value).__name__}")


def canonical_hash(value: Any) -> str:
    """SHA-256 over RFC 8785 canonical JSON."""
    return hashlib.sha256(rfc8785.dumps(_jsonable(value))).hexdigest()


# ---------------------------------------------------------------------------
# Case transition matrix
# ---------------------------------------------------------------------------

ALLOWED_TRANSITIONS: Mapping[CaseStatus, frozenset[CaseStatus]] = {
    CaseStatus.OPEN: frozenset({CaseStatus.TRIAGED, CaseStatus.SUPERSEDED}),
    CaseStatus.TRIAGED: frozenset(
        {
            CaseStatus.AWAITING_APPROVAL,
            CaseStatus.ACTIONED,
            CaseStatus.EXPIRED,
            CaseStatus.SUPERSEDED,
        }
    ),
    CaseStatus.AWAITING_APPROVAL: frozenset(
        {
            CaseStatus.ACTIONED,
            CaseStatus.CLOSED_REJECTED,
            CaseStatus.EXPIRED,
            CaseStatus.SUPERSEDED,
        }
    ),
    CaseStatus.ACTIONED: frozenset({CaseStatus.CLOSED_CONFIRMED, CaseStatus.CLOSED_REJECTED}),
    CaseStatus.CLOSED_CONFIRMED: frozenset(),
    CaseStatus.CLOSED_REJECTED: frozenset(),
    CaseStatus.SUPERSEDED: frozenset(),
    CaseStatus.EXPIRED: frozenset(),
}

OPEN_CASE_STATUSES = frozenset(
    {
        CaseStatus.OPEN,
        CaseStatus.TRIAGED,
        CaseStatus.AWAITING_APPROVAL,
        CaseStatus.ACTIONED,
    }
)


def assert_case_transition(current: CaseStatus | str, target: CaseStatus | str) -> None:
    current_status = CaseStatus(str(current))
    target_status = CaseStatus(str(target))
    if target_status not in ALLOWED_TRANSITIONS[current_status]:
        raise ValueError(f"invalid case transition: {current_status} -> {target_status}")


def is_open_status(value: CaseStatus | str) -> bool:
    return CaseStatus(str(value)) in OPEN_CASE_STATUSES


# ---------------------------------------------------------------------------
# Configuration values
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Shift:
    shift_id: str
    start: time
    end: time


@dataclass(frozen=True, slots=True)
class ShiftWindow:
    shift_key: str
    shift_id: str
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        ensure_utc(self.start)
        ensure_utc(self.end)
        if self.end <= self.start:
            raise ValueError("shift end must be after start")


@dataclass(frozen=True, slots=True)
class TriagePolicy:
    version: str
    policy_version: str
    timezone: str
    allowed_lateness: timedelta
    shifts: tuple[Shift, ...]
    controller_minutes: int
    supervisor_minutes: int
    qa_minutes: int
    alert_cap: int
    audit_reserve_share: Decimal
    approval_minutes_l3: int
    approval_minutes_l4: int
    aging_rate_cents_per_hour: int
    aging_cap_hours: int
    fairness_share: Decimal
    fairness_age_hours: int
    cooldown_confirmed_minutes: int
    cooldown_rejected_minutes: int
    approval_ttl_minutes: int
    approval_sla_l3_minutes: int
    approval_sla_l4_minutes: int
    escalation_role: str
    plan_expiry_minutes: int
    config_hash: str = ""

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> TriagePolicy:
        if str(raw.get("version")) != "triage.v1":
            raise ValueError("unsupported triage policy version")
        shifts = []
        for item in raw.get("shifts", []):
            start = time.fromisoformat(str(item["start"]))
            end = time.fromisoformat(str(item["end"]))
            shift_id = str(item["id"])
            if not shift_id:
                raise ValueError("shift id must be non-empty")
            shifts.append(Shift(shift_id, start, end))
        if not shifts:
            raise ValueError("at least one shift is required")
        budgets = dict(raw["budgets"])
        aging = dict(raw["aging"])
        cooldown = dict(raw["cooldown"])
        approval = dict(raw["approval"])
        plan = dict(raw["plan"])
        policy = cls(
            version=str(raw["version"]),
            policy_version=str(raw["policy_version"]),
            timezone=str(raw["timezone"]),
            allowed_lateness=timedelta(minutes=int(raw["allowed_lateness_minutes"])),
            shifts=tuple(shifts),
            controller_minutes=int(budgets["controller_minutes"]),
            supervisor_minutes=int(budgets["supervisor_minutes"]),
            qa_minutes=int(budgets["qa_minutes"]),
            alert_cap=int(budgets["alert_cap"]),
            audit_reserve_share=_probability(
                budgets["audit_reserve_share"], name="audit_reserve_share"
            ),
            approval_minutes_l3=int(budgets["approval_minutes_l3"]),
            approval_minutes_l4=int(budgets["approval_minutes_l4"]),
            aging_rate_cents_per_hour=int(aging["rate_cents_per_hour"]),
            aging_cap_hours=int(aging["cap_hours"]),
            fairness_share=_probability(aging["fairness_share"], name="fairness_share"),
            fairness_age_hours=int(aging["fairness_age_hours"]),
            cooldown_confirmed_minutes=int(cooldown["confirmed_minutes"]),
            cooldown_rejected_minutes=int(cooldown["rejected_minutes"]),
            approval_ttl_minutes=int(approval["ttl_minutes"]),
            approval_sla_l3_minutes=int(approval["sla_minutes_l3"]),
            approval_sla_l4_minutes=int(approval["sla_minutes_l4"]),
            escalation_role=str(approval["escalation_role"]),
            plan_expiry_minutes=int(plan["expiry_minutes"]),
        )
        return policy

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "policy_version": self.policy_version,
            "timezone": self.timezone,
            "allowed_lateness_minutes": int(self.allowed_lateness.total_seconds() // 60),
            "shifts": [
                {
                    "id": shift.shift_id,
                    "start": shift.start.isoformat(),
                    "end": shift.end.isoformat(),
                }
                for shift in self.shifts
            ],
            "budgets": {
                "controller_minutes": self.controller_minutes,
                "supervisor_minutes": self.supervisor_minutes,
                "qa_minutes": self.qa_minutes,
                "alert_cap": self.alert_cap,
                "audit_reserve_share": f"{self.audit_reserve_share:f}",
                "approval_minutes_l3": self.approval_minutes_l3,
                "approval_minutes_l4": self.approval_minutes_l4,
            },
            "aging": {
                "rate_cents_per_hour": self.aging_rate_cents_per_hour,
                "cap_hours": self.aging_cap_hours,
                "fairness_share": f"{self.fairness_share:f}",
                "fairness_age_hours": self.fairness_age_hours,
            },
            "cooldown": {
                "confirmed_minutes": self.cooldown_confirmed_minutes,
                "rejected_minutes": self.cooldown_rejected_minutes,
            },
            "approval": {
                "ttl_minutes": self.approval_ttl_minutes,
                "sla_minutes_l3": self.approval_sla_l3_minutes,
                "sla_minutes_l4": self.approval_sla_l4_minutes,
                "escalation_role": self.escalation_role,
            },
            "plan": {"expiry_minutes": self.plan_expiry_minutes},
        }

    def shift_for(self, at: datetime) -> ShiftWindow:
        ensure_utc(at)
        zone = ZoneInfo(self.timezone)
        local = at.astimezone(zone)
        minutes = local.hour * 60 + local.minute
        for shift in self.shifts:
            start = shift.start.hour * 60 + shift.start.minute
            end = shift.end.hour * 60 + shift.end.minute
            if start < end:
                if start <= minutes < end:
                    start_dt = datetime.combine(local.date(), shift.start, tzinfo=zone)
                    end_dt = datetime.combine(local.date(), shift.end, tzinfo=zone)
                    return ShiftWindow(
                        f"{local.date().isoformat()}|{shift.shift_id}",
                        shift.shift_id,
                        start_dt.astimezone(UTC),
                        end_dt.astimezone(UTC),
                    )
            else:
                if minutes >= start:
                    start_dt = datetime.combine(local.date(), shift.start, tzinfo=zone)
                    end_dt = datetime.combine(
                        local.date() + timedelta(days=1), shift.end, tzinfo=zone
                    )
                    return ShiftWindow(
                        f"{local.date().isoformat()}|{shift.shift_id}",
                        shift.shift_id,
                        start_dt.astimezone(UTC),
                        end_dt.astimezone(UTC),
                    )
                if minutes < end:
                    start_dt = datetime.combine(
                        local.date() - timedelta(days=1), shift.start, tzinfo=zone
                    )
                    end_dt = datetime.combine(local.date(), shift.end, tzinfo=zone)
                    return ShiftWindow(
                        f"{(local.date() - timedelta(days=1)).isoformat()}|{shift.shift_id}",
                        shift.shift_id,
                        start_dt.astimezone(UTC),
                        end_dt.astimezone(UTC),
                    )
        raise ValueError("no shift covers the supplied time")

    def barrier_for(self, window: ShiftWindow) -> datetime:
        return window.end + self.allowed_lateness

    def _window_for_date(self, shift: Shift, day: date) -> ShiftWindow:
        zone = ZoneInfo(self.timezone)
        start_dt = datetime.combine(day, shift.start, tzinfo=zone)
        end_day = day if shift.start < shift.end else day + timedelta(days=1)
        end_dt = datetime.combine(end_day, shift.end, tzinfo=zone)
        return ShiftWindow(
            f"{day.isoformat()}|{shift.shift_id}",
            shift.shift_id,
            start_dt.astimezone(UTC),
            end_dt.astimezone(UTC),
        )

    def planning_shift(self, at: datetime) -> ShiftWindow:
        """Return the most recent shift whose planning barrier has passed.

        A plan is emitted at the shift's barrier (shift end plus allowed lateness). At that
        instant the wall clock may already be inside the next shift, so selecting the
        containing shift would be wrong.
        """
        ensure_utc(at)
        local = at.astimezone(ZoneInfo(self.timezone))
        candidates: list[ShiftWindow] = []
        for offset in (-2, -1, 0, 1):
            day = local.date() + timedelta(days=offset)
            for shift in self.shifts:
                window = self._window_for_date(shift, day)
                if self.barrier_for(window) <= at:
                    candidates.append(window)
        if not candidates:
            raise ValueError("no shift barrier has passed")
        return max(candidates, key=lambda window: (self.barrier_for(window), window.start))

    def approval_sla(self, level: ActionLevel) -> timedelta:
        minutes = (
            self.approval_sla_l3_minutes
            if level is ActionLevel.L3
            else self.approval_sla_l4_minutes
        )
        return timedelta(minutes=minutes)

    def cooldown_for(self, status: CaseStatus) -> timedelta | None:
        if status is CaseStatus.CLOSED_CONFIRMED:
            return timedelta(minutes=self.cooldown_confirmed_minutes)
        if status is CaseStatus.CLOSED_REJECTED:
            return timedelta(minutes=self.cooldown_rejected_minutes)
        return None


@dataclass(frozen=True, slots=True)
class ActionTerms:
    action: TriageAction
    level: ActionLevel | None
    minutes: int
    act_cents: int
    false_cents: int
    effectiveness: Decimal
    stock_write: bool
    approval: str

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.value,
            "level": self.level.value if self.level else None,
            "minutes": self.minutes,
            "act_cents": self.act_cents,
            "false_cents": self.false_cents,
            "effectiveness": f"{self.effectiveness:f}",
            "stock_write": self.stock_write,
            "approval": self.approval,
        }


_ACTION_LEVELS: Mapping[TriageAction, ActionLevel | None] = {
    TriageAction.L1_OBSERVE: None,
    TriageAction.L2_COUNT: None,
    TriageAction.L3_QUARANTINE: ActionLevel.L3,
    TriageAction.L4_FREEZE: ActionLevel.L4,
}

_ACTION_TRIAGE_LEVELS: Mapping[TriageAction, TriageLevel] = {
    TriageAction.L1_OBSERVE: TriageLevel.L1,
    TriageAction.L2_COUNT: TriageLevel.L2,
    TriageAction.L3_QUARANTINE: TriageLevel.L3,
    TriageAction.L4_FREEZE: TriageLevel.L4,
}

_ACTION_TYPES: Mapping[TriageAction, ActionType | None] = {
    TriageAction.L1_OBSERVE: None,
    TriageAction.L2_COUNT: None,
    TriageAction.L3_QUARANTINE: ActionType.QUARANTINE,
    TriageAction.L4_FREEZE: ActionType.FREEZE,
}


def level_for_action(action: TriageAction) -> ActionLevel | None:
    return _ACTION_LEVELS[action]


def triage_level_for_action(action: TriageAction) -> TriageLevel:
    return _ACTION_TRIAGE_LEVELS[action]


def event_action_type(action: TriageAction) -> ActionType | None:
    return _ACTION_TYPES[action]


@dataclass(frozen=True, slots=True)
class CostPolicy:
    version: str
    policy_version: str
    coefficients: tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]
    miss_default_cents: int
    false_alarm_cents: int
    actions: Mapping[TriageAction, ActionTerms]
    cold_chain_min_level: TriageLevel
    negative_available_min_level: TriageLevel
    provisional_max_level: TriageLevel
    probability_places: int
    benefit_places: int
    near_tie_cents: int
    config_hash: str = ""

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> CostPolicy:
        if str(raw.get("version")) != "costs.v1":
            raise ValueError("unsupported cost policy version")
        severity = dict(raw["severity"])
        coefficients = (
            _decimal(severity["beta0"], name="beta0"),
            _decimal(severity["beta_c"], name="beta_c"),
            _decimal(severity["beta_value"], name="beta_value"),
            _decimal(severity["beta_perishability"], name="beta_perishability"),
            _decimal(severity["beta_criticality"], name="beta_criticality"),
            _decimal(severity["beta_score"], name="beta_score"),
        )
        actions: dict[TriageAction, ActionTerms] = {}
        for name, values in dict(raw["actions"]).items():
            action = TriageAction(str(name))
            items = dict(values)
            level = level_for_action(action)
            if level is not None and str(items.get("approval")) != level.value:
                raise ValueError(f"action {action} approval must be {level.value}")
            actions[action] = ActionTerms(
                action=action,
                level=level,
                minutes=int(items["minutes"]),
                act_cents=int(items["act_cents"]),
                false_cents=int(items["false_cents"]),
                effectiveness=_probability(items["effectiveness"], name="effectiveness"),
                stock_write=bool(items["stock_write"]),
                approval=str(items["approval"]),
            )
        for action in TriageAction:
            if action not in actions:
                raise ValueError(f"missing action terms for {action}")
        guardrails = dict(raw["guardrails"])
        quant = dict(raw["quantization"])
        policy = cls(
            version=str(raw["version"]),
            policy_version=str(raw["policy_version"]),
            coefficients=coefficients,
            miss_default_cents=int(raw["costs"]["miss_default_cents"]),
            false_alarm_cents=int(raw["costs"]["false_alarm_cents"]),
            actions=actions,
            cold_chain_min_level=TriageLevel(str(guardrails["cold_chain_min_level"])),
            negative_available_min_level=TriageLevel(
                str(guardrails["negative_available_min_level"])
            ),
            provisional_max_level=TriageLevel(str(guardrails["provisional_max_level"])),
            probability_places=int(quant["probability_places"]),
            benefit_places=int(quant["benefit_places"]),
            near_tie_cents=int(quant["near_tie_cents"]),
        )
        return policy

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "policy_version": self.policy_version,
            "severity": [f"{value:f}" for value in self.coefficients],
            "costs": {
                "miss_default_cents": self.miss_default_cents,
                "false_alarm_cents": self.false_alarm_cents,
            },
            "actions": {
                action.value: terms.canonical_dict()
                for action, terms in sorted(self.actions.items(), key=lambda item: item[0].value)
            },
            "guardrails": {
                "cold_chain_min_level": self.cold_chain_min_level.value,
                "negative_available_min_level": self.negative_available_min_level.value,
                "provisional_max_level": self.provisional_max_level.value,
            },
            "quantization": {
                "probability_places": self.probability_places,
                "benefit_places": self.benefit_places,
                "near_tie_cents": self.near_tie_cents,
            },
        }


@dataclass(frozen=True, slots=True)
class ControlPolicy:
    version: str
    policy_version: str
    mode: ExecutionMode
    max_attempts: int
    retry_backoff_seconds: int
    reconciliation_required_on_unknown: bool
    config_hash: str = ""

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> ControlPolicy:
        if str(raw.get("version")) != "control.v1":
            raise ValueError("unsupported control policy version")
        return cls(
            version=str(raw["version"]),
            policy_version=str(raw["policy_version"]),
            mode=ExecutionMode(str(raw["mode"])),
            max_attempts=int(raw["max_attempts"]),
            retry_backoff_seconds=int(raw["retry_backoff_seconds"]),
            reconciliation_required_on_unknown=bool(raw["reconciliation_required_on_unknown"]),
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "policy_version": self.policy_version,
            "mode": self.mode.value,
            "max_attempts": self.max_attempts,
            "retry_backoff_seconds": self.retry_backoff_seconds,
            "reconciliation_required_on_unknown": self.reconciliation_required_on_unknown,
        }


@dataclass(frozen=True, slots=True)
class ValuationPolicy:
    version: str
    default_unit_cost_cents: int
    by_family: Mapping[str, int]
    by_gtin: Mapping[str, int]
    config_hash: str = ""

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> ValuationPolicy:
        if str(raw.get("version")) != "valuation.v1":
            raise ValueError("unsupported valuation policy version")
        return cls(
            version=str(raw["version"]),
            default_unit_cost_cents=int(raw["default_unit_cost_cents"]),
            by_family={
                str(key): int(value) for key, value in dict(raw.get("by_family", {})).items()
            },
            by_gtin={str(key): int(value) for key, value in dict(raw.get("by_gtin", {})).items()},
        )

    def unit_cost_cents(self, *, gtin: str, family: str | None) -> int:
        if gtin in self.by_gtin:
            return self.by_gtin[gtin]
        if family and family in self.by_family:
            return self.by_family[family]
        return self.default_unit_cost_cents

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "default_unit_cost_cents": self.default_unit_cost_cents,
            "by_family": dict(sorted(self.by_family.items())),
            "by_gtin": dict(sorted(self.by_gtin.items())),
        }

    def value_at_risk_cents(self, *, gtin: str, family: str | None, qty: Decimal | None) -> int:
        quantity = max(Decimal("1"), qty or Decimal("1"))
        unit = Decimal(self.unit_cost_cents(gtin=gtin, family=family))
        return int((quantity * unit).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


# ---------------------------------------------------------------------------
# Policy decision
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TriageInput:
    probability: Decimal
    value_at_risk_cents: int
    perishability: Decimal
    zone_criticality: Decimal
    robust_score: Decimal
    provisional: bool = False
    cold_chain: bool = False
    negative_available: bool = False


@dataclass(frozen=True, slots=True)
class ActionBenefit:
    action: TriageAction
    level: ActionLevel | None
    minutes: int
    benefit_cents: int
    expected_cost_cents: int
    effectiveness: Decimal

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.value,
            "level": self.level.value if self.level else None,
            "minutes": self.minutes,
            "benefit_cents": self.benefit_cents,
            "expected_cost_cents": self.expected_cost_cents,
            "effectiveness": f"{self.effectiveness:f}",
        }


@dataclass(frozen=True, slots=True)
class TriageDecision:
    chosen: ActionBenefit | None
    severity: Decimal
    probability: Decimal
    value_at_risk_cents: int
    cost_none_cents: int
    near_tie: bool
    guardrail: bool
    reason: TriageReason
    alternatives: tuple[ActionBenefit, ...]

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "chosen": self.chosen.canonical_dict() if self.chosen else None,
            "severity": f"{self.severity:f}",
            "probability": f"{self.probability:f}",
            "value_at_risk_cents": self.value_at_risk_cents,
            "cost_none_cents": self.cost_none_cents,
            "near_tie": self.near_tie,
            "guardrail": self.guardrail,
            "reason": self.reason.value,
            "alternatives": [item.canonical_dict() for item in self.alternatives],
        }


def severity_for(inputs: TriageInput, policy: CostPolicy) -> Decimal:
    b0, bc, bv, bp, bk, bz = policy.coefficients
    with localcontext() as context:
        context.prec = 28
        log_value = (ONE + Decimal(inputs.value_at_risk_cents)).ln()
        value = (
            b0
            + bc * inputs.probability
            + bv * log_value
            + bp * inputs.perishability
            + bk * inputs.zone_criticality
            + bz * inputs.robust_score
        )
    return value.quantize(SCALE, rounding=ROUND_HALF_EVEN)


def _benefit(*, probability: Decimal, miss_cents: int, terms: ActionTerms) -> tuple[int, int]:
    with localcontext() as context:
        context.prec = 28
        cost_none = (probability * Decimal(miss_cents)).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
        cost_action = (
            Decimal(terms.act_cents)
            + (ONE - probability) * Decimal(terms.false_cents)
            + probability * (ONE - terms.effectiveness) * Decimal(miss_cents)
        ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
    return int(cost_none), int(cost_action)


def _guardrail_minimum(inputs: TriageInput, policy: CostPolicy) -> TriageLevel | None:
    minimum: TriageLevel | None = None
    if inputs.cold_chain:
        minimum = policy.cold_chain_min_level
    if inputs.negative_available:
        candidate = policy.negative_available_min_level
        minimum = candidate if minimum is None else max(minimum, candidate, key=_level_rank)
    if inputs.provisional:
        maximum = policy.provisional_max_level
        if minimum is not None and _level_rank(minimum) > _level_rank(maximum):
            minimum = maximum
    return minimum


def _level_rank(level: TriageLevel) -> int:
    return {
        TriageLevel.L1: 1,
        TriageLevel.L2: 2,
        TriageLevel.L3: 3,
        TriageLevel.L4: 4,
    }[level]


def decide_action(inputs: TriageInput, policy: CostPolicy) -> TriageDecision:
    probability = _probability(inputs.probability, name="probability")
    severity = severity_for(inputs, policy)
    minimum = _guardrail_minimum(inputs, policy)
    cost_none_cents = int(
        (probability * Decimal(policy.miss_default_cents)).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
    )
    alternatives: list[ActionBenefit] = []
    for action, terms in sorted(policy.actions.items(), key=lambda item: item[0].value):
        action_level = triage_level_for_action(action)
        if minimum is not None and _level_rank(action_level) < _level_rank(minimum):
            continue
        if inputs.provisional and _level_rank(action_level) > _level_rank(
            policy.provisional_max_level
        ):
            continue
        _, cost_action = _benefit(
            probability=probability,
            miss_cents=policy.miss_default_cents,
            terms=terms,
        )
        alternatives.append(
            ActionBenefit(
                action=action,
                level=terms.level,
                minutes=terms.minutes,
                benefit_cents=cost_none_cents - cost_action,
                expected_cost_cents=cost_action,
                effectiveness=terms.effectiveness,
            )
        )
    if not alternatives:
        return TriageDecision(
            chosen=None,
            severity=severity,
            probability=probability,
            value_at_risk_cents=inputs.value_at_risk_cents,
            cost_none_cents=cost_none_cents,
            near_tie=False,
            guardrail=minimum is not None,
            reason=TriageReason.POLICY,
            alternatives=(),
        )
    ordered = sorted(
        alternatives,
        key=lambda item: (
            -item.benefit_cents,
            _level_rank(triage_level_for_action(item.action)),
            item.action.value,
        ),
    )
    chosen = ordered[0]
    near_tie = any(
        abs(item.benefit_cents - chosen.benefit_cents) <= policy.near_tie_cents
        and item.action is not chosen.action
        for item in ordered[1:]
    )
    guardrail = minimum is not None and triage_level_for_action(chosen.action) is minimum
    if chosen.benefit_cents <= 0 and minimum is None:
        return TriageDecision(
            chosen=None,
            severity=severity,
            probability=probability,
            value_at_risk_cents=inputs.value_at_risk_cents,
            cost_none_cents=cost_none_cents,
            near_tie=near_tie,
            guardrail=False,
            reason=TriageReason.NO_ACTION,
            alternatives=tuple(alternatives),
        )
    return TriageDecision(
        chosen=chosen,
        severity=severity,
        probability=probability,
        value_at_risk_cents=inputs.value_at_risk_cents,
        cost_none_cents=cost_none_cents,
        near_tie=near_tie,
        guardrail=guardrail,
        reason=TriageReason.GUARDRAIL if guardrail else TriageReason.RANKED,
        alternatives=tuple(alternatives),
    )


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PlanItem:
    case_id: UUID
    disposition: PlanDisposition
    rank: int
    priority: Decimal
    benefit_cents: int
    adjusted_benefit_cents: int
    minutes: int
    action: TriageAction
    reason: TriageReason
    severity: Decimal
    probability: Decimal
    value_at_risk_cents: int
    cost_none_cents: int
    cost_action_cents: int
    expires_at: datetime
    near_tie: bool = False
    capacity_overrun: bool = False
    alternatives: tuple[ActionBenefit, ...] = ()
    memory_hits: int = 0
    severity_uplift: Decimal = ZERO
    prefill_action: TriageAction | None = None
    prefill_level: TriageLevel | None = None

    def __post_init__(self) -> None:
        if self.rank < 0:
            raise ValueError("rank must be non-negative")
        if self.minutes < 0:
            raise ValueError("minutes must be non-negative")
        if self.priority < ZERO:
            raise ValueError("priority must be non-negative")
        if self.memory_hits < 0:
            raise ValueError("memory_hits must be non-negative")
        if self.severity_uplift < ZERO:
            raise ValueError("severity_uplift must be non-negative")
        ensure_utc(self.expires_at)

    def canonical_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "case_id": str(self.case_id),
            "disposition": self.disposition.value,
            "rank": self.rank,
            "priority": f"{self.priority:f}",
            "benefit_cents": self.benefit_cents,
            "adjusted_benefit_cents": self.adjusted_benefit_cents,
            "minutes": self.minutes,
            "action": self.action.value,
            "reason": self.reason.value,
            "severity": f"{self.severity:f}",
            "probability": f"{self.probability:f}",
            "value_at_risk_cents": self.value_at_risk_cents,
            "cost_none_cents": self.cost_none_cents,
            "cost_action_cents": self.cost_action_cents,
            "expires_at": format_utc(self.expires_at),
            "near_tie": self.near_tie,
            "capacity_overrun": self.capacity_overrun,
            "alternatives": [item.canonical_dict() for item in self.alternatives],
        }
        # Memory fields are omitted when absent so every frozen Phase 5 plan hash is
        # byte-for-byte unchanged.
        if self.memory_hits or self.severity_uplift or self.prefill_action is not None:
            body["memory"] = {
                "hits": self.memory_hits,
                "severity_uplift": f"{self.severity_uplift:f}",
                "prefill_action": self.prefill_action.value if self.prefill_action else None,
                "prefill_level": self.prefill_level.value if self.prefill_level else None,
            }
        return body


@dataclass(frozen=True, slots=True)
class TriagePlan:
    plan_id: UUID
    run_id: str
    shift_key: str
    shift_start: datetime
    shift_end: datetime
    revision: int
    previous_plan_id: UUID | None
    policy_version: str
    policy_hash: str
    capacity: Mapping[str, int]
    items: tuple[PlanItem, ...]
    created_at: datetime

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        if self.revision < 1:
            raise ValueError("plan revision must be >= 1")
        _hex64(self.policy_hash, name="policy_hash")
        ensure_utc(self.shift_start)
        ensure_utc(self.shift_end)
        ensure_utc(self.created_at)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "triage_plan",
            "plan_id": str(self.plan_id),
            "run_id": self.run_id,
            "shift_key": self.shift_key,
            "revision": self.revision,
            "previous_plan_id": str(self.previous_plan_id) if self.previous_plan_id else None,
            "policy_version": self.policy_version,
            "policy_hash": self.policy_hash,
            "capacity": dict(self.capacity),
            "items": [
                item.canonical_dict()
                for item in sorted(self.items, key=lambda item: str(item.case_id))
            ],
        }

    def plan_hash(self) -> str:
        return canonical_hash(self.canonical_dict())


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    approval_id: UUID
    run_id: str
    case_id: UUID
    plan_id: UUID
    action: TriageAction
    action_level: ActionLevel
    action_type: ActionType
    target_hash: str
    parameters_hash: str
    policy_version: str
    requested_by_ref: str
    approved_by_ref: str
    approved_by_role: str
    expires_at: datetime
    created_at: datetime

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _hex64(self.target_hash, name="target_hash")
        _hex64(self.parameters_hash, name="parameters_hash")
        ensure_utc(self.expires_at)
        ensure_utc(self.created_at)
        if self.expires_at <= self.created_at:
            raise ValueError("approval expires_at must be after created_at")
        if self.requested_by_ref == self.approved_by_ref:
            raise ValueError("requester cannot approve their own action")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "approval",
            "approval_id": str(self.approval_id),
            "run_id": self.run_id,
            "case_id": str(self.case_id),
            "plan_id": str(self.plan_id),
            "action": self.action.value,
            "action_level": self.action_level.value,
            "action_type": self.action_type.value,
            "target_hash": self.target_hash,
            "parameters_hash": self.parameters_hash,
            "policy_version": self.policy_version,
            "approved_by_role": self.approved_by_role,
        }


@dataclass(frozen=True, slots=True)
class ControlCommandRecord:
    command_id: UUID
    run_id: str
    case_id: UUID
    plan_id: UUID
    approval_id: UUID
    idempotency_key: str
    mode: ExecutionMode
    action: TriageAction
    action_level: ActionLevel
    action_type: ActionType
    target_hash: str
    parameters_hash: str
    payload: Mapping[str, Any]
    state: ControlState
    attempts: int
    external_ref: str | None
    error_code: str | None
    created_at: datetime
    reserved_at: datetime | None = None
    applied_at: datetime | None = None
    reconciled_at: datetime | None = None

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _hex64(self.target_hash, name="target_hash")
        _hex64(self.parameters_hash, name="parameters_hash")
        if not self.idempotency_key:
            raise ValueError("idempotency_key must be non-empty")
        if self.attempts < 0:
            raise ValueError("attempts must be non-negative")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "control_command",
            "command_id": str(self.command_id),
            "run_id": self.run_id,
            "case_id": str(self.case_id),
            "plan_id": str(self.plan_id),
            "approval_id": str(self.approval_id),
            "idempotency_key": self.idempotency_key,
            "mode": self.mode.value,
            "action": self.action.value,
            "action_level": self.action_level.value,
            "action_type": self.action_type.value,
            "target_hash": self.target_hash,
            "parameters_hash": self.parameters_hash,
            "payload": _jsonable(self.payload),
            "state": self.state.value,
            "attempts": self.attempts,
            "error_code": self.error_code,
        }


@dataclass(frozen=True, slots=True)
class CaseOutcomeRecord:
    outcome_id: UUID
    run_id: str
    case_id: UUID
    outcome: OutcomeKind
    reason_code: OutcomeReason | None
    source: OutcomeSource
    recorded_at: datetime
    approval_id: UUID | None = None
    task_id: UUID | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source, OutcomeSource):
            raise ValueError("outcome source must be human or sim_operator")
        ensure_utc(self.recorded_at)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "case_outcome",
            "outcome_id": str(self.outcome_id),
            "run_id": self.run_id,
            "case_id": str(self.case_id),
            "outcome": self.outcome.value,
            "reason_code": self.reason_code.value if self.reason_code else None,
            "source": self.source.value,
            "approval_id": str(self.approval_id) if self.approval_id else None,
            "task_id": str(self.task_id) if self.task_id else None,
        }


@dataclass(frozen=True, slots=True)
class ActionTask:
    task_id: UUID
    run_id: str
    case_id: UUID
    plan_id: UUID
    action: TriageAction
    assigned_role: str
    status: TaskStatus
    due_at: datetime
    created_at: datetime
    outcome_id: UUID | None = None

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "action_task",
            "task_id": str(self.task_id),
            "run_id": self.run_id,
            "case_id": str(self.case_id),
            "plan_id": str(self.plan_id),
            "action": self.action.value,
            "assigned_role": self.assigned_role,
            "status": self.status.value,
            "due_at": format_utc(self.due_at),
            "outcome_id": str(self.outcome_id) if self.outcome_id else None,
        }


@dataclass(frozen=True, slots=True)
class SuppressionRecord:
    suppression_id: UUID
    run_id: str
    case_key: str
    reason: TriageReason
    starts_at: datetime
    expires_at: datetime
    case_id: UUID | None = None
    alarm_id: UUID | None = None
    released_at: datetime | None = None

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "suppression",
            "suppression_id": str(self.suppression_id),
            "run_id": self.run_id,
            "case_key": self.case_key,
            "reason": self.reason.value,
            "starts_at": format_utc(self.starts_at),
            "expires_at": format_utc(self.expires_at),
            "case_id": str(self.case_id) if self.case_id else None,
            "alarm_id": str(self.alarm_id) if self.alarm_id else None,
            "released_at": format_utc(self.released_at) if self.released_at else None,
        }


@dataclass(frozen=True, slots=True)
class ReconciliationRecord:
    reconciliation_id: UUID
    run_id: str
    case_id: UUID
    command_id: UUID
    reason_code: str
    status: ReconciliationState
    opened_at: datetime
    resolution_code: str | None = None
    resolved_at: datetime | None = None

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "reconciliation",
            "reconciliation_id": str(self.reconciliation_id),
            "run_id": self.run_id,
            "case_id": str(self.case_id),
            "command_id": str(self.command_id),
            "reason_code": self.reason_code,
            "status": self.status.value,
            "resolution_code": self.resolution_code,
        }


@dataclass(frozen=True, slots=True)
class CaseLink:
    link_id: UUID
    run_id: str
    parent_case_id: UUID
    child_case_id: UUID
    relation: LinkRelation
    created_at: datetime

    def __post_init__(self) -> None:
        if self.parent_case_id == self.child_case_id:
            raise ValueError("a case cannot link to itself")


@dataclass(frozen=True, slots=True)
class CaseDecisionRecord:
    decision_id: UUID
    run_id: str
    case_id: UUID
    idempotency_key: str
    request_hash: str
    decision: str
    approval_id: UUID | None
    command_id: UUID | None
    created_at: datetime

    def __post_init__(self) -> None:
        if not self.idempotency_key:
            raise ValueError("idempotency_key must be non-empty")
        if self.decision not in {"approve", "reject", "outcome"}:
            raise ValueError("unsupported decision kind")


@dataclass(frozen=True, slots=True)
class AuditEntry:
    seq: int
    run_id: str
    event_type: AuditEventType
    actor_role: str
    payload: Mapping[str, Any]
    prev_hash: str
    entry_hash: str
    occurred_at: datetime

    def canonical_payload(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "seq": self.seq,
            "event_type": self.event_type.value,
            "actor_role": self.actor_role,
            "payload": _jsonable(self.payload),
            "occurred_at": format_utc(self.occurred_at),
        }


# ---------------------------------------------------------------------------
# Approval/control hash helpers
# ---------------------------------------------------------------------------


def target_hash_for(
    *, run_id: str, action: TriageAction, gtin: str | None, lot_id: str | None, location: str
) -> str:
    if action is TriageAction.L4_FREEZE:
        return canonical_hash({"run_id": run_id, "location": location})
    return canonical_hash(
        {
            "run_id": run_id,
            "gtin": gtin or "",
            "lot_id": lot_id or "",
            "location": location,
        }
    )


def parameters_hash_for(
    *,
    action: TriageAction,
    action_level: ActionLevel,
    policy_version: str,
    qty: Decimal | None = None,
    uom: str | None = None,
    direction: str | None = None,
) -> str:
    action_type = event_action_type(action)
    body: dict[str, Any] = {
        "action": action.value,
        "action_level": action_level.value,
        "action_type": action_type.value if action_type else None,
        "policy_version": policy_version,
    }
    if action is TriageAction.L3_QUARANTINE:
        body["qty"] = f"{qty:f}" if qty is not None else None
        body["uom"] = uom
        body["direction"] = direction
    return canonical_hash(body)


def case_cooldown_until(
    closed_at: datetime, status: CaseStatus, policy: TriagePolicy
) -> datetime | None:
    cooldown = policy.cooldown_for(status)
    return closed_at + cooldown if cooldown else None


__all__ = [
    "ALLOWED_TRANSITIONS",
    "OPEN_CASE_STATUSES",
    "ActionBenefit",
    "ActionTask",
    "ActionTerms",
    "ApprovalRecord",
    "AuditEntry",
    "AuditEventType",
    "CaseCloseReason",
    "CaseDecisionRecord",
    "CaseLink",
    "CaseOutcomeRecord",
    "ControlCommandRecord",
    "ControlPolicy",
    "ControlState",
    "CostPolicy",
    "ExecutionMode",
    "LinkRelation",
    "OutcomeSource",
    "PlanDisposition",
    "PlanItem",
    "ReconciliationRecord",
    "ReconciliationState",
    "Shift",
    "ShiftWindow",
    "SuppressionRecord",
    "TaskStatus",
    "TriageAction",
    "TriageDecision",
    "TriageInput",
    "TriageLevel",
    "TriagePlan",
    "TriagePolicy",
    "TriageReason",
    "ValuationPolicy",
    "assert_case_transition",
    "canonical_hash",
    "case_cooldown_until",
    "decide_action",
    "event_action_type",
    "is_open_status",
    "level_for_action",
    "parameters_hash_for",
    "severity_for",
    "target_hash_for",
    "triage_level_for_action",
]

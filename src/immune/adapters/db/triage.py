"""PostgreSQL Phase 5 triage, approval, control-saga and audit repositories."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from immune.adapters.db.event_store import _EVENT_FIELDS, _event_columns
from immune.application.canonical import audit_entry_hash, canonical_json, event_hash, to_jsonable
from immune.application.ports import AppendResult
from immune.domain.errors import (
    ApprovalAlreadyUsed,
    CaseNotFound,
    IdempotencyConflict,
)
from immune.domain.events import ActionLevel, ActionType, EventPayload, OutcomeKind, OutcomeReason
from immune.domain.ids import SIMULATED_EVENT_NAMESPACE
from immune.domain.triage import (
    ActionTask,
    ApprovalRecord,
    AuditEntry,
    AuditEventType,
    CaseDecisionRecord,
    CaseLink,
    CaseOutcomeRecord,
    ControlCommandRecord,
    ControlState,
    ExecutionMode,
    LinkRelation,
    OutcomeSource,
    PlanDisposition,
    PlanItem,
    ReconciliationRecord,
    ReconciliationState,
    SuppressionRecord,
    TaskStatus,
    TriageAction,
    TriagePlan,
    TriageReason,
    event_action_type,
)

_AUDIT_NAMESPACE = uuid5(SIMULATED_EVENT_NAMESPACE, "audit")


def _as_utc(value: datetime) -> datetime:
    """Normalize a psycopg timestamptz to UTC.

    psycopg renders timestamptz in the session timezone (the user environment is
    Asia/Colombo), so validation must accept the aware value and convert it rather than
    rejecting a non-zero offset.
    """
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _uuid(value: object) -> UUID | None:
    return UUID(str(value)) if value is not None else None


def _decimal(value: object) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None


def _plan_from_row(row: Mapping[Any, Any], items: Sequence[Mapping[Any, Any]]) -> TriagePlan:
    parsed_items = tuple(
        PlanItem(
            case_id=UUID(str(item["case_id"])),
            disposition=PlanDisposition(str(item["disposition"])),
            rank=int(item["rank"]),
            priority=Decimal(str(item["priority"])),
            benefit_cents=int(item["benefit_cents"]),
            adjusted_benefit_cents=int(item["adjusted_benefit_cents"]),
            minutes=int(item["minutes"]),
            action=TriageAction(str(item["action"])),
            reason=TriageReason(str(item["reason"])),
            severity=Decimal(str(item["severity"])),
            probability=Decimal(str(item["probability"])),
            value_at_risk_cents=int(item["value_at_risk_cents"]),
            cost_none_cents=int(item["cost_none_cents"]),
            cost_action_cents=int(item["cost_action_cents"]),
            expires_at=_as_utc(item["expires_at"]),
            near_tie=bool(item["near_tie"]),
            capacity_overrun=bool(item["capacity_overrun"]),
            alternatives=tuple(
                _alternative_from_mapping(entry) for entry in list(item.get("alternatives") or [])
            ),
        )
        for item in items
    )
    return TriagePlan(
        plan_id=UUID(str(row["plan_id"])),
        run_id=str(row["run_id"]),
        shift_key=str(row["shift_key"]),
        shift_start=_as_utc(row["shift_start"]),
        shift_end=_as_utc(row["shift_end"]),
        revision=int(row["revision"]),
        previous_plan_id=_uuid(row["previous_plan_id"]),
        policy_version=str(row["policy_version"]),
        policy_hash=bytes(row["policy_hash"]).hex(),
        capacity=dict(row["capacity"] or {}),
        items=parsed_items,
        created_at=_as_utc(row["created_at"]),
    )


def _alternative_from_mapping(raw: Mapping[str, Any]) -> Any:
    from immune.domain.triage import ActionBenefit

    return ActionBenefit(
        action=TriageAction(str(raw["action"])),
        level=None if raw.get("level") is None else ActionLevel(str(raw["level"])),
        minutes=int(raw["minutes"]),
        benefit_cents=int(raw["benefit_cents"]),
        expected_cost_cents=int(raw["expected_cost_cents"]),
        effectiveness=Decimal(str(raw["effectiveness"])),
    )


def _approval_from_row(row: Mapping[Any, Any]) -> ApprovalRecord:
    action_type = str(row["action_type"])
    action = {
        "quarantine": TriageAction.L3_QUARANTINE,
        "freeze": TriageAction.L4_FREEZE,
        "adjustment": TriageAction.L3_QUARANTINE,
    }.get(action_type, TriageAction.L3_QUARANTINE)
    return ApprovalRecord(
        approval_id=UUID(str(row["approval_id"])),
        run_id=str(row["run_id"]),
        case_id=UUID(str(row["case_id"])),
        plan_id=UUID(str(row["plan_id"])) if row["plan_id"] else UUID(int=0),
        action=action,
        action_level=ActionLevel(str(row["action_level"])),
        action_type=ActionType(action_type),
        target_hash=bytes(row["target_hash"]).hex(),
        parameters_hash=bytes(row["parameters_hash"]).hex(),
        policy_version=str(row["policy_version"]),
        requested_by_ref=str(row["requested_by_ref"]),
        approved_by_ref=str(row["approved_by_ref"]),
        approved_by_role=str(row["approved_by_role"]),
        expires_at=_as_utc(row["expires_at"]),
        created_at=_as_utc(row["created_at"]),
    )


def _command_from_row(row: Mapping[Any, Any]) -> ControlCommandRecord:
    action = TriageAction(str(row.get("action") or "L1_observe"))
    action_type = str(row.get("action_type") or event_action_type(action) or "quarantine")
    return ControlCommandRecord(
        command_id=UUID(str(row["command_id"])),
        run_id=str(row["run_id"]),
        case_id=UUID(str(row["case_id"])) if row.get("case_id") else UUID(int=0),
        plan_id=UUID(str(row["plan_id"])) if row.get("plan_id") else UUID(int=0),
        approval_id=UUID(str(row["approval_id"])),
        idempotency_key=str(row["idempotency_key"]),
        mode=ExecutionMode(str(row.get("mode") or "shadow")),
        action=action,
        action_level=ActionLevel(str(row.get("action_level") or "L3")),
        action_type=ActionType(action_type),
        target_hash=bytes(row["target_hash"]).hex() if row.get("target_hash") else "0" * 64,
        parameters_hash=(
            bytes(row["parameters_hash"]).hex() if row.get("parameters_hash") else "0" * 64
        ),
        payload=dict(row.get("payload") or {}),
        state=ControlState(str(row["status"])),
        attempts=int(row.get("attempts") or 0),
        external_ref=row.get("external_ref"),
        error_code=row.get("error_code"),
        created_at=_as_utc(row["created_at"]),
        reserved_at=_as_utc(row["reserved_at"]) if row.get("reserved_at") else None,
        applied_at=_as_utc(row["applied_at"]) if row.get("applied_at") else None,
        reconciled_at=_as_utc(row["reconciled_at"]) if row.get("reconciled_at") else None,
    )


def _outcome_from_row(row: Mapping[Any, Any]) -> CaseOutcomeRecord:
    return CaseOutcomeRecord(
        outcome_id=UUID(str(row["outcome_id"])),
        run_id=str(row["run_id"]),
        case_id=UUID(str(row["case_id"])),
        outcome=OutcomeKind(str(row["outcome"])),
        reason_code=(OutcomeReason(str(row["reason_code"])) if row.get("reason_code") else None),
        source=OutcomeSource(str(row["source"])),
        recorded_at=_as_utc(row["recorded_at"]),
        approval_id=_uuid(row.get("approval_id")),
        task_id=_uuid(row.get("task_id")),
    )


def _task_from_row(row: Mapping[Any, Any]) -> ActionTask:
    return ActionTask(
        task_id=UUID(str(row["task_id"])),
        run_id=str(row["run_id"]),
        case_id=UUID(str(row["case_id"])),
        plan_id=UUID(str(row["plan_id"])),
        action=TriageAction(str(row["action"])),
        assigned_role=str(row["assigned_role"]),
        status=TaskStatus(str(row["status"])),
        due_at=_as_utc(row["due_at"]),
        created_at=_as_utc(row["created_at"]),
        outcome_id=_uuid(row.get("outcome_id")),
    )


def _suppression_from_row(row: Mapping[Any, Any]) -> SuppressionRecord:
    return SuppressionRecord(
        suppression_id=UUID(str(row["suppression_id"])),
        run_id=str(row["run_id"]),
        case_key=str(row["case_key"]),
        case_id=_uuid(row.get("case_id")),
        alarm_id=_uuid(row.get("alarm_id")),
        reason=TriageReason(str(row["reason"])),
        starts_at=_as_utc(row["starts_at"]),
        expires_at=_as_utc(row["expires_at"]),
        released_at=_as_utc(row["released_at"]) if row.get("released_at") else None,
    )


def _reconciliation_from_row(row: Mapping[Any, Any]) -> ReconciliationRecord:
    return ReconciliationRecord(
        reconciliation_id=UUID(str(row["reconciliation_id"])),
        run_id=str(row["run_id"]),
        case_id=UUID(str(row["case_id"])),
        command_id=UUID(str(row["command_id"])),
        reason_code=str(row["reason_code"]),
        status=ReconciliationState(str(row["status"])),
        opened_at=_as_utc(row["opened_at"]),
        resolution_code=row.get("resolution_code"),
        resolved_at=_as_utc(row["resolved_at"]) if row.get("resolved_at") else None,
    )


def _link_from_row(row: Mapping[Any, Any]) -> CaseLink:
    return CaseLink(
        link_id=UUID(str(row["link_id"])),
        run_id=str(row["run_id"]),
        parent_case_id=UUID(str(row["parent_case_id"])),
        child_case_id=UUID(str(row["child_case_id"])),
        relation=LinkRelation(str(row["relation"])),
        created_at=_as_utc(row["created_at"]),
    )


def _decision_from_row(row: Mapping[Any, Any]) -> CaseDecisionRecord:
    return CaseDecisionRecord(
        decision_id=UUID(str(row["decision_id"])),
        run_id=str(row["run_id"]),
        case_id=UUID(str(row["case_id"])),
        idempotency_key=str(row["idempotency_key"]),
        request_hash=bytes(row["request_hash"]).hex(),
        decision=str(row["decision"]),
        approval_id=_uuid(row.get("approval_id")),
        command_id=_uuid(row.get("command_id")),
        created_at=_as_utc(row["created_at"]),
    )


class PostgresTriageRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def next_event_seq(self, run_id: str, source_id: str) -> int:
        with self._engine.begin() as connection:
            value: int = int(
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.event_sequence (run_id, source_id, last_seq)
                        VALUES (:run_id, :source_id, 0)
                        ON CONFLICT (run_id, source_id)
                        DO UPDATE SET last_seq = triage.event_sequence.last_seq + 1
                        RETURNING last_seq
                        """
                    ),
                    {"run_id": run_id, "source_id": source_id},
                ).scalar_one()
            )
        return value

    def save_plan(self, plan: TriagePlan) -> TriagePlan:
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.plan (
                            plan_id, run_id, shift_key, shift_start, shift_end,
                            revision, previous_plan_id, policy_version, policy_hash,
                            capacity, created_at
                        ) VALUES (
                            :plan_id, :run_id, :shift_key, :shift_start, :shift_end,
                            :revision, :previous_plan_id, :policy_version, :policy_hash,
                            CAST(:capacity AS jsonb), :created_at
                        )
                        """
                    ),
                    {
                        "plan_id": plan.plan_id,
                        "run_id": plan.run_id,
                        "shift_key": plan.shift_key,
                        "shift_start": plan.shift_start,
                        "shift_end": plan.shift_end,
                        "revision": plan.revision,
                        "previous_plan_id": plan.previous_plan_id,
                        "policy_version": plan.policy_version,
                        "policy_hash": bytes.fromhex(plan.policy_hash),
                        "capacity": json.dumps(to_jsonable(dict(plan.capacity)), sort_keys=True),
                        "created_at": plan.created_at,
                    },
                )
                for item in plan.items:
                    connection.execute(
                        text(
                            """
                            INSERT INTO triage.plan_item (
                                plan_id, case_id, disposition, rank, priority,
                                benefit_cents, adjusted_benefit_cents, minutes, action,
                                reason, severity, probability, value_at_risk_cents,
                                cost_none_cents, cost_action_cents, expires_at,
                                near_tie, capacity_overrun, alternatives
                            ) VALUES (
                                :plan_id, :case_id, :disposition, :rank, :priority,
                                :benefit_cents, :adjusted_benefit_cents, :minutes, :action,
                                :reason, :severity, :probability, :value_at_risk_cents,
                                :cost_none_cents, :cost_action_cents, :expires_at,
                                :near_tie, :capacity_overrun, CAST(:alternatives AS jsonb)
                            )
                            """
                        ),
                        {
                            "plan_id": plan.plan_id,
                            "case_id": item.case_id,
                            "disposition": item.disposition.value,
                            "rank": item.rank,
                            "priority": item.priority,
                            "benefit_cents": item.benefit_cents,
                            "adjusted_benefit_cents": item.adjusted_benefit_cents,
                            "minutes": item.minutes,
                            "action": item.action.value,
                            "reason": item.reason.value,
                            "severity": item.severity,
                            "probability": item.probability,
                            "value_at_risk_cents": item.value_at_risk_cents,
                            "cost_none_cents": item.cost_none_cents,
                            "cost_action_cents": item.cost_action_cents,
                            "expires_at": item.expires_at,
                            "near_tie": item.near_tie,
                            "capacity_overrun": item.capacity_overrun,
                            "alternatives": json.dumps(
                                [entry.canonical_dict() for entry in item.alternatives]
                            ),
                        },
                    )
        except IntegrityError:
            existing = self.get_plan(plan.plan_id)
            if existing is not None and existing.plan_hash() == plan.plan_hash():
                return existing
            raise
        return plan

    def _items(self, connection: Any, plan_id: UUID) -> Sequence[Mapping[Any, Any]]:
        return (
            connection.execute(
                text(
                    """
                    SELECT * FROM triage.plan_item
                    WHERE plan_id = :plan_id
                    ORDER BY disposition, rank, case_id
                    """
                ),
                {"plan_id": plan_id},
            )
            .mappings()
            .all()
        )

    def get_plan(self, plan_id: UUID) -> TriagePlan | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM triage.plan WHERE plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            return _plan_from_row(row, self._items(connection, plan_id))

    def latest_plan(self, run_id: str, shift_key: str) -> TriagePlan | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.plan
                        WHERE run_id = :run_id AND shift_key = :shift_key
                        ORDER BY revision DESC
                        LIMIT 1
                        """
                    ),
                    {"run_id": run_id, "shift_key": shift_key},
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            return _plan_from_row(row, self._items(connection, UUID(str(row["plan_id"]))))

    def list_plans(self, run_id: str, *, after: int = 0, limit: int = 20) -> Sequence[TriagePlan]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.plan
                        WHERE run_id = :run_id
                        ORDER BY shift_start, revision, plan_id
                        OFFSET :after LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "after": after, "limit": limit},
                )
                .mappings()
                .all()
            )
            return tuple(
                _plan_from_row(row, self._items(connection, UUID(str(row["plan_id"]))))
                for row in rows
            )

    def save_approval(self, approval: ApprovalRecord) -> ApprovalRecord:
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.approval (
                            approval_id, run_id, case_id, plan_id, action_level,
                            action_type, target_hash, parameters_hash, policy_version,
                            requested_by_ref, approved_by_ref, approved_by_role,
                            expires_at, created_at
                        ) VALUES (
                            :approval_id, :run_id, :case_id, :plan_id, :action_level,
                            :action_type, :target_hash, :parameters_hash, :policy_version,
                            :requested_by_ref, :approved_by_ref, :approved_by_role,
                            :expires_at, :created_at
                        )
                        """
                    ),
                    {
                        "approval_id": approval.approval_id,
                        "run_id": approval.run_id,
                        "case_id": approval.case_id,
                        "plan_id": approval.plan_id,
                        "action_level": approval.action_level.value,
                        "action_type": approval.action_type.value,
                        "target_hash": bytes.fromhex(approval.target_hash),
                        "parameters_hash": bytes.fromhex(approval.parameters_hash),
                        "policy_version": approval.policy_version,
                        "requested_by_ref": approval.requested_by_ref,
                        "approved_by_ref": approval.approved_by_ref,
                        "approved_by_role": approval.approved_by_role,
                        "expires_at": approval.expires_at,
                        "created_at": approval.created_at,
                    },
                )
        except IntegrityError:
            existing = self.get_approval(approval.approval_id)
            if existing is not None:
                return existing
            raise
        return approval

    def get_approval(self, approval_id: UUID) -> ApprovalRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM triage.approval WHERE approval_id = :approval_id"),
                    {"approval_id": approval_id},
                )
                .mappings()
                .first()
            )
        return _approval_from_row(row) if row is not None else None

    def list_approvals(
        self,
        run_id: str,
        *,
        case_id: UUID | None = None,
        after: int = 0,
        limit: int = 100,
    ) -> Sequence[ApprovalRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.approval
                        WHERE run_id = :run_id
                          AND (CAST(:case_id AS uuid) IS NULL OR case_id = CAST(:case_id AS uuid))
                        ORDER BY created_at, approval_id
                        OFFSET :after LIMIT :limit
                        """
                    ),
                    {
                        "run_id": run_id,
                        "case_id": case_id,
                        "after": after,
                        "limit": limit,
                    },
                )
                .mappings()
                .all()
            )
        return tuple(_approval_from_row(row) for row in rows)

    def save_command(self, command: ControlCommandRecord) -> ControlCommandRecord:
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.control_command (
                        command_id, run_id, approval_id, idempotency_key, status,
                        case_id, plan_id, mode, action, action_level, action_type,
                        target_hash, parameters_hash, payload, attempts, external_ref,
                        error_code, created_at, reserved_at, applied_at, reconciled_at,
                        updated_at
                    ) VALUES (
                        :command_id, :run_id, :approval_id, :idempotency_key, :status,
                        :case_id, :plan_id, :mode, :action, :action_level, :action_type,
                        :target_hash, :parameters_hash, CAST(:payload AS jsonb), :attempts,
                        :external_ref, :error_code, :created_at, :reserved_at, :applied_at,
                        :reconciled_at, now()
                    )
                    ON CONFLICT (command_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        attempts = EXCLUDED.attempts,
                        external_ref = EXCLUDED.external_ref,
                        error_code = EXCLUDED.error_code,
                        reserved_at = EXCLUDED.reserved_at,
                        applied_at = EXCLUDED.applied_at,
                        reconciled_at = EXCLUDED.reconciled_at,
                        updated_at = now()
                    RETURNING *
                    """
                    ),
                    {
                        "command_id": command.command_id,
                        "run_id": command.run_id,
                        "approval_id": command.approval_id,
                        "idempotency_key": command.idempotency_key,
                        "status": command.state.value,
                        "case_id": command.case_id,
                        "plan_id": command.plan_id,
                        "mode": command.mode.value,
                        "action": command.action.value,
                        "action_level": command.action_level.value,
                        "action_type": command.action_type.value,
                        "target_hash": bytes.fromhex(command.target_hash),
                        "parameters_hash": bytes.fromhex(command.parameters_hash),
                        "payload": json.dumps(to_jsonable(dict(command.payload)), sort_keys=True),
                        "attempts": command.attempts,
                        "external_ref": command.external_ref,
                        "error_code": command.error_code,
                        "created_at": command.created_at,
                        "reserved_at": command.reserved_at,
                        "applied_at": command.applied_at,
                        "reconciled_at": command.reconciled_at,
                    },
                )
                .mappings()
                .one()
            )
        return _command_from_row(row)

    def get_command(self, command_id: UUID) -> ControlCommandRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM triage.control_command WHERE command_id = :command_id"),
                    {"command_id": command_id},
                )
                .mappings()
                .first()
            )
        return _command_from_row(row) if row is not None else None

    def list_commands(
        self,
        run_id: str,
        *,
        states: Sequence[str] | None = None,
        after: int = 0,
        limit: int = 100,
    ) -> Sequence[ControlCommandRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.control_command
                        WHERE run_id = :run_id
                          AND (
                            CAST(:states AS text[]) IS NULL
                            OR status = ANY(CAST(:states AS text[]))
                          )
                        ORDER BY created_at, command_id
                        OFFSET :after LIMIT :limit
                        """
                    ),
                    {
                        "run_id": run_id,
                        "states": list(states) if states is not None else None,
                        "after": after,
                        "limit": limit,
                    },
                )
                .mappings()
                .all()
            )
        return tuple(_command_from_row(row) for row in rows)

    def reserve_approval(
        self, approval_id: UUID, command_id: UUID, *, reserved_at: datetime
    ) -> None:
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.approval_use (
                            approval_id, reserved_at, consumed_at, command_id
                        ) VALUES (:approval_id, :reserved_at, NULL, :command_id)
                        """
                    ),
                    {
                        "approval_id": approval_id,
                        "reserved_at": reserved_at,
                        "command_id": command_id,
                    },
                )
        except IntegrityError as exc:
            raise ApprovalAlreadyUsed("approval is already reserved") from exc

    def consume_approval(self, approval_id: UUID, *, consumed_at: datetime) -> None:
        with self._engine.begin() as connection:
            row = connection.execute(
                text(
                    """
                    UPDATE triage.approval_use
                    SET consumed_at = :consumed_at
                    WHERE approval_id = :approval_id AND consumed_at IS NULL
                    RETURNING approval_id
                    """
                ),
                {"approval_id": approval_id, "consumed_at": consumed_at},
            ).first()
        if row is None:
            raise ApprovalAlreadyUsed("approval is not reserved or already consumed")

    def approval_reservation(self, approval_id: UUID) -> Mapping[str, Any] | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM triage.approval_use WHERE approval_id = :approval_id"),
                    {"approval_id": approval_id},
                )
                .mappings()
                .first()
            )
        return dict(row) if row is not None else None

    def save_outcome(self, outcome: CaseOutcomeRecord) -> CaseOutcomeRecord:
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.case_outcome (
                            outcome_id, run_id, case_id, outcome, reason_code, source,
                            approval_id, task_id, recorded_at
                        ) VALUES (
                            :outcome_id, :run_id, :case_id, :outcome, :reason_code, :source,
                            :approval_id, :task_id, :recorded_at
                        )
                        """
                    ),
                    {
                        "outcome_id": outcome.outcome_id,
                        "run_id": outcome.run_id,
                        "case_id": outcome.case_id,
                        "outcome": outcome.outcome.value,
                        "reason_code": (outcome.reason_code.value if outcome.reason_code else None),
                        "source": outcome.source.value,
                        "approval_id": outcome.approval_id,
                        "task_id": outcome.task_id,
                        "recorded_at": outcome.recorded_at,
                    },
                )
        except IntegrityError:
            existing = self.get_outcome(outcome.case_id)
            if existing is not None:
                return existing
            raise
        return outcome

    def get_outcome(self, case_id: UUID) -> CaseOutcomeRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM triage.case_outcome WHERE case_id = :case_id"),
                    {"case_id": case_id},
                )
                .mappings()
                .first()
            )
        return _outcome_from_row(row) if row is not None else None

    def list_outcomes(self, run_id: str, *, limit: int = 100) -> Sequence[CaseOutcomeRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.case_outcome
                        WHERE run_id = :run_id
                        ORDER BY recorded_at, outcome_id
                        LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(_outcome_from_row(row) for row in rows)

    def save_task(self, task: ActionTask) -> ActionTask:
        try:
            with self._engine.begin() as connection:
                row = (
                    connection.execute(
                        text(
                            """
                            INSERT INTO triage.action_task (
                                task_id, run_id, case_id, plan_id, action, assigned_role,
                                status, due_at, outcome_id, created_at
                            ) VALUES (
                                :task_id, :run_id, :case_id, :plan_id, :action, :assigned_role,
                                :status, :due_at, :outcome_id, :created_at
                            )
                            ON CONFLICT (task_id) DO NOTHING
                            RETURNING *
                            """
                        ),
                        {
                            "task_id": task.task_id,
                            "run_id": task.run_id,
                            "case_id": task.case_id,
                            "plan_id": task.plan_id,
                            "action": task.action.value,
                            "assigned_role": task.assigned_role,
                            "status": task.status.value,
                            "due_at": task.due_at,
                            "outcome_id": task.outcome_id,
                            "created_at": task.created_at,
                        },
                    )
                    .mappings()
                    .first()
                )
        except IntegrityError:
            row = None
        if row is None:
            with self._engine.connect() as connection:
                row = (
                    connection.execute(
                        text("SELECT * FROM triage.action_task WHERE task_id = :task_id"),
                        {"task_id": task.task_id},
                    )
                    .mappings()
                    .first()
                )
        if row is None:
            raise CaseNotFound("task does not exist", task_id=str(task.task_id))
        return _task_from_row(row)

    def update_task(self, task: ActionTask) -> ActionTask:
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        UPDATE triage.action_task SET
                            status = :status,
                            outcome_id = :outcome_id,
                            version = version + 1,
                            updated_at = now()
                        WHERE task_id = :task_id
                        RETURNING *
                        """
                    ),
                    {
                        "task_id": task.task_id,
                        "status": task.status.value,
                        "outcome_id": task.outcome_id,
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            raise CaseNotFound("task does not exist", task_id=str(task.task_id))
        return _task_from_row(row)

    def list_tasks(self, case_id: UUID) -> Sequence[ActionTask]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.action_task
                        WHERE case_id = :case_id
                        ORDER BY created_at, task_id
                        """
                    ),
                    {"case_id": case_id},
                )
                .mappings()
                .all()
            )
        return tuple(_task_from_row(row) for row in rows)

    def save_suppression(self, suppression: SuppressionRecord) -> SuppressionRecord:
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.suppression (
                            suppression_id, run_id, case_key, case_id, alarm_id,
                            reason, starts_at, expires_at, released_at
                        ) VALUES (
                            :suppression_id, :run_id, :case_key, :case_id, :alarm_id,
                            :reason, :starts_at, :expires_at, :released_at
                        )
                        """
                    ),
                    {
                        "suppression_id": suppression.suppression_id,
                        "run_id": suppression.run_id,
                        "case_key": suppression.case_key,
                        "case_id": suppression.case_id,
                        "alarm_id": suppression.alarm_id,
                        "reason": suppression.reason.value,
                        "starts_at": suppression.starts_at,
                        "expires_at": suppression.expires_at,
                        "released_at": suppression.released_at,
                    },
                )
        except IntegrityError:
            return suppression
        return suppression

    def list_suppressions(self, run_id: str, *, limit: int = 100) -> Sequence[SuppressionRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.suppression
                        WHERE run_id = :run_id
                        ORDER BY starts_at, suppression_id
                        LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(_suppression_from_row(row) for row in rows)

    def save_reconciliation(self, record: ReconciliationRecord) -> ReconciliationRecord:
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.reconciliation (
                            reconciliation_id, run_id, case_id, command_id, reason_code,
                            status, resolution_code, opened_at, resolved_at
                        ) VALUES (
                            :reconciliation_id, :run_id, :case_id, :command_id, :reason_code,
                            :status, :resolution_code, :opened_at, :resolved_at
                        )
                        ON CONFLICT (reconciliation_id) DO UPDATE SET
                            status = EXCLUDED.status,
                            resolution_code = EXCLUDED.resolution_code,
                            resolved_at = EXCLUDED.resolved_at
                        RETURNING *
                        """
                    ),
                    {
                        "reconciliation_id": record.reconciliation_id,
                        "run_id": record.run_id,
                        "case_id": record.case_id,
                        "command_id": record.command_id,
                        "reason_code": record.reason_code,
                        "status": record.status.value,
                        "resolution_code": record.resolution_code,
                        "opened_at": record.opened_at,
                        "resolved_at": record.resolved_at,
                    },
                )
                .mappings()
                .one()
            )
        return _reconciliation_from_row(row)

    def update_reconciliation(self, record: ReconciliationRecord) -> ReconciliationRecord:
        return self.save_reconciliation(record)

    def get_reconciliation(self, reconciliation_id: UUID) -> ReconciliationRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.reconciliation
                        WHERE reconciliation_id = :reconciliation_id
                        """
                    ),
                    {"reconciliation_id": reconciliation_id},
                )
                .mappings()
                .first()
            )
        return _reconciliation_from_row(row) if row is not None else None

    def list_reconciliations(
        self, run_id: str, *, limit: int = 100
    ) -> Sequence[ReconciliationRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.reconciliation
                        WHERE run_id = :run_id
                        ORDER BY opened_at, reconciliation_id
                        LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(_reconciliation_from_row(row) for row in rows)

    def save_link(self, link: CaseLink) -> CaseLink:
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.case_link (
                            link_id, run_id, parent_case_id, child_case_id, relation, created_at
                        ) VALUES (
                            :link_id, :run_id, :parent_case_id, :child_case_id,
                            :relation, :created_at
                        )
                        """
                    ),
                    {
                        "link_id": link.link_id,
                        "run_id": link.run_id,
                        "parent_case_id": link.parent_case_id,
                        "child_case_id": link.child_case_id,
                        "relation": link.relation.value,
                        "created_at": link.created_at,
                    },
                )
        except IntegrityError:
            return link
        return link

    def list_links(self, case_id: UUID) -> Sequence[CaseLink]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.case_link
                        WHERE parent_case_id = :case_id OR child_case_id = :case_id
                        ORDER BY created_at, link_id
                        """
                    ),
                    {"case_id": case_id},
                )
                .mappings()
                .all()
            )
        return tuple(_link_from_row(row) for row in rows)

    def save_decision(self, decision: CaseDecisionRecord) -> CaseDecisionRecord:
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.case_decision (
                            decision_id, run_id, case_id, idempotency_key, request_hash,
                            decision, approval_id, command_id, created_at
                        ) VALUES (
                            :decision_id, :run_id, :case_id, :idempotency_key, :request_hash,
                            :decision, :approval_id, :command_id, :created_at
                        )
                        """
                    ),
                    {
                        "decision_id": decision.decision_id,
                        "run_id": decision.run_id,
                        "case_id": decision.case_id,
                        "idempotency_key": decision.idempotency_key,
                        "request_hash": bytes.fromhex(decision.request_hash),
                        "decision": decision.decision,
                        "approval_id": decision.approval_id,
                        "command_id": decision.command_id,
                        "created_at": decision.created_at,
                    },
                )
        except IntegrityError:
            existing = self.get_decision(decision.run_id, decision.idempotency_key)
            if existing is not None:
                return existing
            raise
        return decision

    def get_decision(self, run_id: str, idempotency_key: str) -> CaseDecisionRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.case_decision
                        WHERE run_id = :run_id AND idempotency_key = :idempotency_key
                        """
                    ),
                    {"run_id": run_id, "idempotency_key": idempotency_key},
                )
                .mappings()
                .first()
            )
        return _decision_from_row(row) if row is not None else None


class PostgresAuditRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def append(
        self,
        *,
        run_id: str,
        event_type: str,
        actor_role: str,
        payload: Mapping[str, Any],
        occurred_at: datetime,
    ) -> AuditEntry:
        with self._engine.begin() as connection:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:run_id))"),
                {"run_id": run_id},
            )
            row = (
                connection.execute(
                    text(
                        """
                        SELECT seq, entry_hash FROM audit.audit_log
                        WHERE run_id = :run_id
                        ORDER BY seq DESC LIMIT 1
                        """
                    ),
                    {"run_id": run_id},
                )
                .mappings()
                .first()
            )
            seq = int(row["seq"]) + 1 if row is not None else 1
            prev_hash = bytes(row["entry_hash"]) if row is not None else b"\x00" * 32
            entry = AuditEntry(
                seq=seq,
                run_id=run_id,
                event_type=AuditEventType(str(event_type)),
                actor_role=actor_role,
                payload=dict(payload),
                prev_hash=prev_hash.hex(),
                entry_hash="",
                occurred_at=occurred_at,
            )
            canonical = canonical_json(entry.canonical_payload())
            entry_hash = audit_entry_hash(prev_hash, canonical)
            connection.execute(
                text(
                    """
                    INSERT INTO audit.audit_log (
                        audit_id, run_id, seq, occurred_at, event_type, actor_role,
                        payload, prev_hash, entry_hash
                    ) VALUES (
                        :audit_id, :run_id, :seq, :occurred_at, :event_type, :actor_role,
                        :payload, :prev_hash, :entry_hash
                    )
                    """
                ),
                {
                    "audit_id": uuid5(_AUDIT_NAMESPACE, f"{run_id}:{seq}"),
                    "run_id": run_id,
                    "seq": seq,
                    "occurred_at": occurred_at,
                    "event_type": event_type,
                    "actor_role": actor_role,
                    "payload": canonical,
                    "prev_hash": prev_hash,
                    "entry_hash": entry_hash,
                },
            )
        return AuditEntry(
            seq=seq,
            run_id=run_id,
            event_type=AuditEventType(str(event_type)),
            actor_role=actor_role,
            payload=dict(payload),
            prev_hash=prev_hash.hex(),
            entry_hash=entry_hash.hex(),
            occurred_at=occurred_at,
        )

    def list_entries(
        self, run_id: str, *, after_seq: int = 0, limit: int = 100
    ) -> Sequence[AuditEntry]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM audit.audit_log
                        WHERE run_id = :run_id AND seq > :after_seq
                        ORDER BY seq LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "after_seq": after_seq, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(
            AuditEntry(
                seq=int(row["seq"]),
                run_id=str(row["run_id"]),
                event_type=AuditEventType(str(row["event_type"])),
                actor_role=str(row["actor_role"]),
                payload=json.loads(bytes(row["payload"]).decode("utf-8"))["payload"],
                prev_hash=bytes(row["prev_hash"]).hex(),
                entry_hash=bytes(row["entry_hash"]).hex(),
                occurred_at=_as_utc(row["occurred_at"]),
            )
            for row in rows
        )

    def verify(self, run_id: str) -> bool:
        with self._engine.connect() as connection:
            return bool(
                connection.execute(
                    text("SELECT audit.verify_chain(:run_id)"), {"run_id": run_id}
                ).scalar_one()
            )

    def head_hash(self, run_id: str) -> str | None:
        with self._engine.connect() as connection:
            value = connection.execute(
                text(
                    """
                    SELECT entry_hash FROM audit.audit_log
                    WHERE run_id = :run_id ORDER BY seq DESC LIMIT 1
                    """
                ),
                {"run_id": run_id},
            ).scalar_one_or_none()
        return bytes(value).hex() if value is not None else None


class PostgresControlEventSink:
    """Writes a control event with the binding hashes the database trigger checks."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def append_control(
        self, event: EventPayload, *, target_hash: bytes, parameters_hash: bytes
    ) -> AppendResult:
        if len(target_hash) != 32 or len(parameters_hash) != 32:
            raise ValueError("control hashes must be 32 bytes")
        digest = event_hash(event)
        row_values = _event_columns(event, digest)
        row_values["control_target_hash"] = target_hash
        row_values["control_parameters_hash"] = parameters_hash
        columns = [
            *_EVENT_FIELDS,
            "control_target_hash",
            "control_parameters_hash",
            "canonical_hash",
        ]
        placeholders = ", ".join(f":{column}" for column in columns)
        sql = (
            f"INSERT INTO ingestion.event_log ({', '.join(columns)}) "
            f"VALUES ({placeholders}) RETURNING event_offset"
        )
        try:
            with self._engine.begin() as connection:
                offset: int = int(connection.execute(text(sql), row_values).scalar_one())
            return AppendResult(event_id=event.event_id, offset=offset, duplicate=False)
        except IntegrityError as exc:
            with self._engine.connect() as connection:
                existing = (
                    connection.execute(
                        text(
                            """
                            SELECT event_offset, canonical_hash FROM ingestion.event_log
                            WHERE run_id = :run_id AND source_id = :source_id
                              AND source_seq = :source_seq
                            """
                        ),
                        {
                            "run_id": event.run_id,
                            "source_id": event.source_id,
                            "source_seq": event.source_seq,
                        },
                    )
                    .mappings()
                    .first()
                )
            if existing is not None and bytes(existing["canonical_hash"]) == digest:
                return AppendResult(
                    event_id=event.event_id,
                    offset=int(existing["event_offset"]),
                    duplicate=True,
                )
            raise IdempotencyConflict("control event insert conflicted") from exc


__all__ = [
    "PostgresAuditRepository",
    "PostgresControlEventSink",
    "PostgresTriageRepository",
]

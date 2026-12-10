"""In-memory Phase 5 triage and audit repositories (reference adapters)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import datetime
from threading import RLock
from uuid import UUID

from immune.application.canonical import audit_entry_hash, canonical_json
from immune.domain.errors import (
    AggregateVersionConflict,
    ApprovalAlreadyUsed,
    ApprovalExpired,
    CaseNotFound,
)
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
    ReconciliationRecord,
    ReconciliationState,
    SuppressionRecord,
    TaskStatus,
    TriagePlan,
)


class InMemoryTriageRepository:
    def __init__(self) -> None:
        self._plans: dict[UUID, TriagePlan] = {}
        self._plan_order: dict[str, list[UUID]] = {}
        self._approvals: dict[UUID, ApprovalRecord] = {}
        self._commands: dict[UUID, ControlCommandRecord] = {}
        self._reservations: dict[UUID, dict[str, object]] = {}
        self._outcomes: dict[UUID, CaseOutcomeRecord] = {}
        self._tasks: dict[UUID, ActionTask] = {}
        self._suppressions: dict[UUID, SuppressionRecord] = {}
        self._reconciliations: dict[UUID, ReconciliationRecord] = {}
        self._links: dict[UUID, CaseLink] = {}
        self._decisions: dict[tuple[str, str], CaseDecisionRecord] = {}
        self._sequences: dict[tuple[str, str], int] = {}
        self._lock = RLock()

    def next_event_seq(self, run_id: str, source_id: str) -> int:
        with self._lock:
            key = (run_id, source_id)
            value = self._sequences.get(key, -1) + 1
            self._sequences[key] = value
            return value

    def save_plan(self, plan: TriagePlan) -> TriagePlan:
        with self._lock:
            existing = self._plans.get(plan.plan_id)
            if existing is not None:
                if existing.plan_hash() != plan.plan_hash():
                    raise AggregateVersionConflict(
                        "plan ID reused with different content",
                        plan_id=str(plan.plan_id),
                    )
                return existing
            if any(
                row.run_id == plan.run_id
                and row.shift_key == plan.shift_key
                and row.revision == plan.revision
                for row in self._plans.values()
            ):
                raise AggregateVersionConflict(
                    "plan revision already exists",
                    run_id=plan.run_id,
                    shift_key=plan.shift_key,
                    revision=plan.revision,
                )
            self._plans[plan.plan_id] = plan
            self._plan_order.setdefault(plan.run_id, []).append(plan.plan_id)
            self._plan_order[plan.run_id].sort(
                key=lambda plan_id: (
                    self._plans[plan_id].shift_start,
                    self._plans[plan_id].revision,
                    str(plan_id),
                )
            )
            return plan

    def get_plan(self, plan_id: UUID) -> TriagePlan | None:
        with self._lock:
            return self._plans.get(plan_id)

    def latest_plan(self, run_id: str, shift_key: str) -> TriagePlan | None:
        with self._lock:
            rows = [
                self._plans[plan_id]
                for plan_id in self._plan_order.get(run_id, [])
                if self._plans[plan_id].shift_key == shift_key
            ]
            return max(rows, key=lambda plan: plan.revision) if rows else None

    def list_plans(self, run_id: str, *, after: int = 0, limit: int = 20) -> Sequence[TriagePlan]:
        with self._lock:
            rows = [self._plans[plan_id] for plan_id in self._plan_order.get(run_id, [])]
            return tuple(rows[after : after + limit])

    def save_approval(self, approval: ApprovalRecord) -> ApprovalRecord:
        with self._lock:
            existing = self._approvals.get(approval.approval_id)
            if existing is not None:
                if existing.canonical_dict() != approval.canonical_dict():
                    raise AggregateVersionConflict(
                        "approval ID reused with different content",
                        approval_id=str(approval.approval_id),
                    )
                return existing
            self._approvals[approval.approval_id] = approval
            return approval

    def get_approval(self, approval_id: UUID) -> ApprovalRecord | None:
        with self._lock:
            return self._approvals.get(approval_id)

    def list_approvals(
        self,
        run_id: str,
        *,
        case_id: UUID | None = None,
        after: int = 0,
        limit: int = 100,
    ) -> Sequence[ApprovalRecord]:
        with self._lock:
            rows = [
                row
                for row in self._approvals.values()
                if row.run_id == run_id and (case_id is None or row.case_id == case_id)
            ]
            rows.sort(key=lambda row: (row.created_at, str(row.approval_id)))
            return tuple(rows[after : after + limit])

    def save_command(self, command: ControlCommandRecord) -> ControlCommandRecord:
        with self._lock:
            existing = self._commands.get(command.command_id)
            if (
                existing is not None
                and existing.state
                in {
                    ControlState.APPLIED,
                    ControlState.FAILED,
                    ControlState.SHADOWED,
                }
                and command.state is not existing.state
            ):
                raise AggregateVersionConflict(
                    "terminal control command cannot change state",
                    command_id=str(command.command_id),
                )
            self._commands[command.command_id] = command
            return command

    def get_command(self, command_id: UUID) -> ControlCommandRecord | None:
        with self._lock:
            return self._commands.get(command_id)

    def list_commands(
        self,
        run_id: str,
        *,
        states: Sequence[str] | None = None,
        after: int = 0,
        limit: int = 100,
    ) -> Sequence[ControlCommandRecord]:
        with self._lock:
            allowed = set(states) if states is not None else None
            rows = [
                row
                for row in self._commands.values()
                if row.run_id == run_id and (allowed is None or row.state.value in allowed)
            ]
            rows.sort(key=lambda row: (row.created_at, str(row.command_id)))
            return tuple(rows[after : after + limit])

    def reserve_approval(
        self, approval_id: UUID, command_id: UUID, *, reserved_at: datetime
    ) -> None:
        with self._lock:
            approval = self._approvals.get(approval_id)
            if approval is None:
                raise CaseNotFound("approval does not exist", approval_id=str(approval_id))
            if reserved_at >= approval.expires_at:
                raise ApprovalExpired("approval expired before reservation")
            existing = self._reservations.get(approval_id)
            if existing is not None:
                raise ApprovalAlreadyUsed("approval is already reserved")
            self._reservations[approval_id] = {
                "approval_id": approval_id,
                "command_id": command_id,
                "reserved_at": reserved_at,
                "consumed_at": None,
            }

    def consume_approval(self, approval_id: UUID, *, consumed_at: datetime) -> None:
        with self._lock:
            reservation = self._reservations.get(approval_id)
            if reservation is None:
                raise ApprovalAlreadyUsed("approval has no reservation")
            if reservation["consumed_at"] is not None:
                raise ApprovalAlreadyUsed("approval is already consumed")
            reserved_at = reservation["reserved_at"]
            assert isinstance(reserved_at, datetime)
            if consumed_at < reserved_at:
                raise ValueError("consumption cannot precede reservation")
            reservation["consumed_at"] = consumed_at

    def approval_reservation(self, approval_id: UUID) -> Mapping[str, object] | None:
        with self._lock:
            value = self._reservations.get(approval_id)
            return deepcopy(value) if value is not None else None

    def save_outcome(self, outcome: CaseOutcomeRecord) -> CaseOutcomeRecord:
        with self._lock:
            existing = self._outcomes.get(outcome.case_id)
            if existing is not None:
                if existing.canonical_dict() != outcome.canonical_dict():
                    raise AggregateVersionConflict(
                        "case already has a different outcome",
                        case_id=str(outcome.case_id),
                    )
                return existing
            self._outcomes[outcome.case_id] = outcome
            return outcome

    def get_outcome(self, case_id: UUID) -> CaseOutcomeRecord | None:
        with self._lock:
            return self._outcomes.get(case_id)

    def list_outcomes(self, run_id: str, *, limit: int = 100) -> Sequence[CaseOutcomeRecord]:
        with self._lock:
            rows = [row for row in self._outcomes.values() if row.run_id == run_id]
            rows.sort(key=lambda row: (row.recorded_at, str(row.outcome_id)))
            return tuple(rows[:limit])

    def save_task(self, task: ActionTask) -> ActionTask:
        with self._lock:
            existing = self._tasks.get(task.task_id)
            if existing is not None:
                if existing.canonical_dict() != task.canonical_dict():
                    raise AggregateVersionConflict(
                        "task ID reused with different content", task_id=str(task.task_id)
                    )
                return existing
            self._tasks[task.task_id] = task
            return task

    def update_task(self, task: ActionTask) -> ActionTask:
        with self._lock:
            if task.task_id not in self._tasks:
                raise CaseNotFound("task does not exist", task_id=str(task.task_id))
            self._tasks[task.task_id] = task
            return task

    def list_tasks(self, case_id: UUID) -> Sequence[ActionTask]:
        with self._lock:
            rows = [row for row in self._tasks.values() if row.case_id == case_id]
            rows.sort(key=lambda row: (row.created_at, str(row.task_id)))
            return tuple(rows)

    def save_suppression(self, suppression: SuppressionRecord) -> SuppressionRecord:
        with self._lock:
            existing = self._suppressions.get(suppression.suppression_id)
            if existing is not None:
                return existing
            self._suppressions[suppression.suppression_id] = suppression
            return suppression

    def list_suppressions(self, run_id: str, *, limit: int = 100) -> Sequence[SuppressionRecord]:
        with self._lock:
            rows = [row for row in self._suppressions.values() if row.run_id == run_id]
            rows.sort(key=lambda row: (row.starts_at, str(row.suppression_id)))
            return tuple(rows[:limit])

    def save_reconciliation(self, record: ReconciliationRecord) -> ReconciliationRecord:
        with self._lock:
            existing = self._reconciliations.get(record.reconciliation_id)
            if existing is not None:
                if existing.status is ReconciliationState.RESOLVED and (
                    record.status is not ReconciliationState.RESOLVED
                ):
                    raise AggregateVersionConflict("reconciliation is already resolved")
                if existing.canonical_dict() != record.canonical_dict():
                    return existing
            self._reconciliations[record.reconciliation_id] = record
            return record

    def update_reconciliation(self, record: ReconciliationRecord) -> ReconciliationRecord:
        return self.save_reconciliation(record)

    def get_reconciliation(self, reconciliation_id: UUID) -> ReconciliationRecord | None:
        with self._lock:
            return self._reconciliations.get(reconciliation_id)

    def list_reconciliations(
        self, run_id: str, *, limit: int = 100
    ) -> Sequence[ReconciliationRecord]:
        with self._lock:
            rows = [row for row in self._reconciliations.values() if row.run_id == run_id]
            rows.sort(key=lambda row: (row.opened_at, str(row.reconciliation_id)))
            return tuple(rows[:limit])

    def save_link(self, link: CaseLink) -> CaseLink:
        with self._lock:
            existing = self._links.get(link.link_id)
            if existing is not None:
                return existing
            self._links[link.link_id] = link
            return link

    def list_links(self, case_id: UUID) -> Sequence[CaseLink]:
        with self._lock:
            return tuple(
                row
                for row in self._links.values()
                if row.parent_case_id == case_id or row.child_case_id == case_id
            )

    def save_decision(self, decision: CaseDecisionRecord) -> CaseDecisionRecord:
        with self._lock:
            key = (decision.run_id, decision.idempotency_key)
            existing = self._decisions.get(key)
            if existing is not None:
                if existing.request_hash != decision.request_hash:
                    raise AggregateVersionConflict(
                        "idempotency key reused with a different request",
                        idempotency_key=decision.idempotency_key,
                    )
                return existing
            self._decisions[key] = decision
            return decision

    def get_decision(self, run_id: str, idempotency_key: str) -> CaseDecisionRecord | None:
        with self._lock:
            return self._decisions.get((run_id, idempotency_key))


class InMemoryAuditRepository:
    def __init__(self) -> None:
        self._entries: dict[str, list[AuditEntry]] = {}
        self._lock = RLock()

    def append(
        self,
        *,
        run_id: str,
        event_type: str,
        actor_role: str,
        payload: Mapping[str, object],
        occurred_at: datetime,
    ) -> AuditEntry:
        with self._lock:
            rows = self._entries.setdefault(run_id, [])
            seq = len(rows) + 1
            prev_hash = rows[-1].entry_hash if rows else "00" * 32
            entry = AuditEntry(
                seq=seq,
                run_id=run_id,
                event_type=AuditEventType(str(event_type)),
                actor_role=actor_role,
                payload=dict(payload),
                prev_hash=prev_hash,
                entry_hash="",
                occurred_at=occurred_at,
            )
            canonical = canonical_json(entry.canonical_payload()).decode("utf-8")
            entry_hash = audit_entry_hash(bytes.fromhex(prev_hash), canonical.encode("utf-8"))
            entry = AuditEntry(
                seq=seq,
                run_id=run_id,
                event_type=entry.event_type,
                actor_role=actor_role,
                payload=entry.payload,
                prev_hash=prev_hash,
                entry_hash=entry_hash.hex(),
                occurred_at=occurred_at,
            )
            rows.append(entry)
            return entry

    def list_entries(
        self, run_id: str, *, after_seq: int = 0, limit: int = 100
    ) -> Sequence[AuditEntry]:
        with self._lock:
            rows = [row for row in self._entries.get(run_id, []) if row.seq > after_seq]
            return tuple(rows[:limit])

    def verify(self, run_id: str) -> bool:
        with self._lock:
            previous = "00" * 32
            for index, entry in enumerate(self._entries.get(run_id, []), start=1):
                if entry.seq != index or entry.prev_hash != previous:
                    return False
                canonical = canonical_json(entry.canonical_payload()).decode("utf-8")
                expected = audit_entry_hash(bytes.fromhex(previous), canonical.encode("utf-8"))
                if entry.entry_hash != expected.hex():
                    return False
                previous = entry.entry_hash
            return True

    def head_hash(self, run_id: str) -> str | None:
        with self._lock:
            rows = self._entries.get(run_id, [])
            return rows[-1].entry_hash if rows else None


def plan_content_hash(plan: TriagePlan) -> str:
    return plan.plan_hash()


def task_is_terminal(status: TaskStatus) -> bool:
    return status in {TaskStatus.DONE, TaskStatus.CANCELLED, TaskStatus.EXPIRED}


__all__ = [
    "InMemoryAuditRepository",
    "InMemoryTriageRepository",
    "plan_content_hash",
    "task_is_terminal",
]

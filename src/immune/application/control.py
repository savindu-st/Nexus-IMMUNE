"""Phase 5 control-writer saga: shadow and assisted modes, retries and reconciliation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime

from immune.application.ports import (
    CaseRepository,
    Clock,
    ControlEventSink,
    TriageRepository,
    WmsCommand,
    WmsWriter,
)
from immune.application.ports import (
    CommandState as PortControlState,
)
from immune.domain.errors import ApprovalAlreadyUsed, ApprovalExpired, ContractViolation
from immune.domain.events import (
    EventClass,
    EventType,
    FreezeEvent,
    QuarantineEvent,
)
from immune.domain.ids import reconciliation_id_for, simulated_event_id
from immune.domain.triage import (
    AuditEventType,
    ControlCommandRecord,
    ControlPolicy,
    ControlState,
    ExecutionMode,
    ReconciliationRecord,
    ReconciliationState,
    TriageAction,
)
from immune.observability.metrics import CONTROL_COMMANDS, RECONCILIATION_OPEN


class ControlWriterService:
    def __init__(
        self,
        *,
        triage_repository: TriageRepository,
        case_repository: CaseRepository,
        wms_writer: WmsWriter,
        event_sink: ControlEventSink | None,
        audit_repository: object,
        clock: Clock,
        control_policy: ControlPolicy,
    ) -> None:
        self._triage = triage_repository
        self._cases = case_repository
        self._wms = wms_writer
        self._events = event_sink
        self._audit = audit_repository
        self._clock = clock
        self._policy = control_policy

    def _audit_event(
        self,
        *,
        run_id: str,
        event_type: AuditEventType,
        payload: Mapping[str, object],
        at: datetime,
    ) -> None:
        append = getattr(self._audit, "append", None)
        if append is not None:
            append(
                run_id=run_id,
                event_type=event_type.value,
                actor_role="control-writer",
                payload=payload,
                occurred_at=at,
            )

    def process_pending(self, run_id: str, *, limit: int = 100) -> int:
        commands = list(
            self._triage.list_commands(run_id, states=["pending", "unknown"], limit=limit)
        )
        processed = 0
        for command in commands:
            self.execute(command.command_id)
            processed += 1
        return processed

    def execute(self, command_id: object, *, at: datetime | None = None) -> ControlCommandRecord:
        executed_at = at or self._clock.now()
        command = self._triage.get_command(command_id)  # type: ignore[arg-type]
        if command is None:
            raise ContractViolation("control command does not exist")
        if command.state in {ControlState.APPLIED, ControlState.FAILED, ControlState.SHADOWED}:
            return command
        approval = self._triage.get_approval(command.approval_id)
        if approval is None:
            raise ContractViolation("control approval does not exist")
        if approval.target_hash != command.target_hash:
            raise ContractViolation("control target hash does not match the approval")
        if approval.parameters_hash != command.parameters_hash:
            raise ContractViolation("control parameters hash does not match the approval")
        if approval.action_level is not command.action_level:
            raise ContractViolation("control action level does not match the approval")
        if approval.action_type is not command.action_type:
            raise ContractViolation("control action type does not match the approval")
        if command.mode is ExecutionMode.SHADOW:
            shadowed = replace(
                command,
                state=ControlState.SHADOWED,
                reconciled_at=executed_at,
            )
            shadowed = self._triage.save_command(shadowed)
            CONTROL_COMMANDS.labels("shadowed").inc()
            self._audit_event(
                run_id=command.run_id,
                event_type=AuditEventType.CONTROL_SHADOWED,
                payload={
                    "command_id": str(command.command_id),
                    "case_id": str(command.case_id),
                    "action": command.action.value,
                    "approval_id": str(command.approval_id),
                },
                at=executed_at,
            )
            return shadowed
        return self._execute_assisted(command, approval, at=executed_at)

    def _execute_assisted(
        self,
        command: ControlCommandRecord,
        approval: object,
        *,
        at: datetime,
    ) -> ControlCommandRecord:
        reservation = self._triage.approval_reservation(command.approval_id)
        if reservation is None:
            try:
                self._triage.reserve_approval(
                    command.approval_id, command.command_id, reserved_at=at
                )
            except ApprovalExpired as exc:
                failed = replace(
                    command,
                    state=ControlState.FAILED,
                    error_code="approval_expired",
                    attempts=command.attempts + 1,
                )
                self._triage.save_command(failed)
                self._open_reconciliation(failed, "approval_expired", at=at)
                raise exc
            except ApprovalAlreadyUsed as exc:
                raise ContractViolation("approval is already reserved or consumed") from exc
            command = replace(command, reserved_at=at, attempts=command.attempts + 1)
            command = self._triage.save_command(command)
        self._audit_event(
            run_id=command.run_id,
            event_type=AuditEventType.CONTROL_PENDING,
            payload={
                "command_id": str(command.command_id),
                "case_id": str(command.case_id),
                "action": command.action.value,
                "approval_id": str(command.approval_id),
            },
            at=at,
        )
        wms_command = WmsCommand(
            command_id=command.command_id,
            run_id=command.run_id,
            approval_id=command.approval_id,
            action_type=command.action_type,
            idempotency_key=command.idempotency_key,
            target_hash=bytes.fromhex(command.target_hash),
            parameters_hash=bytes.fromhex(command.parameters_hash),
            payload=dict(command.payload),
        )
        result = self._wms.write(wms_command)
        attempts = max(1, command.attempts)
        while result.state is PortControlState.FAILED and attempts < max(
            1, self._policy.max_attempts
        ):
            attempts += 1
            result = self._wms.write(wms_command)
        if result.state is PortControlState.APPLIED:
            self._triage.consume_approval(command.approval_id, consumed_at=at)
            self._append_control_event(command, at=at)
            applied = replace(
                command,
                state=ControlState.APPLIED,
                attempts=attempts,
                external_ref=result.external_ref,
                applied_at=at,
            )
            applied = self._triage.save_command(applied)
            CONTROL_COMMANDS.labels("applied").inc()
            self._audit_event(
                run_id=command.run_id,
                event_type=AuditEventType.CONTROL_APPLIED,
                payload={
                    "command_id": str(command.command_id),
                    "case_id": str(command.case_id),
                    "action": command.action.value,
                    "approval_id": str(command.approval_id),
                },
                at=at,
            )
            return applied
        if result.state is PortControlState.UNKNOWN:
            unknown = replace(
                command,
                state=ControlState.UNKNOWN,
                attempts=attempts,
                error_code="wms_timeout",
            )
            unknown = self._triage.save_command(unknown)
            CONTROL_COMMANDS.labels("unknown").inc()
            self._audit_event(
                run_id=command.run_id,
                event_type=AuditEventType.CONTROL_UNKNOWN,
                payload={"command_id": str(command.command_id), "reason_code": "wms_timeout"},
                at=at,
            )
            if self._policy.reconciliation_required_on_unknown:
                self._open_reconciliation(unknown, "wms_timeout", at=at)
            return unknown
        if result.state is PortControlState.SHADOWED:
            shadowed = replace(command, state=ControlState.SHADOWED)
            return self._triage.save_command(shadowed)
        failed = replace(
            command,
            state=ControlState.FAILED,
            attempts=attempts,
            error_code="wms_failed",
        )
        failed = self._triage.save_command(failed)
        CONTROL_COMMANDS.labels("failed").inc()
        self._audit_event(
            run_id=command.run_id,
            event_type=AuditEventType.CONTROL_FAILED,
            payload={"command_id": str(command.command_id), "reason_code": "wms_failed"},
            at=at,
        )
        self._open_reconciliation(failed, "wms_failed", at=at)
        return failed

    def _append_control_event(self, command: ControlCommandRecord, *, at: datetime) -> None:
        if self._events is None:
            return
        seq = self._triage.next_event_seq(command.run_id, "control-writer")
        common = {
            "event_id": simulated_event_id(command.run_id, "control-writer", seq),
            "run_id": command.run_id,
            "event_class": EventClass.CONTROL,
            "occurred_at": at,
            "source_id": "control-writer",
            "source_seq": seq,
            "schema_version": 1,
            "supersedes_event_id": None,
            "approval_id": command.approval_id,
        }
        payload = dict(command.payload)
        event: QuarantineEvent | FreezeEvent
        if command.action is TriageAction.L3_QUARANTINE:
            event = QuarantineEvent(
                **common,
                type=EventType.QUARANTINE,
                lot_id=str(payload["lot_id"]),
                location=str(payload["location"]),
                gtin=str(payload["gtin"]) if payload.get("gtin") else None,
            )
        elif command.action is TriageAction.L4_FREEZE:
            event = FreezeEvent(
                **common,
                type=EventType.FREEZE,
                location=str(payload["location"]),
            )
        else:
            raise ContractViolation("control event requires an L3/L4 action")
        self._events.append_control(
            event,
            target_hash=bytes.fromhex(command.target_hash),
            parameters_hash=bytes.fromhex(command.parameters_hash),
        )

    def _open_reconciliation(
        self, command: ControlCommandRecord, reason_code: str, *, at: datetime
    ) -> ReconciliationRecord:
        record = ReconciliationRecord(
            reconciliation_id=reconciliation_id_for(command.command_id, reason_code),
            run_id=command.run_id,
            case_id=command.case_id,
            command_id=command.command_id,
            reason_code=reason_code,
            status=ReconciliationState.OPEN,
            opened_at=at,
        )
        record = self._triage.save_reconciliation(record)
        RECONCILIATION_OPEN.labels(command.run_id).inc()
        self._audit_event(
            run_id=command.run_id,
            event_type=AuditEventType.RECONCILIATION_OPENED,
            payload={
                "reconciliation_id": str(record.reconciliation_id),
                "command_id": str(command.command_id),
                "reason_code": reason_code,
            },
            at=at,
        )
        return record

    def resolve_reconciliation(
        self, reconciliation_id: object, *, resolution_code: str, at: datetime | None = None
    ) -> ReconciliationRecord:
        resolved_at = at or self._clock.now()
        record = self._triage.get_reconciliation(reconciliation_id)  # type: ignore[arg-type]
        if record is None:
            raise ContractViolation("reconciliation does not exist")
        if not resolution_code:
            raise ContractViolation("resolution_code is required")
        resolved = replace(
            record,
            status=ReconciliationState.RESOLVED,
            resolution_code=resolution_code,
            resolved_at=resolved_at,
        )
        resolved = self._triage.update_reconciliation(resolved)
        RECONCILIATION_OPEN.labels(resolved.run_id).dec()
        self._audit_event(
            run_id=resolved.run_id,
            event_type=AuditEventType.RECONCILIATION_RESOLVED,
            payload={
                "reconciliation_id": str(resolved.reconciliation_id),
                "resolution_code": resolution_code,
            },
            at=resolved_at,
        )
        return resolved


__all__ = ["ControlWriterService"]

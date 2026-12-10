"""Gateway API skeleton: event submission, health, readiness and metrics."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

import uvicorn
from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from immune.adapters.api.demo import create_demo_router
from immune.adapters.api.oidc import (
    OidcSettings,
    OidcVerificationError,
    OidcVerifier,
    Principal,
)
from immune.adapters.api.problems import (
    ApiProblem,
    domain_problem,
    problem_response,
)
from immune.adapters.api.settings import API_VERSION, Settings
from immune.adapters.clock.system import SystemClock
from immune.adapters.db.audit_anchor import (
    InMemoryAuditAnchorRepository,
    PostgresAuditAnchorRepository,
)
from immune.adapters.db.detection import PostgresDetectionAlarmRepository
from immune.adapters.db.engine import create_database_engine, database_ready
from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.db.learning import PostgresLearningRepository
from immune.adapters.db.repositories import PostgresCaseRepository, PostgresStateRepository
from immune.adapters.db.triage import (
    PostgresAuditRepository,
    PostgresTriageRepository,
)
from immune.adapters.db.twin import PostgresTwinRuntimeRepository
from immune.adapters.demo_runtime import scenario_catalog
from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.learning import InMemoryLearningRepository
from immune.adapters.in_memory.repositories import (
    InMemoryCaseRepository,
    InMemoryStateRepository,
    InMemoryTwinRuntimeRepository,
)
from immune.adapters.in_memory.triage import (
    InMemoryAuditRepository,
    InMemoryTriageRepository,
)
from immune.application.audit_anchor import AuditAnchorService
from immune.application.detection import ArtifactRegistry
from immune.application.ingest import EventIngestionService
from immune.application.learning import LearningService
from immune.application.learning_config import load_learning_policy_with_mode
from immune.application.ports import (
    AuditAnchorRepository,
    AuditRepository,
    CaseRecord,
    CaseRepository,
    Cursor,
    DetectionAlarmRepository,
    EventSink,
    EventSource,
    LearningRepository,
    TriageRepository,
    TwinRuntimeRepository,
)
from immune.application.scenario_player import ScenarioControlService
from immune.application.triage import TriageService
from immune.application.triage_config import (
    load_control_policy,
    load_cost_policy,
    load_triage_policy,
    load_valuation_policy,
)
from immune.domain.audit import AnchorStatus
from immune.domain.cases import EvidenceCard
from immune.domain.detection import DetectionAlarm
from immune.domain.errors import DomainError
from immune.domain.events import (
    ActionLevel,
    ActionType,
    OutcomeKind,
    OutcomeReason,
    RejectionReason,
    is_control_event,
    parse_event,
)
from immune.domain.ids import validate_run_id
from immune.domain.learning import (
    AuditLabelRecord,
    AuditSampleRecord,
    CandidateRecord,
    CheckpointRecord,
    FamilyStateRecord,
    FitnessRecord,
    LearningMode,
    SignatureMemoryRecord,
)
from immune.domain.time import format_utc
from immune.domain.triage import (
    ActionTask,
    ApprovalRecord,
    ControlCommandRecord,
    PlanDisposition,
    PlanItem,
    TriagePlan,
)
from immune.observability.logging import bind_context, clear_context, configure_logging, get_logger
from immune.observability.metrics import (
    APPROVALS_DUE,
    AUDIT_ANCHOR_OK,
    DATABASE_UP,
    DETECTION_ACTIVE_ARTIFACT_AGE,
    EVENT_APPEND_LATENCY,
    EVENTS_RECEIVED,
    HTTP_LATENCY,
    HTTP_REQUESTS,
    READY,
    render_metrics,
)

logger = get_logger("immune.api")

READ_ROLES = frozenset({"viewer", "supervisor", "controller", "QA", "manager", "admin"})
CASE_STATUSES = frozenset(
    {
        "OPEN",
        "TRIAGED",
        "AWAITING_APPROVAL",
        "ACTIONED",
        "CLOSED_CONFIRMED",
        "CLOSED_REJECTED",
        "SUPERSEDED",
        "EXPIRED",
    }
)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    plan_id: UUID
    action_level: ActionLevel
    action_type: ActionType
    expected_case_version: int = Field(ge=0)
    reason_code: RejectionReason | None = None


class OutcomeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: OutcomeKind
    reason_code: OutcomeReason | None = None
    source: Literal["human", "sim_operator"] = "human"
    expected_case_version: int = Field(ge=0)


class ReconciliationResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution_code: str = Field(min_length=1, max_length=64)


class AuditLabelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["confirmed", "rejected", "inconclusive"]
    source: Literal["human", "sim_operator"] = "human"


class ReinstateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")


def _encode_case_cursor(case: CaseRecord) -> str:
    payload = {
        "created_at": format_utc(case.created_at or _EPOCH),
        "case_id": str(case.case_id),
    }
    return base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()


def _decode_case_cursor(value: str) -> Cursor:
    try:
        payload = json.loads(base64.urlsafe_b64decode(value.encode()).decode())
        return Cursor(
            created_at=datetime.fromisoformat(str(payload["created_at"]).replace("Z", "+00:00")),
            case_id=UUID(str(payload["case_id"])),
        )
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise ApiProblem(
            422,
            "INVALID_CURSOR",
            "Invalid cursor",
            "The cursor is opaque; use next_cursor from the previous page.",
        ) from exc


def _encode_version_cursor(version: int) -> str:
    return base64.urlsafe_b64encode(json.dumps({"version": version}).encode()).decode()


def _decode_version_cursor(value: str) -> int:
    try:
        payload = json.loads(base64.urlsafe_b64decode(value.encode()).decode())
        version = int(payload["version"])
        if version < 1:
            raise ValueError("version must be positive")
        return version
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise ApiProblem(
            422,
            "INVALID_CURSOR",
            "Invalid cursor",
            "The cursor is opaque; use next_cursor from the previous page.",
        ) from exc


def _encode_offset_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(json.dumps({"offset": offset}).encode()).decode()


def _decode_offset_cursor(value: str) -> int:
    try:
        payload = json.loads(base64.urlsafe_b64decode(value.encode()).decode())
        offset = int(payload["offset"])
        if offset < 0:
            raise ValueError("offset must be non-negative")
        return offset
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise ApiProblem(
            422,
            "INVALID_CURSOR",
            "Invalid cursor",
            "The cursor is opaque; use next_cursor from the previous page.",
        ) from exc


def _validate_run_id(value: str) -> None:
    try:
        validate_run_id(value)
    except ValueError as exc:
        raise ApiProblem(
            422,
            "INVALID_RUN_ID",
            "Invalid run id",
            "The run id does not satisfy the run-id pattern.",
        ) from exc


def _case_summary(case: CaseRecord) -> dict[str, Any]:
    return {
        "case_id": str(case.case_id),
        "run_id": case.run_id,
        "case_key": case.case_key,
        "status": case.status,
        "version": case.version,
        "primary_archetype": case.primary_archetype,
        "provisional_basis": case.provisional_basis,
        "created_at": format_utc(case.created_at or case.first_seen or _EPOCH),
        "episode_count": case.episode_count,
        "severity": f"{case.severity:.6f}" if case.severity is not None else None,
        "priority": f"{case.priority:.6f}" if case.priority is not None else None,
        "action": case.action,
        "execution_mode": case.execution_mode,
        "cooldown_until": format_utc(case.cooldown_until) if case.cooldown_until else None,
        "approval_due_at": format_utc(case.approval_due_at) if case.approval_due_at else None,
    }


def _case_detail(case: CaseRecord) -> dict[str, Any]:
    body = _case_summary(case)
    body.update(
        {
            "resolved_location_id": case.resolved_location_id,
            "parent_case_id": str(case.parent_case_id) if case.parent_case_id else None,
            "first_seen": format_utc(case.first_seen) if case.first_seen else None,
            "last_seen": format_utc(case.last_seen) if case.last_seen else None,
            "approval_ref": str(case.approval_ref) if case.approval_ref else None,
            "approver_role": case.approver_role,
            "evidence_version": case.evidence_version,
            "canonical_state_revision": case.canonical_state_revision,
            "finalized_at": format_utc(case.finalized_at) if case.finalized_at else None,
            "superseded_by_correction_id": (
                str(case.superseded_by_correction_id) if case.superseded_by_correction_id else None
            ),
            "plan_revision_required": case.plan_revision_required,
            "reconciliation_required": case.reconciliation_required,
            "lot_id": case.lot_id,
            "zone_id": case.zone_id,
            "window_start": format_utc(case.window_start) if case.window_start else None,
            "window_end": format_utc(case.window_end) if case.window_end else None,
            "closed_at": format_utc(case.closed_at) if case.closed_at else None,
            "close_reason": case.close_reason,
            "last_plan_id": str(case.last_plan_id) if case.last_plan_id else None,
            "suppression_reason": case.suppression_reason,
            "suppression_expires_at": (
                format_utc(case.suppression_expires_at) if case.suppression_expires_at else None
            ),
            "approval_due_at": (format_utc(case.approval_due_at) if case.approval_due_at else None),
        }
    )
    return body


REJECTION_REASONS = {
    "EVENT_SEQUENCE_CONFLICT": "idempotency_conflict",
    "SUPERSEDES_TARGET_NOT_FOUND": "supersedes_unresolved",
    "CONTROL_CORRECTION_REJECTED": "contract_invalid",
    "UNSUPPORTED_SCHEMA_VERSION": "unsupported_schema_version",
}


def _record_rejection(
    store: Any,
    *,
    run_id: str | None,
    raw: Any,
    reason_code: str,
    http_status: int,
    detail_code: str,
    raw_bytes: bytes,
) -> None:
    recorder = getattr(store, "record_rejection", None)
    if recorder is None:
        return
    source_id = raw.get("source_id") if isinstance(raw, dict) else None
    source_seq = raw.get("source_seq") if isinstance(raw, dict) else None
    recorder(
        run_id=run_id or (str(raw.get("run_id")) if isinstance(raw, dict) else "unknown"),
        source_id=str(source_id) if source_id is not None else None,
        source_seq=int(source_seq) if isinstance(source_seq, int) else None,
        reason_code=reason_code,
        http_status=http_status,
        detail_code=detail_code,
        raw_sha256=hashlib.sha256(raw_bytes).digest(),
    )


def _evidence_item(evidence: EvidenceCard) -> dict[str, Any]:
    return {
        "evidence_id": str(evidence.evidence_id),
        "case_id": str(evidence.case_id),
        "version": evidence.version,
        "created_at": format_utc(evidence.created_at),
        "reason_code": evidence.reason_code.value,
        "state_revision": evidence.state_revision,
        "aggregate_version": evidence.aggregate_version,
        "state_hash": evidence.state_hash,
        "event_ids": [str(event_id) for event_id in evidence.event_ids],
        "feature_window_versions": dict(
            zip(
                (str(value) for value in evidence.feature_window_ids),
                evidence.feature_versions,
                strict=False,
            )
        ),
        "feature_window_ids": [str(value) for value in evidence.feature_window_ids],
        "state_basis": evidence.state_basis,
        "state_hash_version": evidence.state_hash_version,
        "canonical_state_revision": evidence.canonical_state_revision,
        "finalized_at": format_utc(evidence.finalized_at) if evidence.finalized_at else None,
        "obligation_id": str(evidence.obligation_id),
        "gtin": evidence.gtin,
        "location_id": evidence.location_id,
        "lot_id": evidence.lot_id,
        "qty": f"{evidence.qty:.3f}",
        "deadline": format_utc(evidence.deadline),
        "observed_at": format_utc(evidence.observed_at),
        "provisional": evidence.provisional,
        "policy_version": evidence.policy_version,
        "detector": (
            {
                "alarm_id": str(evidence.alarm_id) if evidence.alarm_id else None,
                "family": evidence.detector_family,
                "artifact_id": evidence.detector_artifact_id,
                "feature_schema_version": evidence.feature_schema_version,
                "feature_versions": list(evidence.feature_versions),
                "score": (
                    f"{evidence.detector_score:.6f}"
                    if evidence.detector_score is not None
                    else None
                ),
                "calibrated_probability": (
                    f"{evidence.calibrated_probability:.6f}"
                    if evidence.calibrated_probability is not None
                    else None
                ),
                "baseline_context": evidence.baseline_context,
                "baseline_value": (
                    f"{evidence.baseline_value:.6f}"
                    if evidence.baseline_value is not None
                    else None
                ),
                "shrinkage": f"{evidence.shrinkage:.6f}"
                if evidence.shrinkage is not None
                else None,
                "effective_sample": (
                    f"{evidence.effective_sample:.6f}"
                    if evidence.effective_sample is not None
                    else None
                ),
                "variance_floor": (
                    f"{evidence.variance_floor:.6f}"
                    if evidence.variance_floor is not None
                    else None
                ),
            }
            if evidence.detector_family is not None
            else None
        ),
    }


def _alarm_item(alarm: DetectionAlarm) -> dict[str, Any]:
    result = alarm.result
    return {
        "alarm_id": str(alarm.alarm_id),
        "run_id": alarm.run_id,
        "family": result.family.value,
        "archetype_family": result.archetype_family,
        "reason_code": result.reason_code.value,
        "gtin": result.gtin,
        "location_key": result.location_key,
        "zone_key": result.zone_key,
        "lot_id": result.lot_id,
        "score": f"{result.score:.6f}",
        "threshold": f"{result.threshold:.6f}",
        "calibrated_probability": (
            f"{result.calibrated_probability:.6f}"
            if result.calibrated_probability is not None
            else None
        ),
        "artifact_id": result.artifact_id,
        "feature_schema_version": result.feature_schema_version,
        "feature_window_ids": [str(value) for value in result.feature_window_ids],
        "feature_versions": list(result.feature_versions),
        "context_level": result.context_level,
        "baseline_value": f"{result.baseline_value:.6f}",
        "shrinkage": f"{result.shrinkage:.6f}",
        "effective_sample": f"{result.effective_sample:.6f}",
        "variance_floor": f"{result.variance_floor:.6f}",
        "state_revision": result.state_revision,
        "state_hash": result.state_hash,
        "raised_at": format_utc(alarm.raised_at),
        "provisional": alarm.provisional,
        "opens_case": alarm.opens_case,
        "evidence": alarm.evidence_json(),
    }


def _plan_item_json(item: PlanItem) -> dict[str, Any]:
    return {
        "case_id": str(item.case_id),
        "disposition": item.disposition.value,
        "rank": item.rank,
        "priority": f"{item.priority:.6f}",
        "benefit_cents": item.benefit_cents,
        "adjusted_benefit_cents": item.adjusted_benefit_cents,
        "minutes": item.minutes,
        "action": item.action.value,
        "reason_code": item.reason.value,
        "severity": f"{item.severity:.6f}",
        "probability": f"{item.probability:.6f}",
        "value_at_risk_cents": item.value_at_risk_cents,
        "cost_none_cents": item.cost_none_cents,
        "cost_action_cents": item.cost_action_cents,
        "expires_at": format_utc(item.expires_at),
        "near_tie": item.near_tie,
        "capacity_overrun": item.capacity_overrun,
        "alternatives": [entry.canonical_dict() for entry in item.alternatives],
    }


def _plan_json(plan: TriagePlan) -> dict[str, Any]:
    selected = [item for item in plan.items if item.disposition is PlanDisposition.SELECTED]
    deferred = [item for item in plan.items if item.disposition is PlanDisposition.DEFERRED]
    suppressed = [item for item in plan.items if item.disposition is PlanDisposition.SUPPRESSED]
    return {
        "plan_id": str(plan.plan_id),
        "run_id": plan.run_id,
        "shift_key": plan.shift_key,
        "shift_start": format_utc(plan.shift_start),
        "shift_end": format_utc(plan.shift_end),
        "revision": plan.revision,
        "previous_plan_id": str(plan.previous_plan_id) if plan.previous_plan_id else None,
        "policy_version": plan.policy_version,
        "policy_hash": plan.policy_hash,
        "plan_hash": plan.plan_hash(),
        "capacity_minutes": int(plan.capacity.get("controller_minutes", 0)),
        "capacity": dict(plan.capacity),
        "created_at": format_utc(plan.created_at),
        "selected": [_plan_item_json(item) for item in selected],
        "deferred": [_plan_item_json(item) for item in deferred],
        "suppressed": [_plan_item_json(item) for item in suppressed],
        "items": [_plan_item_json(item) for item in plan.items],
    }


def _approval_json(approval: ApprovalRecord) -> dict[str, Any]:
    return {
        "approval_id": str(approval.approval_id),
        "run_id": approval.run_id,
        "case_id": str(approval.case_id),
        "plan_id": str(approval.plan_id),
        "action": approval.action.value,
        "action_level": approval.action_level.value,
        "action_type": approval.action_type.value,
        "policy_version": approval.policy_version,
        "approved_by_role": approval.approved_by_role,
        "expires_at": format_utc(approval.expires_at),
        "created_at": format_utc(approval.created_at),
    }


def _command_json(command: ControlCommandRecord) -> dict[str, Any]:
    return {
        "command_id": str(command.command_id),
        "run_id": command.run_id,
        "case_id": str(command.case_id),
        "plan_id": str(command.plan_id),
        "approval_id": str(command.approval_id),
        "mode": command.mode.value,
        "action": command.action.value,
        "action_level": command.action_level.value,
        "action_type": command.action_type.value,
        "status": command.state.value,
        "attempts": command.attempts,
        "external_ref": command.external_ref,
        "error_code": command.error_code,
        "created_at": format_utc(command.created_at),
        "reserved_at": (format_utc(command.reserved_at) if command.reserved_at else None),
        "applied_at": format_utc(command.applied_at) if command.applied_at else None,
    }


def _task_json(task: ActionTask) -> dict[str, Any]:
    return {
        "task_id": str(task.task_id),
        "run_id": task.run_id,
        "case_id": str(task.case_id),
        "plan_id": str(task.plan_id),
        "action": task.action.value,
        "assigned_role": task.assigned_role,
        "status": task.status.value,
        "due_at": format_utc(task.due_at),
        "created_at": format_utc(task.created_at),
        "outcome_id": str(task.outcome_id) if task.outcome_id else None,
    }


def _fitness_json(record: FitnessRecord, policy: Any) -> dict[str, Any]:
    return {
        "run_id": record.run_id,
        "family": record.family,
        "artifact_id": record.artifact_id,
        "tp": record.tp,
        "fp": record.fp,
        "support": record.support,
        "excluded": record.excluded,
        "excluded_inconclusive": record.excluded_inconclusive,
        "excluded_duplicate": record.excluded_duplicate,
        "excluded_superseded": record.excluded_superseded,
        "value_tp_cents": record.value_tp_cents,
        "value_fp_cents": record.value_fp_cents,
        "fitness": f"{record.fitness(policy):f}",
        "cost_fitness": f"{record.cost_fitness(policy):f}",
        "last_label_at": (format_utc(record.last_label_at) if record.last_label_at else None),
        "version": record.version,
    }


def _memory_json(record: SignatureMemoryRecord) -> dict[str, Any]:
    return {
        "run_id": record.key.run_id,
        "archetype_family": record.key.archetype_family,
        "sku_family": record.key.sku_family,
        "zone_key": record.key.zone_key,
        "shift_type": record.key.shift_type,
        "detector_family": record.key.detector_family,
        "hit_count": record.hit_count,
        "last_outcome": record.last_outcome.value if record.last_outcome else None,
        "last_outcome_at": (format_utc(record.last_outcome_at) if record.last_outcome_at else None),
        "last_case_id": str(record.last_case_id) if record.last_case_id else None,
        "prefill_action": record.prefill_action,
        "prefill_level": record.prefill_level,
        "severity_uplift": f"{record.severity_uplift:.6f}",
        "version": record.version,
    }


def _checkpoint_json(record: CheckpointRecord) -> dict[str, Any]:
    return {
        "checkpoint_id": str(record.checkpoint_id),
        "run_id": record.run_id,
        "simulated_day": record.simulated_day.isoformat(),
        "status": record.status.value,
        "window_start": format_utc(record.window_start),
        "window_end": format_utc(record.window_end),
        "seed": record.seed,
        "config_hash": record.config_hash,
        "policy_version": record.policy_version,
        "candidates_evaluated": record.candidates_evaluated,
        "summary": dict(record.summary),
        "created_at": format_utc(record.created_at) if record.created_at else None,
        "completed_at": format_utc(record.completed_at) if record.completed_at else None,
        "failure_reason": record.failure_reason,
    }


def _candidate_json(record: CandidateRecord) -> dict[str, Any]:
    return {
        "candidate_id": str(record.candidate_id),
        "checkpoint_id": str(record.checkpoint_id),
        "run_id": record.run_id,
        "family": record.family,
        "base_artifact_id": record.base_artifact_id,
        "candidate_artifact_id": record.candidate_artifact_id,
        "mutation": dict(record.mutation),
        "seed": record.seed,
        "support": record.support,
        "fitness": f"{record.fitness:.6f}",
        "cost_fitness": f"{record.cost_fitness:.6f}",
        "false_positive_rate": f"{record.false_positive_rate:.6f}",
        "compute_seconds": f"{record.compute_seconds:.6f}",
        "decision": record.decision.value,
        "reason_code": record.reason_code.value,
    }


def _audit_sample_json(record: AuditSampleRecord) -> dict[str, Any]:
    return {
        "sample_id": str(record.sample_id),
        "run_id": record.run_id,
        "shift_key": record.shift_key,
        "stratum": record.stratum.canonical_dict(),
        "gtin": record.gtin,
        "location_key": record.location_key,
        "zone_key": record.zone_key,
        "selection_probability": f"{record.selection_probability:.6f}",
        "frame_size": record.frame_size,
        "selected_at": format_utc(record.selected_at),
        "due_at": format_utc(record.due_at),
        "status": record.status.value,
        "owner_role": record.owner_role,
        "label_id": str(record.label_id) if record.label_id else None,
    }


def _audit_label_json(record: AuditLabelRecord) -> dict[str, Any]:
    return {
        "label_id": str(record.label_id),
        "sample_id": str(record.sample_id),
        "run_id": record.run_id,
        "outcome": record.outcome.value,
        "source": record.source,
        "stratum": record.stratum.canonical_dict(),
        "selection_probability": f"{record.selection_probability:.6f}",
        "recorded_at": format_utc(record.recorded_at),
    }


def _family_state_json(record: FamilyStateRecord) -> dict[str, Any]:
    return {
        "run_id": record.run_id,
        "family": record.family,
        "state": record.state.value,
        "active_artifact_id": record.active_artifact_id,
        "precision": f"{record.precision:.6f}" if record.precision is not None else None,
        "evaluations": record.evaluations,
        "reason": record.reason,
        "updated_at": format_utc(record.updated_at) if record.updated_at else None,
        "version": record.version,
    }


class _TraceMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        trace_id = request.headers.get("X-Trace-Id") or str(uuid4())
        request.state.trace_id = trace_id
        bind_context(trace_id=trace_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "http_request_failed",
                extra={"method": request.method, "path": request.url.path},
            )
            clear_context()
            raise
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        elapsed = time.perf_counter() - started
        HTTP_REQUESTS.labels(request.method, route_path, str(response.status_code)).inc()
        HTTP_LATENCY.labels(request.method, route_path).observe(elapsed)
        response.headers["X-Trace-Id"] = trace_id
        logger.info(
            "http_request",
            extra={
                "method": request.method,
                "route": route_path,
                "status": response.status_code,
                "duration_ms": round(elapsed * 1000, 3),
            },
        )
        clear_context()
        return response


def _validate_pilot_environment() -> None:
    """Fail closed before serving when a pilot secret or dependency is absent."""
    required = (
        "IMMUNE_DATABASE_URL",
        "IMMUNE_MAINTENANCE_DATABASE_URL",
        "IMMUNE_AUDIT_DATABASE_URL",
        "IMMUNE_OIDC_ISSUER",
        "IMMUNE_OIDC_AUDIENCE",
        "IMMUNE_WMS_BASE_URL",
        "IMMUNE_SECRET_BACKEND",
    )
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise ValueError("pilot configuration is incomplete: " + ", ".join(missing))
    from immune.adapters.secrets import provider_from_env

    provider = provider_from_env()
    provider.require("wms_token")
    if os.getenv("IMMUNE_SECRET_BACKEND", "env").lower() == "file":
        directory = os.getenv("IMMUNE_SECRET_DIR", "/run/secrets")
        if not os.path.isdir(directory):
            raise ValueError("IMMUNE_SECRET_DIR does not exist")


def create_app(
    settings: Settings | None = None,
    *,
    store: EventSink | EventSource | None = None,
    case_repository: CaseRepository | None = None,
    state_repository: Any | None = None,
    runtime_repository: TwinRuntimeRepository | None = None,
    alarm_repository: DetectionAlarmRepository | None = None,
    triage_repository: TriageRepository | None = None,
    audit_repository: AuditRepository | None = None,
    learning_repository: LearningRepository | None = None,
    learning_mode: LearningMode | None = None,
    learning_policy: Any | None = None,
    clock: Any | None = None,
    oidc_verifier: OidcVerifier | None = None,
    anchor_repository: AuditAnchorRepository | None = None,
    scenario_control: ScenarioControlService | None = None,
) -> FastAPI:
    resolved = settings or Settings.from_env()
    configure_logging(resolved.log_level)
    verifier: OidcVerifier | None = oidc_verifier
    if resolved.auth_mode == "oidc" and verifier is None:
        verifier = OidcVerifier(OidcSettings.from_env())
    if resolved.env == "pilot":
        _validate_pilot_environment()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = None
        if store is not None:
            event_store: Any = store
        elif resolved.database_url:
            engine = create_database_engine(resolved.database_url)
            event_store = PostgresEventStore(engine)
        else:
            event_store = InMemoryEventLog(SystemClock())
        if case_repository is not None:
            cases = case_repository
        elif engine is not None:
            cases = PostgresCaseRepository(engine)
        else:
            cases = InMemoryCaseRepository()
        if state_repository is not None:
            states = state_repository
        elif engine is not None:
            states = PostgresStateRepository(engine)
        else:
            states = InMemoryStateRepository()
        if runtime_repository is not None:
            runtime = runtime_repository
        elif engine is not None:
            runtime = PostgresTwinRuntimeRepository(engine)
        else:
            runtime = InMemoryTwinRuntimeRepository()
        if alarm_repository is not None:
            alarms = alarm_repository
        elif engine is not None:
            alarms = PostgresDetectionAlarmRepository(engine)
        else:
            alarms = InMemoryDetectionAlarmRepository()
        if triage_repository is not None:
            triage = triage_repository
        elif engine is not None:
            triage = PostgresTriageRepository(engine)
        else:
            triage = InMemoryTriageRepository()
        if audit_repository is not None:
            audit = audit_repository
        elif engine is not None:
            audit = PostgresAuditRepository(engine)
        else:
            audit = InMemoryAuditRepository()
        if learning_repository is not None:
            learning = learning_repository
        elif engine is not None:
            learning = PostgresLearningRepository(engine)
        else:
            learning = InMemoryLearningRepository()
        triage_policy = load_triage_policy()
        cost_policy = load_cost_policy()
        control_policy = load_control_policy()
        valuation_policy = load_valuation_policy()
        resolved_clock = clock or SystemClock()
        configured_mode = learning_mode
        if configured_mode is None and resolved.learning_mode is not None:
            configured_mode = LearningMode(resolved.learning_mode)
        resolved_learning_policy = learning_policy or load_learning_policy_with_mode(
            configured_mode
        )
        registry = ArtifactRegistry(alarms)
        learning_service = LearningService(
            repository=learning,
            case_repository=cases,
            triage_repository=triage,
            audit_repository=audit,
            artifact_registry=registry,
            clock=resolved_clock,
            policy=resolved_learning_policy,
            triage_policy=triage_policy,
            cost_policy=cost_policy,
            valuation_policy=valuation_policy,
            mode=configured_mode,
        )
        triage_service = TriageService(
            case_repository=cases,
            triage_repository=triage,
            audit_repository=audit,
            event_sink=event_store,
            clock=resolved_clock,
            triage_policy=triage_policy,
            cost_policy=cost_policy,
            control_policy=control_policy,
            valuation_policy=valuation_policy,
            memory_lookup=lambda case, evidence, shift: learning_service.memory_for_case(
                case, evidence, shift_type=shift
            ),
            outcome_hook=learning_service.record_label,
        )
        if anchor_repository is not None:
            anchors = anchor_repository
        elif engine is not None:
            anchors = PostgresAuditAnchorRepository(engine)
        else:
            anchors = InMemoryAuditAnchorRepository()
        anchor_service = AuditAnchorService(
            audit_repository=audit,
            anchor_repository=anchors,
            clock=resolved_clock,
        )
        control = scenario_control
        if control is None and resolved.env == "demo":
            from immune.adapters.demo_runtime import JsonScenarioStateStore

            control = ScenarioControlService(
                store=JsonScenarioStateStore(resolved.scenario_state_dir),
                clock=resolved_clock,
                audit_repository=audit,
            )
        app.state.settings = resolved
        app.state.engine = engine
        app.state.event_store = event_store
        app.state.case_repository = cases
        app.state.state_repository = states
        app.state.runtime_repository = runtime
        app.state.alarm_repository = alarms
        app.state.triage_repository = triage
        app.state.audit_repository = audit
        app.state.triage_service = triage_service
        app.state.learning_repository = learning
        app.state.learning_service = learning_service
        app.state.learning_policy = resolved_learning_policy
        app.state.clock = resolved_clock
        app.state.oidc_verifier = verifier
        app.state.anchor_repository = anchors
        app.state.audit_anchor_service = anchor_service
        app.state.scenario_control = control
        logger.info(
            "api_started",
            extra={
                "env": resolved.env,
                "auth_mode": resolved.auth_mode,
                "storage": "postgresql" if engine is not None else "in-memory",
            },
        )
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()
            logger.info("api_stopped")

    app = FastAPI(
        title="IMMUNE Gateway",
        version=API_VERSION,
        description=(
            "Phase 0 gateway skeleton. Event submission is strict; control events are "
            "rejected here and must come from the control writer through its own path."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(_TraceMiddleware)
    app.add_middleware(_SecurityHeadersMiddleware, hsts=resolved.require_tls)

    def get_store(request: Request) -> Any:
        return request.app.state.event_store

    def _principal(request: Request) -> Principal:
        mode = request.app.state.settings.auth_mode
        demo_role = request.headers.get("X-Immune-Demo-Role")
        if mode == "oidc":
            if demo_role:
                raise ApiProblem(
                    401,
                    "AUTH_INVALID",
                    "Authentication failed",
                    "Demo role headers are refused in OIDC mode.",
                )
            authorization = request.headers.get("Authorization", "")
            if not authorization.lower().startswith("bearer "):
                raise ApiProblem(
                    401,
                    "AUTH_REQUIRED",
                    "Authentication required",
                    "Send an OIDC bearer token.",
                )
            verifier = request.app.state.oidc_verifier
            if verifier is None:  # pragma: no cover - startup fails closed
                raise ApiProblem(503, "AUTH_NOT_CONFIGURED", "Authentication unavailable", "")
            try:
                return verifier.verify(authorization.split(" ", 1)[1].strip())
            except OidcVerificationError as exc:
                raise ApiProblem(
                    401,
                    exc.code,
                    "Authentication failed",
                    exc.detail,
                ) from exc
        if not demo_role:
            raise ApiProblem(
                401,
                "DEMO_ROLE_REQUIRED",
                "Demo role required",
                "Send X-Immune-Demo-Role. Demo auth is explicit and localhost-only.",
            )
        return Principal(subject="demo", roles=frozenset({demo_role}))

    def _primary_role(principal: Principal) -> str:
        for role in ("admin", "manager", "QA", "controller", "viewer", "supervisor"):
            if role in principal.roles:
                return role
        return sorted(principal.roles)[0]

    def _require_any(request: Request, allowed: frozenset[str]) -> tuple[Principal, str]:
        principal = _principal(request)
        if not (principal.roles & allowed):
            raise ApiProblem(
                403,
                "ROLE_REQUIRED",
                "Role required",
                "The authenticated principal does not hold an allowed role.",
            )
        return principal, _primary_role(principal)

    def require_ingest(request: Request) -> str:
        principal = _principal(request)
        if not (principal.roles & {"ingest", "admin"}):
            raise ApiProblem(
                403,
                "INGEST_ROLE_REQUIRED",
                "Ingest role required",
                "The principal may not submit observations.",
            )
        return "ingest"

    def require_read(request: Request) -> str:
        if request.app.state.settings.auth_mode == "demo" and not request.headers.get(
            "X-Immune-Demo-Role"
        ):
            raise ApiProblem(
                401,
                "DEMO_READ_ROLE_REQUIRED",
                "Demo read role required",
                "Send X-Immune-Demo-Role: viewer (or a triage role).",
            )
        _principal_value, role = _require_any(request, READ_ROLES)
        return role

    def require_triage_role(request: Request) -> str:
        _principal_value, role = _require_any(request, frozenset({"controller", "QA", "manager"}))
        return role

    def require_manager(request: Request) -> str:
        _principal_value, role = _require_any(request, frozenset({"manager"}))
        return role

    def require_controller(request: Request) -> str:
        _principal_value, role = _require_any(request, frozenset({"controller"}))
        return role

    def require_admin(request: Request) -> str:
        _principal_value, role = _require_any(request, frozenset({"admin"}))
        return role

    def require_approver_ref(request: Request) -> str:
        principal = _principal(request)
        if request.app.state.settings.auth_mode == "oidc":
            return principal.subject
        value = request.headers.get("X-Immune-Demo-Approver-Ref")
        if not value:
            raise ApiProblem(
                401,
                "APPROVER_REF_REQUIRED",
                "Approver reference required",
                "Send X-Immune-Demo-Approver-Ref with a pseudonymous reference.",
            )
        if len(value) > 128 or any(character.isspace() for character in value):
            raise ApiProblem(
                422,
                "INVALID_APPROVER_REF",
                "Invalid approver reference",
                "The approver reference must be a single token of at most 128 characters.",
            )
        return value

    def require_idempotency_key(request: Request) -> str:
        value = request.headers.get("Idempotency-Key")
        if not value:
            raise ApiProblem(
                422,
                "IDEMPOTENCY_KEY_REQUIRED",
                "Idempotency key required",
                "Send an Idempotency-Key header for decision and outcome commands.",
            )
        if len(value) > 128:
            raise ApiProblem(
                422,
                "INVALID_IDEMPOTENCY_KEY",
                "Invalid idempotency key",
                "The idempotency key must be at most 128 characters.",
            )
        return value

    @app.exception_handler(ApiProblem)
    async def handle_api_problem(request: Request, exc: ApiProblem) -> JSONResponse:
        return problem_response(
            request,
            status=exc.status,
            code=exc.code,
            title=exc.title,
            detail=exc.detail,
            extra=exc.extra,
        )

    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return domain_problem(request, exc)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            413: "PAYLOAD_TOO_LARGE",
        }.get(exc.status_code, "HTTP_ERROR")
        return problem_response(
            request,
            status=exc.status_code,
            code=code,
            title=str(exc.detail),
            detail=str(exc.detail),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        locations = sorted({".".join(str(part) for part in error["loc"]) for error in exc.errors()})
        return problem_response(
            request,
            status=422,
            code="REQUEST_VALIDATION_ERROR",
            title="Request validation error",
            detail="The request does not satisfy the endpoint contract.",
            extra={"invalid_fields": locations},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error", extra={"path": request.url.path})
        return problem_response(
            request,
            status=500,
            code="INTERNAL_ERROR",
            title="Internal error",
            detail="An unexpected error occurred; the trace id identifies the log entry.",
        )

    @app.get("/healthz", tags=["ops"])
    async def healthz() -> dict[str, str]:
        return {
            "status": "ok",
            "service": resolved.service_name,
            "version": API_VERSION,
            "env": resolved.env,
        }

    @app.get("/readyz", tags=["ops"])
    async def readyz(request: Request) -> Response:
        engine = request.app.state.engine
        if engine is None:
            READY.set(1)
            return JSONResponse({"status": "ready", "storage": "in-memory"})
        ready = await run_in_threadpool(database_ready, engine)
        DATABASE_UP.set(1 if ready else 0)
        READY.set(1 if ready else 0)
        if not ready:
            raise ApiProblem(
                503,
                "NOT_READY",
                "Service not ready",
                "The database is unavailable.",
            )
        return JSONResponse({"status": "ready", "storage": "postgresql"})

    @app.get("/metrics", tags=["ops"])
    async def metrics() -> Response:
        return Response(content=render_metrics(), media_type="text/plain; version=0.0.4")

    @app.post("/v1/events", tags=["ingest"], status_code=202)
    async def submit_event(
        request: Request,
        _: str = Depends(require_ingest),
    ) -> Response:
        content_type = request.headers.get("content-type", "")
        if not content_type.startswith("application/json"):
            raise ApiProblem(
                415,
                "UNSUPPORTED_MEDIA_TYPE",
                "Unsupported media type",
                "Event submission requires application/json.",
            )
        body = await request.body()
        try:
            raw = json.loads(body)
        except (ValueError, UnicodeDecodeError) as exc:
            raise ApiProblem(
                400, "INVALID_JSON", "Invalid JSON", "The request body is not valid JSON."
            ) from exc
        if not isinstance(raw, dict):
            raise ApiProblem(
                422,
                "INVALID_EVENT",
                "Invalid event",
                "The event must be a JSON object.",
            )
        try:
            event = parse_event(raw)
        except ValidationError as exc:
            locations = sorted(
                {
                    ".".join(str(part) for part in error["loc"])
                    for error in exc.errors(include_url=False, include_input=False)
                }
            )
            EVENTS_RECEIVED.labels("unknown", "invalid").inc()
            _record_rejection(
                get_store(request),
                run_id=str(raw.get("run_id")) if isinstance(raw.get("run_id"), str) else None,
                raw=raw,
                reason_code="contract_invalid",
                http_status=422,
                detail_code="INVALID_EVENT",
                raw_bytes=body,
            )
            raise ApiProblem(
                422,
                "INVALID_EVENT",
                "Invalid event",
                "The event does not satisfy the committed event contract.",
                extra={"invalid_fields": locations},
            ) from exc
        if is_control_event(event):
            EVENTS_RECEIVED.labels(str(event.type), "control_rejected").inc()
            _record_rejection(
                get_store(request),
                run_id=event.run_id,
                raw=raw,
                reason_code="control_path_rejected",
                http_status=403,
                detail_code="CONTROL_PATH_REQUIRED",
                raw_bytes=body,
            )
            raise ApiProblem(
                403,
                "CONTROL_PATH_REQUIRED",
                "Control events bypass the public gateway",
                "Control events are written only by the control writer with a bound approval.",
            )
        validate_run_id(event.run_id)
        service = EventIngestionService(get_store(request), get_store(request))
        started = time.perf_counter()
        try:
            result = await run_in_threadpool(service.ingest, event)
        except DomainError as exc:
            _record_rejection(
                get_store(request),
                run_id=event.run_id,
                raw=raw,
                reason_code=REJECTION_REASONS.get(exc.code, "contract_invalid"),
                http_status=exc.http_status,
                detail_code=exc.code,
                raw_bytes=body,
            )
            raise
        EVENT_APPEND_LATENCY.observe(time.perf_counter() - started)
        EVENTS_RECEIVED.labels(
            str(event.type), "duplicate" if result.duplicate else "accepted"
        ).inc()
        body_out = {
            "event_id": str(event.event_id),
            "offset": result.offset,
            "duplicate": result.duplicate,
        }
        return JSONResponse(status_code=200 if result.duplicate else 202, content=body_out)

    @app.get("/v1/cases", tags=["cases"])
    async def list_cases(
        request: Request,
        run_id: str,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = None,
        status: str | None = None,
        archetype_family: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        if status is not None and status not in CASE_STATUSES:
            raise ApiProblem(
                422,
                "INVALID_STATUS",
                "Invalid status",
                "Unknown case status filter.",
            )
        after = _decode_case_cursor(cursor) if cursor else None
        rows = await run_in_threadpool(
            request.app.state.case_repository.list_cases,
            run_id,
            status=status,
            archetype_family=archetype_family,
            after=after,
            limit=limit + 1,
        )
        page = list(rows[:limit])
        next_cursor = _encode_case_cursor(page[-1]) if len(rows) > limit and page else None
        return {"items": [_case_summary(case) for case in page], "next_cursor": next_cursor}

    @app.get("/v1/cases/{case_id}", tags=["cases"])
    async def get_case(
        request: Request,
        case_id: UUID,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        case = await run_in_threadpool(request.app.state.case_repository.get, case_id)
        if case is None:
            raise ApiProblem(404, "CASE_NOT_FOUND", "Case not found", "The case does not exist.")
        return _case_detail(case)

    @app.get("/v1/cases/{case_id}/evidence", tags=["cases"])
    async def list_evidence(
        request: Request,
        case_id: UUID,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        case = await run_in_threadpool(request.app.state.case_repository.get, case_id)
        if case is None:
            raise ApiProblem(404, "CASE_NOT_FOUND", "Case not found", "The case does not exist.")
        after_version = _decode_version_cursor(cursor) if cursor else 0
        rows = await run_in_threadpool(
            request.app.state.case_repository.list_evidence,
            case_id,
            after_version=after_version,
            limit=limit + 1,
        )
        page = list(rows[:limit])
        next_cursor = _encode_version_cursor(page[-1].version) if len(rows) > limit else None
        return {"items": [_evidence_item(card) for card in page], "next_cursor": next_cursor}

    @app.get("/v1/plans", tags=["plans"])
    async def list_plans(
        request: Request,
        run_id: str,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        rows = await run_in_threadpool(
            request.app.state.triage_repository.list_plans,
            run_id,
            after=after,
            limit=limit + 1,
        )
        page = list(rows[:limit])
        next_cursor = _encode_offset_cursor(after + len(page)) if len(rows) > limit else None
        return {"items": [_plan_json(plan) for plan in page], "next_cursor": next_cursor}

    @app.get("/v1/plans/{plan_id}", tags=["plans"])
    async def get_plan(
        request: Request,
        plan_id: UUID,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        plan = await run_in_threadpool(request.app.state.triage_repository.get_plan, plan_id)
        if plan is None:
            raise ApiProblem(404, "PLAN_NOT_FOUND", "Plan not found", "The plan does not exist.")
        return _plan_json(plan)

    @app.get("/v1/cases/{case_id}/tasks", tags=["cases"])
    async def list_case_tasks(
        request: Request,
        case_id: UUID,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        case = await run_in_threadpool(request.app.state.case_repository.get, case_id)
        if case is None:
            raise ApiProblem(404, "CASE_NOT_FOUND", "Case not found", "The case does not exist.")
        rows = await run_in_threadpool(request.app.state.triage_repository.list_tasks, case_id)
        return {"items": [_task_json(task) for task in rows]}

    @app.get("/v1/runs/{run_id}/approvals", tags=["cases"])
    async def list_pending_approvals(
        request: Request,
        run_id: str,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        open_cases = await run_in_threadpool(
            request.app.state.case_repository.list_open, run_id, limit=10_000
        )
        pending = [case for case in open_cases if case.status == "AWAITING_APPROVAL"]
        page = pending[after : after + limit]
        now = request.app.state.clock.now()
        items: list[dict[str, Any]] = []
        for case in page:
            approval = None
            if case.approval_ref is not None:
                approval = await run_in_threadpool(
                    request.app.state.triage_repository.get_approval, case.approval_ref
                )
            if approval is None:
                rows = await run_in_threadpool(
                    request.app.state.triage_repository.list_approvals,
                    run_id,
                    case_id=case.case_id,
                    limit=1,
                )
                approval = rows[0] if rows else None
            if case.last_plan_id is None:
                continue
            plan = await run_in_threadpool(
                request.app.state.triage_repository.get_plan, case.last_plan_id
            )
            if plan is None:
                continue
            plan_item = next(
                (
                    row
                    for row in plan.items
                    if row.case_id == case.case_id and row.disposition is PlanDisposition.SELECTED
                ),
                None,
            )
            if plan_item is None:
                continue
            due_at = case.approval_due_at or (approval.expires_at if approval else now)
            items.append(
                {
                    "approval_id": (str(approval.approval_id) if approval is not None else None),
                    "case_id": str(case.case_id),
                    "case_key": case.case_key,
                    "plan_id": str(plan.plan_id),
                    "plan_revision": plan.revision,
                    "action": plan_item.action.value,
                    "action_level": (approval.action_level.value if approval is not None else None),
                    "action_type": (approval.action_type.value if approval is not None else None),
                    "approved_by_role": (
                        approval.approved_by_role if approval is not None else case.approver_role
                    ),
                    "severity": f"{plan_item.severity:.6f}",
                    "priority": f"{plan_item.priority:.6f}",
                    "probability": f"{plan_item.probability:.6f}",
                    "benefit_cents": plan_item.benefit_cents,
                    "minutes": plan_item.minutes,
                    "approval_due_at": format_utc(due_at),
                    "expires_at": (
                        format_utc(approval.expires_at) if approval is not None else None
                    ),
                    "evidence_version": case.evidence_version,
                }
            )
        APPROVALS_DUE.set(sum(1 for case in pending if (case.approval_due_at or now) < now))
        next_cursor = (
            _encode_offset_cursor(after + len(page)) if len(pending) > after + limit else None
        )
        return {"items": items, "next_cursor": next_cursor}

    @app.get("/v1/approvals/{approval_id}", tags=["cases"])
    async def get_approval(
        request: Request,
        approval_id: UUID,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        approval = await run_in_threadpool(
            request.app.state.triage_repository.get_approval, approval_id
        )
        if approval is None:
            raise ApiProblem(
                404, "APPROVAL_NOT_FOUND", "Approval not found", "The approval does not exist."
            )
        return _approval_json(approval)

    @app.get("/v1/runs/{run_id}/control-commands", tags=["cases"])
    async def list_control_commands(
        request: Request,
        run_id: str,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = None,
        state: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        rows = await run_in_threadpool(
            request.app.state.triage_repository.list_commands,
            run_id,
            states=[state] if state else None,
            after=after,
            limit=limit + 1,
        )
        page = list(rows[:limit])
        next_cursor = _encode_offset_cursor(after + len(page)) if len(rows) > limit else None
        return {"items": [_command_json(row) for row in page], "next_cursor": next_cursor}

    @app.get("/v1/runs/{run_id}/audit", tags=["metrics"])
    async def list_audit_entries(
        request: Request,
        run_id: str,
        limit: int = Query(50, ge=1, le=200),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        rows = await run_in_threadpool(
            request.app.state.audit_repository.list_entries,
            run_id,
            after_seq=after,
            limit=limit + 1,
        )
        page = list(rows[:limit])
        items = [
            {
                "seq": entry.seq,
                "run_id": entry.run_id,
                "event_type": entry.event_type.value,
                "actor_role": entry.actor_role,
                "payload": dict(entry.payload),
                "prev_hash": entry.prev_hash,
                "entry_hash": entry.entry_hash,
                "occurred_at": format_utc(entry.occurred_at),
            }
            for entry in page
        ]
        next_cursor = _encode_offset_cursor(after + len(page)) if len(rows) > limit else None
        return {"items": items, "next_cursor": next_cursor}

    @app.get("/v1/runs/{run_id}/audit/verify", tags=["metrics"])
    async def verify_audit(
        request: Request,
        run_id: str,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        repository = request.app.state.audit_repository
        ok = await run_in_threadpool(repository.verify, run_id)
        head = await run_in_threadpool(repository.head_hash, run_id)
        verification = await run_in_threadpool(
            request.app.state.audit_anchor_service.verify, run_id
        )
        if verification.status is AnchorStatus.MISMATCH:
            try:
                from immune.adapters.db.recovery import PostgresRecoveryRepository
                from immune.application.recovery import RecoveryService
                from immune.domain.recovery import DrillStatus, DrillType

                engine = request.app.state.engine
                if engine is not None:
                    service = RecoveryService(
                        PostgresRecoveryRepository(engine), request.app.state.clock
                    )
                    service.record_drill(
                        run_id=run_id,
                        drill_type=DrillType.AUDIT_ANCHOR,
                        status=DrillStatus.FAIL,
                        reason_code=verification.reason_code,
                        expected_hash=(
                            verification.latest_anchor.head_hash
                            if verification.latest_anchor is not None
                            else None
                        ),
                        actual_hash=verification.current_head_hash,
                        metadata={
                            "anchor_seq": (
                                verification.latest_anchor.anchor_seq
                                if verification.latest_anchor is not None
                                else None
                            )
                        },
                    )
            except Exception:
                logger.exception("audit_anchor_incident_record_failed", extra={"run_id": run_id})
        AUDIT_ANCHOR_OK.set(1 if verification.ok else 0)
        return {
            "run_id": run_id,
            "audit_chain_ok": bool(ok),
            "audit_anchor_ok": (
                verification.ok if verification.status is not AnchorStatus.UNVERIFIED else None
            ),
            "anchor_status": verification.status.value,
            "head_hash": head,
            "latest_anchor": (
                verification.latest_anchor.to_dict()
                if verification.latest_anchor is not None
                else None
            ),
            "anchor_reason": verification.reason_code,
        }

    @app.post("/v1/cases/{case_id}/decision", tags=["cases"], status_code=202)
    async def decide_case(
        request: Request,
        case_id: UUID,
        body: DecisionRequest,
        role: str = Depends(require_triage_role),
        approver_ref: str = Depends(require_approver_ref),
        idempotency_key: str = Depends(require_idempotency_key),
    ) -> dict[str, Any]:
        case, approval, command = await run_in_threadpool(
            request.app.state.triage_service.decide,
            case_id=case_id,
            plan_id=body.plan_id,
            action_level=body.action_level,
            action_type=body.action_type,
            decision=body.decision,
            approver_ref=approver_ref,
            approver_role=role,
            expected_case_version=body.expected_case_version,
            idempotency_key=idempotency_key,
            reason_code=body.reason_code,
        )
        return {
            "case": _case_detail(case),
            "approval": _approval_json(approval) if approval else None,
            "command": _command_json(command) if command else None,
        }

    @app.post("/v1/cases/{case_id}/outcome", tags=["cases"], status_code=202)
    async def record_case_outcome(
        request: Request,
        case_id: UUID,
        body: OutcomeRequest,
        _: str = Depends(require_triage_role),
        idempotency_key: str = Depends(require_idempotency_key),
    ) -> dict[str, Any]:
        case, decision = await run_in_threadpool(
            request.app.state.triage_service.record_outcome,
            case_id=case_id,
            outcome=body.outcome,
            reason_code=body.reason_code,
            source=body.source,
            expected_case_version=body.expected_case_version,
            idempotency_key=idempotency_key,
        )
        return {
            "case": _case_detail(case),
            "decision_id": str(decision.decision_id),
        }

    @app.post("/v1/reconciliations/{reconciliation_id}/resolve", tags=["cases"])
    async def resolve_reconciliation(
        request: Request,
        reconciliation_id: UUID,
        body: ReconciliationResolveRequest,
        _: str = Depends(require_triage_role),
    ) -> dict[str, Any]:
        record = await run_in_threadpool(
            request.app.state.triage_service.resolve_reconciliation,
            reconciliation_id,
            resolution_code=body.resolution_code,
        )
        return {
            "reconciliation_id": str(record.reconciliation_id),
            "status": record.status.value,
            "resolution_code": record.resolution_code,
        }

    @app.get("/v1/runs/{run_id}/watermarks", tags=["metrics"])
    async def get_watermarks(
        request: Request,
        run_id: str,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        runtime = request.app.state.runtime_repository
        state = await run_in_threadpool(runtime.load_run, run_id)
        if not state:
            raise ApiProblem(
                404, "RUN_NOT_FOUND", "Run not found", "The run has no event-time state."
            )
        sources = []
        for source in state.get("sources", []):
            sources.append(
                {
                    "source_id": source["source_id"],
                    "status": source["status"],
                    "last_seen": source.get("last_seen"),
                    "watermark": source.get("source_watermark"),
                    "event_count": source.get("event_count", 0),
                    "lag_seconds": source.get("lag_seconds", 0),
                }
            )
        return {
            "run_id": run_id,
            "global_watermark": state.get("global_watermark"),
            "tick_index": state.get("tick_index", -1),
            "sources": sources,
            "gaps": state.get("gaps", []),
        }

    @app.get("/v1/runs/{run_id}/corrections", tags=["metrics"])
    async def list_corrections(
        request: Request,
        run_id: str,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        runtime = request.app.state.runtime_repository
        state = await run_in_threadpool(runtime.load_run, run_id)
        if not state:
            raise ApiProblem(
                404, "RUN_NOT_FOUND", "Run not found", "The run has no event-time state."
            )
        after = _decode_offset_cursor(cursor) if cursor else 0
        rows = await run_in_threadpool(
            runtime.list_corrections, run_id, after=after, limit=limit + 1
        )
        page = list(rows[:limit])
        next_cursor = _encode_offset_cursor(after + limit) if len(rows) > limit else None
        return {
            "items": [dict(row.canonical_dict()) for row in page],
            "next_cursor": next_cursor,
        }

    @app.get("/v1/runs/{run_id}/alarms", tags=["detection"])
    async def list_alarms(
        request: Request,
        run_id: str,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = None,
        family: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        rows = await run_in_threadpool(
            request.app.state.alarm_repository.list_alarms,
            run_id,
            after=after,
            limit=limit + 1,
            family=family,
        )
        page = list(rows[:limit])
        next_cursor = _encode_offset_cursor(after + len(page)) if len(rows) > limit else None
        return {"items": [_alarm_item(alarm) for alarm in page], "next_cursor": next_cursor}

    @app.get("/v1/runs/{run_id}/detectors", tags=["detection"])
    async def list_detectors(
        request: Request,
        run_id: str,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        repository = request.app.state.alarm_repository
        artifacts = await run_in_threadpool(repository.list_artifacts)
        families = sorted({artifact.family for artifact in artifacts})
        active = []
        for name in families:
            entry = await run_in_threadpool(repository.active_artifact, name, "run")
            if entry is not None:
                active.append(entry.canonical_dict())
                DETECTION_ACTIVE_ARTIFACT_AGE.labels(name, "run").set(
                    max(0.0, (datetime.now(tz=UTC) - entry.updated_at).total_seconds())
                )
        return {
            "run_id": run_id,
            "artifacts": [
                {
                    "artifact_id": artifact.artifact_id,
                    "family": artifact.family,
                    "version": artifact.version,
                    "scope": artifact.scope,
                    "feature_schema_version": artifact.feature_schema_version,
                    "training_manifest_hash": artifact.training_manifest_hash,
                    "training_split": artifact.training_split,
                    "code_version": artifact.code_version,
                    "created_at": (
                        format_utc(artifact.created_at) if artifact.created_at else None
                    ),
                }
                for artifact in artifacts
            ],
            "active": active,
        }

    @app.get("/v1/runs/{run_id}/metrics", tags=["metrics"])
    async def get_run_metrics(
        request: Request,
        run_id: str,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        repository = request.app.state.case_repository
        runtime = request.app.state.runtime_repository
        events = await run_in_threadpool(_event_count, request.app.state.event_store, run_id)
        open_cases = await run_in_threadpool(
            repository.count,
            run_id,
            statuses=["OPEN", "TRIAGED", "AWAITING_APPROVAL", "ACTIONED"],
        )
        closed_cases = await run_in_threadpool(
            repository.count, run_id, statuses=["CLOSED_CONFIRMED", "CLOSED_REJECTED"]
        )
        if events == 0 and open_cases == 0 and closed_cases == 0:
            raise ApiProblem(404, "RUN_NOT_FOUND", "Run not found", "The run has no events.")
        engine = request.app.state.engine
        audit_ok = True
        if engine is not None:
            audit_ok = await run_in_threadpool(_audit_chain_ok, engine, run_id)
        metrics = None
        loader = getattr(runtime, "load_run_metrics", None)
        if loader is not None:
            metrics = await run_in_threadpool(loader, run_id)
        if metrics is None:
            metrics = await run_in_threadpool(
                request.app.state.state_repository.load_run_metrics, run_id
            )
        body: dict[str, Any] = {
            "run_id": run_id,
            "events_ingested": events,
            "cases_open": open_cases,
            "cases_closed": closed_cases,
            "audit_chain_ok": audit_ok,
        }
        if metrics is not None:
            body.update(
                {
                    "processing_latency_p95_ms": metrics.processing_latency_p95_ms,
                    "events_processed": metrics.events_processed,
                    "events_live_updated": metrics.events_live_updated,
                    "finalization_lag_p50_ms": metrics.finalization_lag_p50_ms,
                    "finalization_lag_p95_ms": metrics.finalization_lag_p95_ms,
                    "watermark_age_seconds": metrics.watermark_age_seconds,
                    "correction_count": metrics.correction_count,
                    "replay_length": metrics.replay_length,
                    "snapshot_age_seconds": metrics.snapshot_age_seconds,
                    "notify_fallbacks": metrics.notify_fallbacks,
                    "open_gaps": metrics.open_gaps,
                    "dead_letter_depth": metrics.dead_letter_depth,
                    "state_revision": metrics.state_revision,
                    "state_hash_version": metrics.state_hash_version,
                }
            )
        return body

    @app.get("/v1/runs/{run_id}/learning/status", tags=["learning"])
    async def learning_status(
        request: Request,
        run_id: str,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        service = request.app.state.learning_service
        return {
            "run_id": run_id,
            "mode": service.mode.value,
            "policy_version": service.policy.policy_version,
            "config_hash": service.policy.config_hash,
            "learning_enabled": service.enabled(),
        }

    @app.get("/v1/runs/{run_id}/learning/fitness", tags=["learning"])
    async def learning_fitness(
        request: Request,
        run_id: str,
        limit: int = Query(50, ge=1, le=200),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        service = request.app.state.learning_service
        rows = await run_in_threadpool(request.app.state.learning_repository.list_fitness, run_id)
        page = list(rows[after : after + limit])
        next_cursor = (
            _encode_offset_cursor(after + len(page)) if len(rows) > after + limit else None
        )
        return {
            "items": [_fitness_json(row, service.policy.fitness) for row in page],
            "next_cursor": next_cursor,
        }

    @app.get("/v1/runs/{run_id}/learning/memory", tags=["learning"])
    async def learning_memory(
        request: Request,
        run_id: str,
        limit: int = Query(50, ge=1, le=200),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        rows = await run_in_threadpool(
            request.app.state.learning_repository.list_memory,
            run_id,
            limit=after + limit + 1,
        )
        page = list(rows[after : after + limit])
        next_cursor = (
            _encode_offset_cursor(after + len(page)) if len(rows) > after + limit else None
        )
        return {"items": [_memory_json(row) for row in page], "next_cursor": next_cursor}

    @app.get("/v1/runs/{run_id}/learning/checkpoints", tags=["learning"])
    async def learning_checkpoints(
        request: Request,
        run_id: str,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        rows = await run_in_threadpool(
            request.app.state.learning_repository.list_checkpoints,
            run_id,
            limit=after + limit + 1,
        )
        page = list(rows[after : after + limit])
        next_cursor = (
            _encode_offset_cursor(after + len(page)) if len(rows) > after + limit else None
        )
        return {"items": [_checkpoint_json(row) for row in page], "next_cursor": next_cursor}

    @app.get("/v1/runs/{run_id}/learning/checkpoints/{checkpoint_id}", tags=["learning"])
    async def learning_checkpoint(
        request: Request,
        run_id: str,
        checkpoint_id: UUID,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        checkpoint = await run_in_threadpool(
            request.app.state.learning_repository.get_checkpoint, checkpoint_id
        )
        if checkpoint is None or checkpoint.run_id != run_id:
            raise ApiProblem(
                404,
                "CHECKPOINT_NOT_FOUND",
                "Checkpoint not found",
                "The checkpoint does not exist.",
            )
        candidates = await run_in_threadpool(
            request.app.state.learning_repository.list_candidates, checkpoint_id
        )
        body = _checkpoint_json(checkpoint)
        body["candidates"] = [_candidate_json(row) for row in candidates]
        return body

    @app.get("/v1/runs/{run_id}/learning/audits", tags=["learning"])
    async def learning_audits(
        request: Request,
        run_id: str,
        shift_key: str | None = None,
        limit: int = Query(100, ge=1, le=500),
        cursor: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        after = _decode_offset_cursor(cursor) if cursor else 0
        samples = await run_in_threadpool(
            request.app.state.learning_repository.list_audit_samples,
            run_id,
            shift_key=shift_key,
            limit=after + limit + 1,
        )
        labels = await run_in_threadpool(
            request.app.state.learning_repository.list_audit_labels,
            run_id,
            shift_key=shift_key,
            limit=5000,
        )
        by_sample = {row.sample_id: row for row in labels}
        page = list(samples[after : after + limit])
        items = []
        for sample in page:
            body = _audit_sample_json(sample)
            label = by_sample.get(sample.sample_id)
            body["label"] = _audit_label_json(label) if label else None
            items.append(body)
        next_cursor = (
            _encode_offset_cursor(after + len(page)) if len(samples) > after + limit else None
        )
        return {"items": items, "next_cursor": next_cursor}

    @app.get("/v1/runs/{run_id}/learning/report", tags=["learning"])
    async def learning_report(
        request: Request,
        run_id: str,
        shift_key: str | None = None,
        _: str = Depends(require_read),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        service = request.app.state.learning_service
        repository = request.app.state.learning_repository
        now = request.app.state.clock.now()
        fitness = await run_in_threadpool(service.fitness_report, run_id)
        memory = await run_in_threadpool(repository.list_memory, run_id, limit=1000)
        checkpoints = await run_in_threadpool(repository.list_checkpoints, run_id, limit=1000)
        families = await run_in_threadpool(repository.list_family_states, run_id)
        censoring = await run_in_threadpool(service.censoring_report, run_id, at=now)
        credits = await run_in_threadpool(repository.list_credits, run_id, limit=100_000)
        confirmed = {
            row.outcome_id
            for row in credits
            if row.outcome.value == "confirmed" and row.role.value == "highest_pi"
        }
        body: dict[str, Any] = {
            "run_id": run_id,
            "mode": service.mode.value,
            "policy_version": service.policy.policy_version,
            "config_hash": service.policy.config_hash,
            "fitness": fitness,
            "memory": [_memory_json(row) for row in memory],
            "checkpoints": [_checkpoint_json(row) for row in checkpoints],
            "families": [_family_state_json(row) for row in families],
            "censoring": censoring.to_dict(),
            "labels": {
                "confirmed": len(confirmed),
                "truth_rejected": 0,
            },
        }
        if shift_key is not None:
            report = await run_in_threadpool(
                service.audit_report,
                run_id,
                shift_key=shift_key,
                detected_true_positives=len(confirmed),
            )
            body["audit"] = report.to_dict()
        return body

    @app.post(
        "/v1/runs/{run_id}/learning/checkpoints/{checkpoint_id}/rollback",
        tags=["learning"],
        status_code=202,
    )
    async def learning_rollback(
        request: Request,
        run_id: str,
        checkpoint_id: UUID,
        role: str = Depends(require_manager),
        idempotency_key: str = Depends(require_idempotency_key),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        result = await run_in_threadpool(
            request.app.state.learning_service.rollback_checkpoint,
            run_id,
            checkpoint_id,
            actor_role=role,
            idempotency_key=idempotency_key,
        )
        return result

    @app.post(
        "/v1/runs/{run_id}/learning/families/{family}/reinstate",
        tags=["learning"],
    )
    async def learning_reinstate(
        request: Request,
        run_id: str,
        family: str,
        body: ReinstateRequest,
        role: str = Depends(require_manager),
        idempotency_key: str = Depends(require_idempotency_key),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        record = await run_in_threadpool(
            request.app.state.learning_service.reinstate_family,
            run_id,
            family,
            reason=body.reason,
            actor_role=role,
            idempotency_key=idempotency_key,
        )
        return _family_state_json(record)

    @app.post("/v1/runs/{run_id}/learning/audits/{sample_id}/label", tags=["learning"])
    async def learning_audit_label(
        request: Request,
        run_id: str,
        sample_id: UUID,
        body: AuditLabelRequest,
        role: str = Depends(require_controller),
        idempotency_key: str = Depends(require_idempotency_key),
    ) -> dict[str, Any]:
        _validate_run_id(run_id)
        sample = await run_in_threadpool(
            request.app.state.learning_repository.get_audit_sample, sample_id
        )
        if sample is None or sample.run_id != run_id:
            raise ApiProblem(
                404, "AUDIT_NOT_FOUND", "Audit sample not found", "The audit sample does not exist."
            )
        label = await run_in_threadpool(
            request.app.state.learning_service.record_audit_label,
            sample_id,
            outcome=OutcomeKind(body.outcome),
            source=body.source,
        )
        return _audit_label_json(label)

    if resolved.env == "demo":
        app.include_router(
            create_demo_router(
                control_provider=lambda: getattr(app.state, "scenario_control", None),
                catalog=lambda: scenario_catalog(resolved.scenario_dir),
                require_admin=require_admin,
                require_idempotency=require_idempotency_key,
            )
        )
    return app


class _SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: Any, *, hsts: bool = False) -> None:
        super().__init__(app)
        self._hsts = hsts

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; form-action 'self'; frame-ancestors 'none'",
        )
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        if self._hsts:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
            )
        return response


def _event_count(store: Any, run_id: str) -> int:
    counter = getattr(store, "count_events", None)
    if counter is not None:
        return int(counter(run_id))
    return int(store.head(run_id))


def _audit_chain_ok(engine: Any, run_id: str) -> bool:
    try:
        with engine.connect() as connection:
            value = connection.exec_driver_sql(
                "SELECT audit.verify_chain(%s)", (run_id,)
            ).scalar_one()
        return bool(value)
    except Exception:
        return False


app = create_app()


def run() -> None:
    host = os.getenv("IMMUNE_API_HOST", "0.0.0.0")
    port = int(os.getenv("IMMUNE_API_PORT", "8000"))
    uvicorn.run(
        "immune.adapters.api.main:app",
        host=host,
        port=port,
        log_config=None,
        access_log=False,
    )

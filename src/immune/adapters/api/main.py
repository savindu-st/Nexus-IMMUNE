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
from typing import Any
from uuid import UUID, uuid4

import uvicorn
from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from immune.adapters.api.problems import (
    ApiProblem,
    domain_problem,
    problem_response,
)
from immune.adapters.api.settings import API_VERSION, Settings
from immune.adapters.clock.system import SystemClock
from immune.adapters.db.detection import PostgresDetectionAlarmRepository
from immune.adapters.db.engine import create_database_engine, database_ready
from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.db.repositories import PostgresCaseRepository, PostgresStateRepository
from immune.adapters.db.twin import PostgresTwinRuntimeRepository
from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import (
    InMemoryCaseRepository,
    InMemoryStateRepository,
    InMemoryTwinRuntimeRepository,
)
from immune.application.ingest import EventIngestionService
from immune.application.ports import (
    CaseRecord,
    CaseRepository,
    Cursor,
    DetectionAlarmRepository,
    EventSink,
    EventSource,
    TwinRuntimeRepository,
)
from immune.domain.cases import EvidenceCard
from immune.domain.detection import DetectionAlarm
from immune.domain.errors import DomainError
from immune.domain.events import is_control_event, parse_event
from immune.domain.ids import validate_run_id
from immune.domain.time import format_utc
from immune.observability.logging import bind_context, clear_context, configure_logging, get_logger
from immune.observability.metrics import (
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

READ_ROLES = frozenset({"viewer", "controller", "QA", "manager", "admin"})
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
            400,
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
            400,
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
            400,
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


def create_app(
    settings: Settings | None = None,
    *,
    store: EventSink | EventSource | None = None,
    case_repository: CaseRepository | None = None,
    state_repository: Any | None = None,
    runtime_repository: TwinRuntimeRepository | None = None,
    alarm_repository: DetectionAlarmRepository | None = None,
) -> FastAPI:
    resolved = settings or Settings.from_env()
    configure_logging(resolved.log_level)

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
        app.state.settings = resolved
        app.state.engine = engine
        app.state.event_store = event_store
        app.state.case_repository = cases
        app.state.state_repository = states
        app.state.runtime_repository = runtime
        app.state.alarm_repository = alarms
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

    def get_store(request: Request) -> Any:
        return request.app.state.event_store

    def require_ingest(request: Request) -> str:
        mode = request.app.state.settings.auth_mode
        if mode == "oidc":
            raise ApiProblem(
                503,
                "AUTH_NOT_CONFIGURED",
                "Authentication is not configured",
                "OIDC authentication lands with the pilot; this deployment is demo-only.",
            )
        role = request.headers.get("X-Immune-Demo-Role")
        if role != "ingest":
            raise ApiProblem(
                401,
                "DEMO_ROLE_REQUIRED",
                "Demo role required",
                "Send X-Immune-Demo-Role: ingest. Demo auth is explicit and localhost-only.",
            )
        return role

    def require_read(request: Request) -> str:
        mode = request.app.state.settings.auth_mode
        if mode == "oidc":
            raise ApiProblem(
                503,
                "AUTH_NOT_CONFIGURED",
                "Authentication is not configured",
                "OIDC authentication lands with the pilot; this deployment is demo-only.",
            )
        role = request.headers.get("X-Immune-Demo-Role")
        if role not in READ_ROLES:
            raise ApiProblem(
                401,
                "DEMO_READ_ROLE_REQUIRED",
                "Demo read role required",
                "Send X-Immune-Demo-Role: viewer (or a triage role).",
            )
        return role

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
        )
        page = list(rows[:limit])
        if family is not None:
            page = [row for row in page if row.result.family.value == family]
        next_cursor = _encode_offset_cursor(after + limit) if len(rows) > limit else None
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

    return app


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

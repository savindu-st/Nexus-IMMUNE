"""Gateway API skeleton: event submission, health, readiness and metrics."""

from __future__ import annotations

import json
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import uvicorn
from fastapi import Depends, FastAPI, Request, Response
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
from immune.adapters.db.engine import create_database_engine, database_ready
from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.application.ingest import EventIngestionService
from immune.application.ports import EventSink, EventSource
from immune.domain.errors import DomainError
from immune.domain.events import is_control_event, parse_event
from immune.domain.ids import validate_run_id
from immune.observability.logging import bind_context, clear_context, configure_logging, get_logger
from immune.observability.metrics import (
    DATABASE_UP,
    EVENT_APPEND_LATENCY,
    EVENTS_RECEIVED,
    HTTP_LATENCY,
    HTTP_REQUESTS,
    READY,
    render_metrics,
)

logger = get_logger("immune.api")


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
        app.state.settings = resolved
        app.state.engine = engine
        app.state.event_store = event_store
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
            raise ApiProblem(
                422,
                "INVALID_EVENT",
                "Invalid event",
                "The event does not satisfy the committed event contract.",
                extra={"invalid_fields": locations},
            ) from exc
        if is_control_event(event):
            EVENTS_RECEIVED.labels(str(event.type), "control_rejected").inc()
            raise ApiProblem(
                403,
                "CONTROL_PATH_REQUIRED",
                "Control events bypass the public gateway",
                "Control events are written only by the control writer with a bound approval.",
            )
        validate_run_id(event.run_id)
        service = EventIngestionService(get_store(request), get_store(request))
        started = time.perf_counter()
        result = await run_in_threadpool(service.ingest, event)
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

    return app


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

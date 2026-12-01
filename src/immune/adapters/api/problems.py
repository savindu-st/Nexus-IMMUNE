"""RFC 7807 ``application/problem+json`` responses with a stable ``code`` and ``trace_id``."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from immune.domain.errors import DomainError

PROBLEM_BASE = "https://immune.local/problems/"


class ApiProblem(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str,
        *,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.extra = extra or {}


def problem_response(
    request: Request,
    *,
    status: int,
    code: str,
    title: str,
    detail: str,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", None)
    body: dict[str, Any] = {
        "type": PROBLEM_BASE + code.lower().replace("_", "-"),
        "title": title,
        "status": status,
        "detail": detail,
        "instance": request.url.path,
        "code": code,
        "trace_id": trace_id,
    }
    if extra:
        body.update(extra)
    return JSONResponse(
        status_code=status,
        content=body,
        media_type="application/problem+json",
        headers={"X-Trace-Id": trace_id} if trace_id else None,
    )


def domain_problem(request: Request, error: DomainError) -> JSONResponse:
    return problem_response(
        request,
        status=error.http_status,
        code=error.code,
        title=error.code.replace("_", " ").title(),
        detail=error.message,
    )

"""Structured JSON logging with correlation fields and a PII-safe surface.

Logs carry ``trace_id``, ``run_id``, ``source_id``, ``case_id`` and ``event_id``. They never
carry event payloads, free text, operator/employee/user/device identifiers or secrets.
Correlation values are set through context variables so a request or worker loop does not
have to thread them through every call.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Mapping
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

_ALLOWED_CONTEXT = ("trace_id", "run_id", "source_id", "case_id", "event_id")
_context: dict[str, ContextVar[str | None]] = {
    name: ContextVar(name, default=None) for name in _ALLOWED_CONTEXT
}

FORBIDDEN_KEY_PATTERN = re.compile(
    r"(?:^|_)(?:operator|employee|user|device)_id$|"
    r"^(?:note|notes|annotation|free_text|comment|description)$",
    re.IGNORECASE,
)

_REDACTED = "[REDACTED]"


def bind_context(**values: str | None) -> None:
    for key, value in values.items():
        if key not in _context:
            raise ValueError(f"unsupported log context field: {key}")
        _context[key].set(value)


def clear_context() -> None:
    for variable in _context.values():
        variable.set(None)


def find_forbidden_keys(value: Any, *, path: str = "$") -> list[str]:
    """Return JSON paths whose keys are forbidden (used by privacy tests and CI)."""
    findings: list[str] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_path = f"{path}.{key}"
            if FORBIDDEN_KEY_PATTERN.search(str(key)):
                findings.append(key_path)
            findings.extend(find_forbidden_keys(item, path=key_path))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            findings.extend(find_forbidden_keys(item, path=f"{path}[{index}]"))
    return findings


def _redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            key: (_REDACTED if FORBIDDEN_KEY_PATTERN.search(str(key)) else _redact(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name in _ALLOWED_CONTEXT:
            value = _context[name].get()
            if value is not None:
                payload[name] = value
        for key, value in record.__dict__.items():
            if key in {
                "name",
                "msg",
                "args",
                "levelname",
                "levelno",
                "pathname",
                "filename",
                "module",
                "exc_info",
                "exc_text",
                "stack_info",
                "lineno",
                "funcName",
                "created",
                "msecs",
                "relativeCreated",
                "thread",
                "threadName",
                "processName",
                "process",
                "taskName",
            }:
                continue
            if key.startswith("_"):
                continue
            payload[key] = value
        payload = _redact(payload)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, separators=(",", ":"), default=str, sort_keys=True)


def configure_logging(level: str = "INFO", *, stream: Any = None) -> None:
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    # Uvicorn access logs duplicate our request log; keep errors only.
    logging.getLogger("uvicorn.access").disabled = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)

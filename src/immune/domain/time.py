"""Time primitives.

All event timestamps are timezone-aware UTC. Domain code never reads the wall clock:
the ``Clock`` port is injected by the application layer.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

UTC_TZ = UTC


def ensure_utc(value: datetime) -> datetime:
    """Return ``value`` normalized to UTC, rejecting naive or non-UTC timestamps."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    if value.utcoffset() != timedelta(0):
        raise ValueError("timestamp must be UTC (offset 00:00)")
    return value.astimezone(UTC_TZ)


def parse_utc(text: str) -> datetime:
    """Parse an ISO-8601 timestamp and require UTC."""
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"invalid ISO-8601 timestamp: {text!r}") from exc
    return ensure_utc(parsed)


def format_utc(value: datetime) -> str:
    """Format a UTC timestamp canonically.

    Canonical form is ``YYYY-MM-DDTHH:MM:SSZ`` with an optional fractional part,
    trailing zeros removed. This is the form used in canonical JSON and hashes.
    """
    normalized = ensure_utc(value)
    base = normalized.strftime("%Y-%m-%dT%H:%M:%S")
    if normalized.microsecond:
        fraction = f"{normalized.microsecond:06d}".rstrip("0")
        return f"{base}.{fraction}Z"
    return f"{base}Z"

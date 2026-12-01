"""Identifier primitives.

* Live events use UUIDv7 (RFC 9562): time-ordered, unique, no personal data.
* Simulated events use UUIDv5 over ``(run_id, source_id, source_seq)`` so a deterministic
  replay produces the same IDs.
* ``run_id`` and ``source_id`` are logical names, never people or devices.

The UUIDv5 namespace is a constant so independent processes and machines agree.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from uuid import UUID, uuid5

#: Fixed namespace for simulated event IDs. Changing it breaks replay; it is part of the
#: determinism contract (ADR-0004).
SIMULATED_EVENT_NAMESPACE = UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")

RUN_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
SOURCE_ID_PATTERN = r"^[a-z][a-z0-9._-]{0,63}$"
HMAC_REF_PATTERN = r"^hmac-sha256:[0-9a-f]{64}$"
POLICY_VERSION_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"
LOCATION_ID_PATTERN = r"^[A-Z0-9][A-Z0-9._-]{0,63}$"
LOT_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
SERIAL_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
GTIN_PATTERN = r"^[0-9]{8,14}$"

_RUN_ID_RE = re.compile(RUN_ID_PATTERN)
_SOURCE_ID_RE = re.compile(SOURCE_ID_PATTERN)


def validate_run_id(value: str) -> str:
    if not _RUN_ID_RE.fullmatch(value):
        raise ValueError(f"invalid run_id: {value!r}")
    return value


def validate_source_id(value: str) -> str:
    if not _SOURCE_ID_RE.fullmatch(value):
        raise ValueError(f"invalid source_id: {value!r}")
    return value


def uuid7(timestamp_ms: int | None = None) -> UUID:
    """Return an RFC 9562 UUIDv7.

    ``timestamp_ms`` exists for tests; production code passes ``None`` and gets the
    current wall-clock millisecond. The random bits come from ``os.urandom``.
    """
    millis = int(time.time() * 1000) if timestamp_ms is None else timestamp_ms
    if not 0 <= millis < (1 << 48):
        raise ValueError("timestamp_ms must fit in 48 bits")
    rand_a = int.from_bytes(os.urandom(2), "big") & 0x0FFF
    rand_b = int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)
    value = (millis << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return UUID(int=value)


def uuid7_timestamp(value: UUID) -> int:
    """Extract the millisecond timestamp from a UUIDv7 (test/support helper)."""
    if value.version != 7:
        raise ValueError("not a UUIDv7")
    return value.int >> 80


def simulated_event_id(run_id: str, source_id: str, source_seq: int) -> UUID:
    """Deterministic UUIDv5 for simulated events."""
    validate_run_id(run_id)
    validate_source_id(source_id)
    if source_seq < 0:
        raise ValueError("source_seq must be non-negative")
    return uuid5(SIMULATED_EVENT_NAMESPACE, f"{run_id}:{source_id}:{source_seq}")


@dataclass(frozen=True, slots=True, order=True)
class EventId:
    """A validated event identifier."""

    value: UUID

    @classmethod
    def parse(cls, raw: str | UUID) -> EventId:
        try:
            return cls(UUID(str(raw)))
        except ValueError as exc:
            raise ValueError(f"invalid event_id: {raw!r}") from exc

    def __str__(self) -> str:
        return str(self.value)

"""Canonical JSON and hashing (RFC 8785 JCS + SHA-256).

Hash scope is documented in ADR-0004 and ``docs/determinism.md``:

=============  ==========================================  =========================
Hash           Inputs                                      Excludes
=============  ==========================================  =========================
event          the full producer event                      ``ingested_at``, wall clock
state          canonical aggregate fields                   ``updated_at``,
                                                            ``live_updated_at``
action log     finalized cases, tasks, approvals, control   wall-clock fields;
               commands, outcomes and evidence              provisional records
audit entry    previous hash plus canonical audit payload   nothing in the payload
=============  ==========================================  =========================

No floats are allowed in hashed records. Decimal, UUID and timestamp conversion is
normalized here so two processes cannot disagree about spelling.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

import rfc8785
from pydantic import BaseModel

from immune.domain.errors import ContractViolation
from immune.domain.time import format_utc

GENESIS_HASH: bytes = b"\x00" * 32

EVENT_EXCLUDED_FIELDS = frozenset({"ingested_at", "live_updated_at", "arrival_offset"})
STATE_EXCLUDED_FIELDS = frozenset({"updated_at", "live_updated_at"})
ACTION_LOG_EXCLUDED_FIELDS = frozenset(
    {
        "ingested_at",
        "updated_at",
        "live_updated_at",
        "created_at",
        "reserved_at",
        "consumed_at",
        "archived_at",
        "verified_at",
    }
)


def to_jsonable(value: Any) -> Any:
    """Convert domain values to JSON-compatible values accepted by JCS.

    Floats are converted for RFC 8785 vector tests, but the hashing entry points call
    ``_assert_no_floats`` first: hashed domain records use Decimal or integer cents, never
    binary floating point. Bytes are rejected because their canonical encoding is
    ambiguous; callers hex-encode hashes explicitly.
    """
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, Decimal):
        return f"{value:f}"
    if isinstance(value, datetime):
        return format_utc(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, BaseModel):
        return to_jsonable(value.model_dump(mode="python", exclude_none=True))
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        raise ContractViolation("sets cannot appear in hashed records; use a sorted list")
    if isinstance(value, (bytes, bytearray)):
        raise ContractViolation("raw bytes cannot appear in canonical JSON; hex-encode them")
    raise ContractViolation(f"unsupported value in hashed record: {type(value).__name__}")


def canonical_json(value: Any) -> bytes:
    """Return RFC 8785 JCS bytes for ``value``."""
    return rfc8785.dumps(to_jsonable(value))


def _assert_no_floats(value: Any, *, path: str = "$") -> None:
    if isinstance(value, float):
        raise ContractViolation(f"floats cannot appear in hashed records: {path}")
    if isinstance(value, Mapping):
        for key, item in value.items():
            _assert_no_floats(item, path=f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _assert_no_floats(item, path=f"{path}[{index}]")


def _assert_hashable(value: Any) -> None:
    """Reject floats wherever they could enter a canonical hash."""
    _assert_no_floats(to_jsonable(value))


def strip_fields(value: Any, excluded: frozenset[str]) -> Any:
    """Recursively drop excluded keys from mappings and model dumps."""
    if isinstance(value, BaseModel):
        return strip_fields(value.model_dump(mode="python", exclude_none=True), excluded)
    if isinstance(value, Mapping):
        return {
            key: strip_fields(item, excluded) for key, item in value.items() if key not in excluded
        }
    if isinstance(value, (list, tuple)):
        return [strip_fields(item, excluded) for item in value]
    return value


def sha256_bytes(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def event_canonical_dict(event: BaseModel | Mapping[str, Any]) -> dict[str, Any]:
    payload = (
        event.model_dump(mode="python", exclude_none=True)
        if isinstance(event, BaseModel)
        else dict(event)
    )
    cleaned = strip_fields(payload, EVENT_EXCLUDED_FIELDS)
    if not isinstance(cleaned, dict):
        raise ContractViolation("event canonical form must be a mapping")
    # A producer that sends an explicit null and one that omits an optional field produce
    # the same canonical event. Required nullable fields are normalized the same way.
    return {key: value for key, value in cleaned.items() if value is not None}


def event_hash(event: BaseModel | Mapping[str, Any]) -> bytes:
    """SHA-256 of the canonical producer event."""
    payload = event_canonical_dict(event)
    _assert_hashable(payload)
    return sha256_bytes(canonical_json(payload))


def state_hash(aggregate_fields: Mapping[str, Any]) -> bytes:
    """SHA-256 of canonical aggregate fields, excluding wall-clock fields."""
    cleaned = strip_fields(aggregate_fields, STATE_EXCLUDED_FIELDS)
    if not isinstance(cleaned, dict):
        raise ContractViolation("state canonical form must be a mapping")
    _assert_hashable(cleaned)
    return sha256_bytes(canonical_json(cleaned))


def action_log_hash(records: Iterable[Mapping[str, Any]]) -> bytes:
    """SHA-256 of an ordered, finalized action log with wall-clock fields removed.

    Callers pass records in canonical order and exclude provisional records. The hash is
    over the list, so order matters.
    """
    cleaned: list[Any] = []
    for record in records:
        stripped = strip_fields(record, ACTION_LOG_EXCLUDED_FIELDS)
        if not isinstance(stripped, dict):
            raise ContractViolation("action-log records must be mappings")
        cleaned.append(stripped)
    _assert_hashable(cleaned)
    return sha256_bytes(canonical_json(cleaned))


def audit_entry_hash(previous_hash: bytes, payload: bytes) -> bytes:
    """SHA-256 over ``previous_hash || canonical_audit_payload``."""
    if len(previous_hash) != 32:
        raise ContractViolation("previous_hash must be 32 bytes")
    return sha256_bytes(previous_hash + payload)


def hash_to_hex(value: bytes) -> str:
    return value.hex()

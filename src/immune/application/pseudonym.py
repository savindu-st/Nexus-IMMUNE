"""Pseudonymous references.

Business identifiers (``task_id``, ``order_id``, ``line_id``, ``source_ref``) are HMACed
at ingestion when they can be joined to people. The per-run secret is generated outside
the engine and never stored in the event log or engine schemas. Task references used for
substitution detection are hashed with the same secret so joins still work inside a run.
"""

from __future__ import annotations

import hashlib
import hmac
from secrets import token_bytes

MIN_SECRET_BYTES = 32


def _require_secret(secret: bytes) -> None:
    if not isinstance(secret, bytes) or len(secret) < MIN_SECRET_BYTES:
        raise ValueError(f"pseudonym secret must be at least {MIN_SECRET_BYTES} bytes")


def hmac_ref(secret: bytes, value: str) -> str:
    """Return ``hmac-sha256:<64 hex>`` for an opaque business identifier."""
    _require_secret(secret)
    if not value:
        raise ValueError("pseudonym input must be non-empty")
    digest = hmac.new(secret, value.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"hmac-sha256:{digest}"


def derive_run_secret(base_secret: bytes, run_id: str) -> bytes:
    """Derive a per-run secret; the same run always gets the same pseudonyms."""
    _require_secret(base_secret)
    if not run_id:
        raise ValueError("run_id must be non-empty")
    return hmac.new(base_secret, run_id.encode("utf-8"), hashlib.sha256).digest()


def new_base_secret() -> bytes:
    """Generate a pilot/demo secret outside the event path (tests and tooling only)."""
    return token_bytes(MIN_SECRET_BYTES)

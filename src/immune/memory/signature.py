"""Pure signature memory (Phase 6, MEM1-MEM5).

The key is operational metadata only: run, archetype family, SKU family, zone, shift type and
detector family. No GTIN-level identity, person, device or free text is stored. Memory only
raises severity within a cap and pre-fills a response; it never executes anything.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from uuid import UUID

from immune.domain.events import OutcomeKind
from immune.domain.learning import (
    SCALE,
    ZERO,
    MemoryApplication,
    MemoryKey,
    MemoryPolicy,
    SignatureMemoryRecord,
)

UNKNOWN = "unknown"


def memory_key_for(
    *,
    run_id: str,
    archetype_family: str | None,
    sku_family: str | None,
    zone_key: str | None,
    shift_type: str | None,
    detector_family: str | None,
) -> MemoryKey:
    def value(raw: str | None) -> str:
        if raw is None or not str(raw).strip():
            return UNKNOWN
        return str(raw)

    return MemoryKey(
        run_id=run_id,
        archetype_family=value(archetype_family),
        sku_family=value(sku_family),
        zone_key=value(zone_key),
        shift_type=value(shift_type),
        detector_family=value(detector_family),
    )


def severity_uplift(record: SignatureMemoryRecord, policy: MemoryPolicy) -> Decimal:
    """Capped, deterministic uplift: ``min(max, step * hits)``."""
    raw = policy.severity_uplift_step * Decimal(record.hit_count)
    capped = min(policy.severity_uplift_max, raw)
    return capped.quantize(SCALE, rounding=ROUND_HALF_EVEN)


def memory_application(
    record: SignatureMemoryRecord,
    policy: MemoryPolicy,
) -> MemoryApplication | None:
    if not policy.enabled:
        return None
    if record.hit_count < policy.recurrence_hits:
        return None
    return MemoryApplication(
        hits=record.hit_count,
        severity_uplift=severity_uplift(record, policy),
        prefill_action=policy.prefill_action,
        prefill_level=policy.prefill_level,
    )


def apply_memory_outcome(
    record: SignatureMemoryRecord | None,
    *,
    key: MemoryKey,
    outcome: OutcomeKind,
    outcome_id: UUID | None,
    case_id: UUID,
    at: datetime,
    policy: MemoryPolicy,
) -> SignatureMemoryRecord:
    """Increment a memory key and apply ordering ``(recorded_at, outcome_id)``.

    Late labels still increment ``hit_count`` but never rewrite a newer ``last_outcome``.
    """
    current = record or SignatureMemoryRecord(key=key)
    newer = current.is_newer(at, outcome_id)
    hit_count = current.hit_count + 1
    base = replace(current, hit_count=hit_count)
    if not newer:
        return base
    uplift = severity_uplift(base, policy)
    return replace(
        base,
        last_outcome=outcome,
        last_outcome_at=at,
        last_outcome_id=outcome_id,
        last_case_id=case_id,
        prefill_action=policy.prefill_action if policy.enabled else None,
        prefill_level=policy.prefill_level if policy.enabled else None,
        severity_uplift=uplift if policy.enabled else ZERO,
    )


__all__ = [
    "UNKNOWN",
    "apply_memory_outcome",
    "memory_application",
    "memory_key_for",
    "severity_uplift",
]

"""Audit anchoring (Phase 8, ADR-0034).

The audit chain stays the source of truth. Anchoring appends an immutable statement of the
current head to a local ledger and optionally to an external file, stdout or webhook. A
verification recomputes the audit head and compares it with the newest anchor; a removed or
rewritten anchor therefore produces an incident instead of a false pass.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from immune.application.ports import AuditAnchorRepository, AuditRepository, Clock
from immune.domain.audit import (
    AnchorRecord,
    AnchorSink,
    AnchorStatus,
    AnchorVerification,
)
from immune.observability.metrics import AUDIT_ANCHOR_OK


class AnchorSinkWriter(Protocol):
    def write(self, record: AnchorRecord) -> str | None:
        """Persist one anchor outside the database and return an opaque external reference."""
        ...


class NullAnchorSink:
    def write(self, record: AnchorRecord) -> str | None:
        return None


@dataclass(frozen=True, slots=True)
class AnchorResult:
    record: AnchorRecord
    external_ref: str | None


class AuditAnchorService:
    def __init__(
        self,
        *,
        audit_repository: AuditRepository,
        anchor_repository: AuditAnchorRepository,
        clock: Clock,
    ) -> None:
        self._audit = audit_repository
        self._anchors = anchor_repository
        self._clock = clock

    def anchor(
        self,
        run_id: str,
        *,
        sink: AnchorSink,
        sink_writer: AnchorSinkWriter | None = None,
        external_ref: str | None = None,
        at: datetime | None = None,
    ) -> AnchorResult:
        head = self._audit.head_hash(run_id)
        if head is None:
            raise LookupError(f"run {run_id!r} has no audit entries to anchor")
        latest = self._anchors.latest(run_id)
        record = AnchorRecord(
            run_id=run_id,
            anchor_seq=(latest.anchor_seq + 1) if latest else 1,
            head_hash=head,
            prev_anchor_hash=latest.head_hash if latest else None,
            anchored_at=at or self._clock.now(),
            sink=sink,
            external_ref=external_ref,
        )
        written_ref = sink_writer.write(record) if sink_writer is not None else None
        if written_ref is not None:
            record = AnchorRecord(
                run_id=record.run_id,
                anchor_seq=record.anchor_seq,
                head_hash=record.head_hash,
                prev_anchor_hash=record.prev_anchor_hash,
                anchored_at=record.anchored_at,
                sink=record.sink,
                external_ref=written_ref,
            )
        saved = self._anchors.append(record)
        AUDIT_ANCHOR_OK.set(1)
        return AnchorResult(record=saved, external_ref=saved.external_ref)

    def verify(self, run_id: str) -> AnchorVerification:
        current = self._audit.head_hash(run_id)
        latest = self._anchors.latest(run_id)
        if latest is None:
            AUDIT_ANCHOR_OK.set(0)
            return AnchorVerification(
                run_id=run_id,
                status=AnchorStatus.UNVERIFIED,
                current_head_hash=current,
                latest_anchor=None,
                reason_code="ANCHOR_MISSING",
            )
        previous: str | None = None
        for record in self._anchors.list_anchors(run_id, limit=100_000):
            if record.prev_anchor_hash != previous:
                AUDIT_ANCHOR_OK.set(0)
                return AnchorVerification(
                    run_id=run_id,
                    status=AnchorStatus.MISMATCH,
                    current_head_hash=current,
                    latest_anchor=latest,
                    reason_code="ANCHOR_CHAIN_BROKEN",
                )
            previous = record.head_hash
        if current != latest.head_hash:
            AUDIT_ANCHOR_OK.set(0)
            return AnchorVerification(
                run_id=run_id,
                status=AnchorStatus.MISMATCH,
                current_head_hash=current,
                latest_anchor=latest,
                reason_code="AUDIT_ANCHOR_MISMATCH",
            )
        AUDIT_ANCHOR_OK.set(1)
        return AnchorVerification(
            run_id=run_id,
            status=AnchorStatus.OK,
            current_head_hash=current,
            latest_anchor=latest,
        )


__all__ = [
    "AnchorResult",
    "AnchorSinkWriter",
    "AuditAnchorService",
    "NullAnchorSink",
]

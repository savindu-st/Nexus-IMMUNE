"""Append-only audit anchor records (Phase 8, ADR-0034).

An anchor is a small immutable statement that the audit hash chain had a particular head at a
particular time. It never replaces the chain; verification recomputes the chain head and
compares it with the newest anchor. ``prev_anchor_hash`` links anchors to the previous audit
head, so removing or rewriting one breaks the anchor sequence as well as the audit chain.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from immune.domain.time import ensure_utc, format_utc


class AnchorSink(StrEnum):
    FILE = "file"
    STDOUT = "stdout"
    WEBHOOK = "webhook"


class AnchorStatus(StrEnum):
    OK = "ok"
    MISMATCH = "mismatch"
    UNVERIFIED = "unverified"


@dataclass(frozen=True, slots=True)
class AnchorRecord:
    run_id: str
    anchor_seq: int
    head_hash: str
    anchored_at: datetime
    sink: AnchorSink
    prev_anchor_hash: str | None = None
    external_ref: str | None = None

    def __post_init__(self) -> None:
        if not self.run_id:
            raise ValueError("run_id must be non-empty")
        if self.anchor_seq < 1:
            raise ValueError("anchor_seq must be positive")
        if len(self.head_hash) != 64:
            raise ValueError("head_hash must be a 64-character hex digest")
        if self.prev_anchor_hash is not None and len(self.prev_anchor_hash) != 64:
            raise ValueError("prev_anchor_hash must be a 64-character hex digest")
        if self.external_ref is not None and len(self.external_ref) > 256:
            raise ValueError("external_ref must be at most 256 characters")
        ensure_utc(self.anchored_at)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "anchor_seq": self.anchor_seq,
            "head_hash": self.head_hash,
            "prev_anchor_hash": self.prev_anchor_hash,
            "anchored_at": format_utc(self.anchored_at),
            "sink": self.sink.value,
            "external_ref": self.external_ref,
        }


@dataclass(frozen=True, slots=True)
class AnchorVerification:
    run_id: str
    status: AnchorStatus
    current_head_hash: str | None
    latest_anchor: AnchorRecord | None
    reason_code: str | None = None

    @property
    def ok(self) -> bool:
        return self.status is AnchorStatus.OK

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "audit_anchor_ok": self.ok if self.status is not AnchorStatus.UNVERIFIED else None,
            "anchor_status": self.status.value,
            "current_head_hash": self.current_head_hash,
            "latest_anchor": self.latest_anchor.to_dict() if self.latest_anchor else None,
            "reason_code": self.reason_code,
        }


__all__ = ["AnchorRecord", "AnchorSink", "AnchorStatus", "AnchorVerification"]

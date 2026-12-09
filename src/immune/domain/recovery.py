"""Phase 7 recovery domain values (REC1-REC8).

A dead letter is never deleted. Replay attempts are recorded, a repeated poison event stays
visible, and every archive/restore/rebuild/retention action writes one append-only recovery
drill record.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from immune.domain.time import ensure_utc, format_utc


class DrillType(StrEnum):
    ARCHIVE_RESTORE = "archive_restore"
    DLQ_REPLAY = "dlq_replay"
    PROJECTION_REBUILD = "projection_rebuild"
    REPLAY_EQUALITY = "replay_equality"
    RETENTION = "retention"
    PROJECTION_SWAP = "projection_swap"
    AUDIT_ANCHOR = "audit_anchor"
    BACKUP_RESTORE = "backup_restore"


class DrillStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NOT_RUN = "not_run"


class ResolutionCode(StrEnum):
    REPLAYED = "replayed"
    ALREADY_APPLIED = "already_applied"
    POISON = "poison"
    MANUAL = "manual"


@dataclass(frozen=True, slots=True)
class DeadLetterRecord:
    run_id: str
    dead_letter_id: int
    event_offset: int | None
    reason_code: str
    payload_sha256: str
    created_at: datetime
    resolved_at: datetime | None = None
    replay_attempts: int = 0
    last_replay_at: datetime | None = None
    resolution_code: ResolutionCode | None = None

    def __post_init__(self) -> None:
        ensure_utc(self.created_at)
        if self.resolved_at is not None:
            ensure_utc(self.resolved_at)
        if self.last_replay_at is not None:
            ensure_utc(self.last_replay_at)
        if self.replay_attempts < 0:
            raise ValueError("replay_attempts must be non-negative")
        if len(self.payload_sha256) != 64:
            raise ValueError("payload_sha256 must be a 64-character hex digest")

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "dead_letter_id": self.dead_letter_id,
            "event_offset": self.event_offset,
            "reason_code": self.reason_code,
            "payload_sha256": self.payload_sha256,
            "created_at": format_utc(self.created_at),
            "resolved_at": format_utc(self.resolved_at) if self.resolved_at else None,
            "replay_attempts": self.replay_attempts,
            "last_replay_at": (format_utc(self.last_replay_at) if self.last_replay_at else None),
            "resolution_code": (
                self.resolution_code.value if self.resolution_code is not None else None
            ),
        }


@dataclass(frozen=True, slots=True)
class RecoveryDrill:
    drill_id: UUID
    run_id: str
    drill_type: DrillType
    status: DrillStatus
    started_at: datetime
    from_offset: int | None = None
    to_offset: int | None = None
    archive_id: int | None = None
    expected_hash: str | None = None
    actual_hash: str | None = None
    reason_code: str | None = None
    completed_at: datetime | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        ensure_utc(self.started_at)
        if self.completed_at is not None:
            ensure_utc(self.completed_at)
        if self.from_offset is not None and self.from_offset < 0:
            raise ValueError("from_offset must be non-negative")
        if (
            self.to_offset is not None
            and self.from_offset is not None
            and self.to_offset < self.from_offset
        ):
            raise ValueError("to_offset must not precede from_offset")
        if self.reason_code is not None and len(self.reason_code) > 64:
            raise ValueError("reason_code must be at most 64 characters")
        if self.metadata is not None:
            for key in self.metadata:
                if not str(key).replace("_", "").isalnum():
                    raise ValueError("metadata keys must be identifiers")
        if self.expected_hash is not None and len(self.expected_hash) not in {0, 64}:
            raise ValueError("expected_hash must be a 64-character hex digest")
        if self.actual_hash is not None and len(self.actual_hash) not in {0, 64}:
            raise ValueError("actual_hash must be a 64-character hex digest")

    def to_dict(self) -> dict[str, Any]:
        return {
            "drill_id": str(self.drill_id),
            "run_id": self.run_id,
            "drill_type": self.drill_type.value,
            "status": self.status.value,
            "from_offset": self.from_offset,
            "to_offset": self.to_offset,
            "archive_id": self.archive_id,
            "expected_hash": self.expected_hash,
            "actual_hash": self.actual_hash,
            "reason_code": self.reason_code,
            "started_at": format_utc(self.started_at),
            "completed_at": format_utc(self.completed_at) if self.completed_at else None,
            "metadata": dict(self.metadata or {}),
        }


__all__ = [
    "DeadLetterRecord",
    "DrillStatus",
    "DrillType",
    "RecoveryDrill",
    "ResolutionCode",
]

"""PostgreSQL Phase 7 recovery repository."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text

from immune.domain.recovery import (
    DeadLetterRecord,
    DrillStatus,
    DrillType,
    RecoveryDrill,
    ResolutionCode,
)


def _as_utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _dead_letter(row: Any) -> DeadLetterRecord:
    mapping = dict(row)
    return DeadLetterRecord(
        run_id=str(mapping["run_id"]),
        dead_letter_id=int(mapping["dead_letter_id"]),
        event_offset=(
            int(mapping["event_offset"]) if mapping["event_offset"] is not None else None
        ),
        reason_code=str(mapping["reason_code"]),
        payload_sha256=bytes(mapping["payload_sha256"]).hex(),
        created_at=_as_utc(mapping["created_at"]),
        resolved_at=(
            _as_utc(mapping["resolved_at"]) if mapping["resolved_at"] is not None else None
        ),
        replay_attempts=int(mapping["replay_attempts"]),
        last_replay_at=(
            _as_utc(mapping["last_replay_at"]) if mapping["last_replay_at"] is not None else None
        ),
        resolution_code=(
            ResolutionCode(str(mapping["resolution_code"]))
            if mapping["resolution_code"] is not None
            else None
        ),
    )


def _drill(row: Any) -> RecoveryDrill:
    mapping = dict(row)
    return RecoveryDrill(
        drill_id=UUID(str(mapping["drill_id"])),
        run_id=str(mapping["run_id"]),
        drill_type=DrillType(str(mapping["drill_type"])),
        status=DrillStatus(str(mapping["status"])),
        from_offset=(int(mapping["from_offset"]) if mapping["from_offset"] is not None else None),
        to_offset=int(mapping["to_offset"]) if mapping["to_offset"] is not None else None,
        archive_id=(int(mapping["archive_id"]) if mapping["archive_id"] is not None else None),
        expected_hash=(
            str(mapping["expected_hash"]) if mapping["expected_hash"] is not None else None
        ),
        actual_hash=(str(mapping["actual_hash"]) if mapping["actual_hash"] is not None else None),
        reason_code=(str(mapping["reason_code"]) if mapping["reason_code"] is not None else None),
        started_at=_as_utc(mapping["started_at"]),
        completed_at=(
            _as_utc(mapping["completed_at"]) if mapping["completed_at"] is not None else None
        ),
        metadata=dict(mapping["metadata"] or {}),
    )


class PostgresRecoveryRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record_drill(self, drill: RecoveryDrill) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO ops.recovery_drill (
                        drill_id, run_id, drill_type, from_offset, to_offset, archive_id,
                        expected_hash, actual_hash, status, reason_code, started_at,
                        completed_at, metadata
                    ) VALUES (
                        :drill_id, :run_id, :drill_type, :from_offset, :to_offset, :archive_id,
                        :expected_hash, :actual_hash, :status, :reason_code, :started_at,
                        :completed_at, CAST(:metadata AS jsonb)
                    )
                    """
                ),
                {
                    "drill_id": str(drill.drill_id),
                    "run_id": drill.run_id,
                    "drill_type": drill.drill_type.value,
                    "from_offset": drill.from_offset,
                    "to_offset": drill.to_offset,
                    "archive_id": drill.archive_id,
                    "expected_hash": drill.expected_hash,
                    "actual_hash": drill.actual_hash,
                    "status": drill.status.value,
                    "reason_code": drill.reason_code,
                    "started_at": drill.started_at,
                    "completed_at": drill.completed_at,
                    "metadata": json.dumps(drill.metadata or {}, sort_keys=True),
                },
            )

    def list_drills(
        self, run_id: str, *, drill_type: str | None = None, limit: int = 100
    ) -> Sequence[RecoveryDrill]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM ops.recovery_drill
                        WHERE run_id = :run_id
                          AND (CAST(:drill_type AS text) IS NULL OR drill_type = :drill_type)
                        ORDER BY started_at DESC, drill_id
                        LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "drill_type": drill_type, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(_drill(row) for row in rows)

    def list_dead_letters(
        self, run_id: str, *, unresolved_only: bool = False, limit: int = 100
    ) -> Sequence[DeadLetterRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM ops.dead_letter
                        WHERE run_id = :run_id
                          AND (:unresolved_only = false OR resolved_at IS NULL)
                        ORDER BY created_at, dead_letter_id
                        LIMIT :limit
                        """
                    ),
                    {
                        "run_id": run_id,
                        "unresolved_only": unresolved_only,
                        "limit": limit,
                    },
                )
                .mappings()
                .all()
            )
        return tuple(_dead_letter(row) for row in rows)

    def resolve_dead_letter(
        self,
        run_id: str,
        dead_letter_id: int,
        *,
        resolution_code: str,
        resolved_at: datetime | None,
        last_replay_at: datetime,
        increment_attempts: bool = True,
    ) -> DeadLetterRecord:
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        UPDATE ops.dead_letter
                        SET resolved_at = :resolved_at,
                            replay_attempts = replay_attempts + :increment,
                            last_replay_at = :last_replay_at,
                            resolution_code = :resolution_code
                        WHERE run_id = :run_id AND dead_letter_id = :dead_letter_id
                        RETURNING *
                        """
                    ),
                    {
                        "run_id": run_id,
                        "dead_letter_id": dead_letter_id,
                        "resolved_at": resolved_at,
                        "increment": 1 if increment_attempts else 0,
                        "last_replay_at": last_replay_at,
                        "resolution_code": resolution_code,
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            raise LookupError(f"dead letter {dead_letter_id} is missing")
        return _dead_letter(row)


__all__ = ["PostgresRecoveryRepository"]

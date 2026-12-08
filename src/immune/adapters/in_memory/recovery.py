"""In-memory Phase 7 recovery repository for unit and chaos tests."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from threading import RLock

from immune.domain.recovery import (
    DeadLetterRecord,
    DrillType,
    RecoveryDrill,
    ResolutionCode,
)


class InMemoryRecoveryRepository:
    def __init__(self) -> None:
        self._drills: list[RecoveryDrill] = []
        self._dead_letters: dict[tuple[str, int], DeadLetterRecord] = {}
        self._lock = RLock()

    def seed_dead_letter(self, record: DeadLetterRecord) -> None:
        with self._lock:
            self._dead_letters[(record.run_id, record.dead_letter_id)] = record

    def record_drill(self, drill: RecoveryDrill) -> None:
        with self._lock:
            if any(existing.drill_id == drill.drill_id for existing in self._drills):
                raise ValueError("recovery drill IDs are immutable")
            self._drills.append(drill)

    def list_drills(
        self, run_id: str, *, drill_type: str | None = None, limit: int = 100
    ) -> Sequence[RecoveryDrill]:
        with self._lock:
            rows = [
                drill
                for drill in self._drills
                if drill.run_id == run_id
                and (drill_type is None or drill.drill_type == DrillType(drill_type))
            ]
            return tuple(
                sorted(rows, key=lambda drill: (drill.started_at, str(drill.drill_id)))[-limit:]
            )

    def list_dead_letters(
        self, run_id: str, *, unresolved_only: bool = False, limit: int = 100
    ) -> Sequence[DeadLetterRecord]:
        with self._lock:
            rows = [
                record
                for (stored_run, _identifier), record in self._dead_letters.items()
                if stored_run == run_id and (not unresolved_only or record.resolved_at is None)
            ]
            return tuple(sorted(rows, key=lambda row: (row.created_at, row.dead_letter_id))[:limit])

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
        key = (run_id, dead_letter_id)
        with self._lock:
            if key not in self._dead_letters:
                raise LookupError(f"dead letter {dead_letter_id} is missing")
            record = self._dead_letters[key]
            if record.resolved_at is not None and resolved_at is not None:
                raise ValueError("a resolved dead letter is terminal")
            updated = DeadLetterRecord(
                run_id=record.run_id,
                dead_letter_id=record.dead_letter_id,
                event_offset=record.event_offset,
                reason_code=record.reason_code,
                payload_sha256=record.payload_sha256,
                created_at=record.created_at,
                resolved_at=resolved_at,
                replay_attempts=(record.replay_attempts + (1 if increment_attempts else 0)),
                last_replay_at=last_replay_at,
                resolution_code=ResolutionCode(resolution_code),
            )
            self._dead_letters[key] = updated
            return updated


def seed_test_dead_letter(
    repository: InMemoryRecoveryRepository,
    *,
    run_id: str,
    dead_letter_id: int = 1,
    offset: int = 7,
) -> DeadLetterRecord:
    record = DeadLetterRecord(
        run_id=run_id,
        dead_letter_id=dead_letter_id,
        event_offset=offset,
        reason_code="processing_error",
        payload_sha256="a" * 64,
        created_at=datetime(2026, 3, 1, tzinfo=UTC),
    )
    repository.seed_dead_letter(record)
    return record


__all__ = ["InMemoryRecoveryRepository", "seed_test_dead_letter"]

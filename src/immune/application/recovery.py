"""Phase 7 recovery service: archive/restore evidence and dead-letter replay (REC1-REC8).

The service never deletes a dead letter. A successful replay resolves the row with a
resolution code; a repeated deterministic failure increments the attempt count, keeps the
row open and records a ``poison`` resolution. Every action writes one append-only recovery
drill row through the repository port.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any
from uuid import uuid4

from immune.application.ports import Clock, RecoveryRepository
from immune.domain.recovery import (
    DeadLetterRecord,
    DrillStatus,
    DrillType,
    RecoveryDrill,
    ResolutionCode,
)

ReplayOutcome = ResolutionCode


class RecoveryService:
    def __init__(self, repository: RecoveryRepository, clock: Clock) -> None:
        self._repository = repository
        self._clock = clock

    def record_archive(
        self,
        *,
        run_id: str,
        from_offset: int,
        to_offset: int,
        archive_id: int | None,
        expected_hash: str,
        actual_hash: str,
        status: DrillStatus = DrillStatus.PASS,
        reason_code: str = "archive_verified",
        metadata: dict[str, Any] | None = None,
    ) -> RecoveryDrill:
        drill = RecoveryDrill(
            drill_id=uuid4(),
            run_id=run_id,
            drill_type=DrillType.ARCHIVE_RESTORE,
            status=status,
            from_offset=from_offset,
            to_offset=to_offset,
            archive_id=archive_id,
            expected_hash=expected_hash,
            actual_hash=actual_hash,
            reason_code=reason_code,
            started_at=self._clock.now(),
            completed_at=self._clock.now(),
            metadata=metadata,
        )
        self._repository.record_drill(drill)
        return drill

    def record_retention(
        self,
        *,
        run_id: str,
        from_offset: int,
        to_offset: int,
        dry_run: bool,
        deleted_rows: int,
        status: DrillStatus = DrillStatus.PASS,
        reason_code: str = "retention_dry_run",
    ) -> RecoveryDrill:
        drill = RecoveryDrill(
            drill_id=uuid4(),
            run_id=run_id,
            drill_type=DrillType.RETENTION,
            status=status,
            from_offset=from_offset,
            to_offset=to_offset,
            reason_code=reason_code,
            started_at=self._clock.now(),
            completed_at=self._clock.now(),
            metadata={"dry_run": dry_run, "deleted_rows": deleted_rows},
        )
        self._repository.record_drill(drill)
        return drill

    def list_dead_letters(
        self, run_id: str, *, unresolved_only: bool = True
    ) -> Sequence[DeadLetterRecord]:
        return self._repository.list_dead_letters(run_id, unresolved_only=unresolved_only)

    def list_drills(self, run_id: str, *, limit: int = 100) -> Sequence[RecoveryDrill]:
        return self._repository.list_drills(run_id, limit=limit)

    def record_drill(
        self,
        *,
        run_id: str,
        drill_type: DrillType,
        status: DrillStatus,
        reason_code: str | None = None,
        expected_hash: str | None = None,
        actual_hash: str | None = None,
        from_offset: int | None = None,
        to_offset: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> RecoveryDrill:
        drill = RecoveryDrill(
            drill_id=uuid4(),
            run_id=run_id,
            drill_type=drill_type,
            status=status,
            from_offset=from_offset,
            to_offset=to_offset,
            expected_hash=expected_hash,
            actual_hash=actual_hash,
            reason_code=reason_code,
            started_at=self._clock.now(),
            completed_at=self._clock.now(),
            metadata=metadata,
        )
        self._repository.record_drill(drill)
        return drill

    def record_projection(
        self,
        *,
        run_id: str,
        expected_hash: str,
        actual_hash: str,
        events: int,
        feature_windows: int,
    ) -> RecoveryDrill:
        equal = expected_hash == actual_hash
        drill = RecoveryDrill(
            drill_id=uuid4(),
            run_id=run_id,
            drill_type=DrillType.PROJECTION_REBUILD,
            status=DrillStatus.PASS if equal else DrillStatus.FAIL,
            expected_hash=expected_hash,
            actual_hash=actual_hash,
            reason_code="state_hash_equal" if equal else "state_hash_mismatch",
            started_at=self._clock.now(),
            completed_at=self._clock.now(),
            metadata={"events": events, "feature_windows": feature_windows},
        )
        self._repository.record_drill(drill)
        return drill

    def replay_dead_letter(
        self,
        run_id: str,
        dead_letter_id: int,
        replay: Callable[[DeadLetterRecord], ResolutionCode],
        *,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[DeadLetterRecord, RecoveryDrill]:
        """Replay one dead letter idempotently and record the outcome.

        The callback owns the actual reprocessing. Returning ``REPLAYED`` or
        ``ALREADY_APPLIED`` resolves the row; any exception or ``POISON`` keeps it open with
        an incremented attempt count and a visible poison resolution.
        """
        record = self._find(run_id, dead_letter_id)
        started = self._clock.now()
        try:
            outcome = replay(record)
        except Exception:
            outcome = ResolutionCode.POISON
        if outcome not in {
            ResolutionCode.REPLAYED,
            ResolutionCode.ALREADY_APPLIED,
            ResolutionCode.POISON,
            ResolutionCode.MANUAL,
        }:
            raise ValueError(f"unknown replay outcome: {outcome}")
        resolved = outcome in {ResolutionCode.REPLAYED, ResolutionCode.ALREADY_APPLIED}
        updated = self._repository.resolve_dead_letter(
            run_id,
            dead_letter_id,
            resolution_code=outcome.value,
            resolved_at=self._clock.now() if resolved else None,
            last_replay_at=self._clock.now(),
            increment_attempts=True,
        )
        drill = RecoveryDrill(
            drill_id=uuid4(),
            run_id=run_id,
            drill_type=DrillType.DLQ_REPLAY,
            status=DrillStatus.PASS if resolved else DrillStatus.FAIL,
            from_offset=record.event_offset,
            to_offset=record.event_offset,
            reason_code=outcome.value,
            started_at=started,
            completed_at=self._clock.now(),
            metadata={
                "dead_letter_id": dead_letter_id,
                "replay_attempts": updated.replay_attempts,
                "resolved": resolved,
                **(metadata or {}),
            },
        )
        self._repository.record_drill(drill)
        return updated, drill

    def _find(self, run_id: str, dead_letter_id: int) -> DeadLetterRecord:
        for row in self._repository.list_dead_letters(run_id, unresolved_only=False, limit=10_000):
            if row.dead_letter_id == dead_letter_id:
                return row
        raise LookupError(f"dead letter {dead_letter_id} does not exist in {run_id}")


__all__ = ["RecoveryService", "ReplayOutcome"]

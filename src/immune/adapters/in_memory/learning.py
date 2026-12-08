"""In-memory Phase 6 learning repository.

Same semantics as PostgreSQL: append-only records reject changes, mutable aggregates require
an expected version, checkpoints move only to a terminal state and candidates are insert-once.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from threading import RLock
from uuid import UUID

from immune.domain.errors import AggregateVersionConflict
from immune.domain.learning import (
    AuditLabelRecord,
    AuditSampleRecord,
    CalibrationStat,
    CandidateRecord,
    CheckpointRecord,
    CheckpointStatus,
    CreditRecord,
    FamilyStateRecord,
    FitnessRecord,
    RetirementRecord,
    SignatureMemoryRecord,
)


def _conflict(message: str) -> AggregateVersionConflict:
    return AggregateVersionConflict(message)


class InMemoryLearningRepository:
    def __init__(self) -> None:
        self._fitness: dict[tuple[str, str, str], FitnessRecord] = {}
        self._credits: list[CreditRecord] = []
        self._credit_outcomes: dict[UUID, list[CreditRecord]] = {}
        self._memory: dict[tuple[str, str, str, str, str, str], SignatureMemoryRecord] = {}
        self._calibration: dict[tuple[str, str, str, int], CalibrationStat] = {}
        self._audit_samples: dict[UUID, AuditSampleRecord] = {}
        self._audit_labels: dict[UUID, AuditLabelRecord] = {}
        self._audit_key: dict[tuple[str, str, str, str], UUID] = {}
        self._checkpoints: dict[UUID, CheckpointRecord] = {}
        self._candidates: dict[UUID, CandidateRecord] = {}
        self._family_state: dict[tuple[str, str], FamilyStateRecord] = {}
        self._retirements: list[RetirementRecord] = []
        self._lock = RLock()

    # ------------------------------------------------------------------ fitness
    def save_fitness(
        self, record: FitnessRecord, *, expected_version: int | None = None
    ) -> FitnessRecord:
        with self._lock:
            key = (record.run_id, record.family, record.artifact_id)
            current = self._fitness.get(key)
            if current is None:
                if expected_version not in (None, 0):
                    raise _conflict("fitness record does not exist")
                self._fitness[key] = record
                return record
            if expected_version is not None and current.version != expected_version:
                raise _conflict("fitness version mismatch")
            if record.version != current.version + 1:
                raise _conflict("fitness update must increment version")
            self._fitness[key] = record
            return record

    def get_fitness(self, run_id: str, family: str, artifact_id: str) -> FitnessRecord | None:
        with self._lock:
            return self._fitness.get((run_id, family, artifact_id))

    def list_fitness(self, run_id: str) -> Sequence[FitnessRecord]:
        with self._lock:
            rows = [row for row in self._fitness.values() if row.run_id == run_id]
            rows.sort(key=lambda row: (row.family, row.artifact_id))
            return tuple(rows)

    # ------------------------------------------------------------------ credit
    def save_credit(self, record: CreditRecord) -> CreditRecord:
        with self._lock:
            for existing in self._credit_outcomes.get(record.outcome_id, []):
                if existing.credit_id == record.credit_id:
                    if existing.canonical_dict() != record.canonical_dict():
                        raise ValueError("credit ID collision")
                    return existing
            self._credits.append(record)
            self._credit_outcomes.setdefault(record.outcome_id, []).append(record)
            return record

    def list_credits(self, run_id: str, *, limit: int = 1000) -> Sequence[CreditRecord]:
        with self._lock:
            rows = [row for row in self._credits if row.run_id == run_id]
            rows.sort(key=lambda row: (row.recorded_at, str(row.credit_id)))
            return tuple(rows[:limit])

    def credits_for_outcome(self, outcome_id: UUID) -> Sequence[CreditRecord]:
        with self._lock:
            return tuple(self._credit_outcomes.get(outcome_id, ()))

    # ------------------------------------------------------------------ memory
    def save_memory(
        self, record: SignatureMemoryRecord, *, expected_version: int | None = None
    ) -> SignatureMemoryRecord:
        with self._lock:
            key = (
                record.key.run_id,
                record.key.archetype_family,
                record.key.sku_family,
                record.key.zone_key,
                record.key.shift_type,
                record.key.detector_family,
            )
            current = self._memory.get(key)
            if current is None:
                if expected_version not in (None, 0):
                    raise _conflict("memory record does not exist")
                self._memory[key] = record
                return record
            if expected_version is not None and current.version != expected_version:
                raise _conflict("memory version mismatch")
            if record.version != current.version + 1:
                raise _conflict("memory update must increment version")
            self._memory[key] = record
            return record

    def get_memory(
        self,
        run_id: str,
        archetype_family: str,
        sku_family: str,
        zone_key: str,
        shift_type: str,
        detector_family: str,
    ) -> SignatureMemoryRecord | None:
        with self._lock:
            return self._memory.get(
                (run_id, archetype_family, sku_family, zone_key, shift_type, detector_family)
            )

    def list_memory(self, run_id: str, *, limit: int = 100) -> Sequence[SignatureMemoryRecord]:
        with self._lock:
            rows = [row for row in self._memory.values() if row.key.run_id == run_id]
            rows.sort(key=lambda row: (-row.hit_count, row.key.key_string()))
            return tuple(rows[:limit])

    # ------------------------------------------------------------------ calibration
    def save_calibration(self, rows: Sequence[CalibrationStat]) -> Sequence[CalibrationStat]:
        with self._lock:
            for row in rows:
                self._calibration[(row.run_id, row.family, row.artifact_id, row.bin_index)] = row
            return tuple(rows)

    def list_calibration(self, run_id: str, family: str | None = None) -> Sequence[CalibrationStat]:
        with self._lock:
            rows = [
                row
                for row in self._calibration.values()
                if row.run_id == run_id and (family is None or row.family == family)
            ]
            rows.sort(key=lambda row: (row.family, row.artifact_id, row.bin_index))
            return tuple(rows)

    # ------------------------------------------------------------------ audits
    def save_audit_sample(self, record: AuditSampleRecord) -> AuditSampleRecord:
        with self._lock:
            existing = self._audit_samples.get(record.sample_id)
            if existing is not None:
                if existing.canonical_dict() != record.canonical_dict():
                    raise ValueError("audit sample collision")
                return existing
            key = (record.run_id, record.shift_key, record.gtin, record.location_key)
            other = self._audit_key.get(key)
            if other is not None and other != record.sample_id:
                raise ValueError("audit sample already exists for this location and shift")
            self._audit_samples[record.sample_id] = record
            self._audit_key[key] = record.sample_id
            return record

    def get_audit_sample(self, sample_id: UUID) -> AuditSampleRecord | None:
        with self._lock:
            return self._audit_samples.get(sample_id)

    def list_audit_samples(
        self, run_id: str, *, shift_key: str | None = None, limit: int = 1000
    ) -> Sequence[AuditSampleRecord]:
        with self._lock:
            rows = [
                row
                for row in self._audit_samples.values()
                if row.run_id == run_id and (shift_key is None or row.shift_key == shift_key)
            ]
            rows.sort(key=lambda row: (row.stratum.key(), row.gtin, row.location_key))
            return tuple(rows[:limit])

    def update_audit_sample_status(
        self, sample_id: UUID, *, status: str, label_id: UUID | None = None
    ) -> AuditSampleRecord:
        from dataclasses import replace

        with self._lock:
            current = self._audit_samples.get(sample_id)
            if current is None:
                raise ValueError("audit sample does not exist")
            updated = replace(
                current,
                status=type(current.status)(status),
                label_id=label_id if label_id is not None else current.label_id,
            )
            self._audit_samples[sample_id] = updated
            return updated

    def save_audit_label(self, record: AuditLabelRecord) -> AuditLabelRecord:
        with self._lock:
            existing = self._audit_labels.get(record.sample_id)
            if existing is not None:
                if existing.canonical_dict() != record.canonical_dict():
                    raise ValueError("audit label already exists for this sample")
                return existing
            self._audit_labels[record.sample_id] = record
            return record

    def list_audit_labels(
        self, run_id: str, *, shift_key: str | None = None, limit: int = 1000
    ) -> Sequence[AuditLabelRecord]:
        with self._lock:
            labels = [row for row in self._audit_labels.values() if row.run_id == run_id]
            if shift_key is not None:
                labels = [
                    row
                    for row in labels
                    if any(
                        sample.sample_id == row.sample_id and sample.shift_key == shift_key
                        for sample in self._audit_samples.values()
                    )
                ]
            labels.sort(key=lambda row: (row.recorded_at, str(row.label_id)))
            return tuple(labels[:limit])

    def get_audit_label_for_sample(self, sample_id: UUID) -> AuditLabelRecord | None:
        with self._lock:
            return self._audit_labels.get(sample_id)

    # ------------------------------------------------------------------ checkpoints
    def save_checkpoint(self, record: CheckpointRecord) -> CheckpointRecord:
        with self._lock:
            existing = self._checkpoints.get(record.checkpoint_id)
            if existing is not None:
                if existing.canonical_dict() != record.canonical_dict():
                    raise ValueError("checkpoint collision")
                return existing
            for row in self._checkpoints.values():
                if row.run_id == record.run_id and row.simulated_day == record.simulated_day:
                    raise ValueError("checkpoint already exists for this simulated day")
            self._checkpoints[record.checkpoint_id] = record
            return record

    def get_checkpoint(self, checkpoint_id: UUID) -> CheckpointRecord | None:
        with self._lock:
            return self._checkpoints.get(checkpoint_id)

    def find_checkpoint(self, run_id: str, simulated_day: date) -> CheckpointRecord | None:
        with self._lock:
            return next(
                (
                    row
                    for row in self._checkpoints.values()
                    if row.run_id == run_id and row.simulated_day == simulated_day
                ),
                None,
            )

    def update_checkpoint(self, record: CheckpointRecord) -> CheckpointRecord:
        from dataclasses import replace

        with self._lock:
            current = self._checkpoints.get(record.checkpoint_id)
            if current is None:
                raise ValueError("checkpoint does not exist")
            if current.status not in {CheckpointStatus.PENDING}:
                raise ValueError("checkpoint is terminal")
            if record.status not in {
                CheckpointStatus.COMPLETED,
                CheckpointStatus.SKIPPED,
                CheckpointStatus.FAILED,
            }:
                raise ValueError("checkpoint must move to a terminal state")
            updated = replace(
                current,
                status=record.status,
                candidates_evaluated=record.candidates_evaluated,
                summary=record.summary,
                completed_at=record.completed_at,
                failure_reason=record.failure_reason,
            )
            self._checkpoints[record.checkpoint_id] = updated
            return updated

    def list_checkpoints(self, run_id: str, *, limit: int = 100) -> Sequence[CheckpointRecord]:
        with self._lock:
            rows = [row for row in self._checkpoints.values() if row.run_id == run_id]
            rows.sort(key=lambda row: (row.simulated_day, str(row.checkpoint_id)))
            return tuple(rows[:limit])

    # ------------------------------------------------------------------ candidates
    def save_candidate(self, record: CandidateRecord) -> CandidateRecord:
        with self._lock:
            existing = self._candidates.get(record.candidate_id)
            if existing is not None:
                if existing.canonical_dict() != record.canonical_dict():
                    raise ValueError("candidate collision")
                return existing
            self._candidates[record.candidate_id] = record
            return record

    def list_candidates(self, checkpoint_id: UUID) -> Sequence[CandidateRecord]:
        with self._lock:
            rows = [row for row in self._candidates.values() if row.checkpoint_id == checkpoint_id]
            rows.sort(key=lambda row: (row.family, str(row.candidate_id)))
            return tuple(rows)

    # ------------------------------------------------------------------ family state
    def save_family_state(
        self, record: FamilyStateRecord, *, expected_version: int
    ) -> FamilyStateRecord:
        with self._lock:
            key = (record.run_id, record.family)
            current = self._family_state.get(key)
            if current is None:
                if expected_version != 0:
                    raise _conflict("family state does not exist")
                self._family_state[key] = record
                return record
            if current.version != expected_version:
                raise _conflict("family state version mismatch")
            if record.version != current.version + 1:
                raise _conflict("family state update must increment version")
            self._family_state[key] = record
            return record

    def get_family_state(self, run_id: str, family: str) -> FamilyStateRecord | None:
        with self._lock:
            return self._family_state.get((run_id, family))

    def list_family_states(self, run_id: str) -> Sequence[FamilyStateRecord]:
        with self._lock:
            rows = [row for row in self._family_state.values() if row.run_id == run_id]
            rows.sort(key=lambda row: row.family)
            return tuple(rows)

    # ------------------------------------------------------------------ retirement
    def save_retirement(self, record: RetirementRecord) -> RetirementRecord:
        with self._lock:
            if any(row.retirement_id == record.retirement_id for row in self._retirements):
                existing = next(
                    row for row in self._retirements if row.retirement_id == record.retirement_id
                )
                if existing.canonical_dict() != record.canonical_dict():
                    raise ValueError("retirement collision")
                return existing
            self._retirements.append(record)
            return record

    def list_retirements(
        self, run_id: str, family: str | None = None
    ) -> Sequence[RetirementRecord]:
        with self._lock:
            rows = [
                row
                for row in self._retirements
                if row.run_id == run_id and (family is None or row.family == family)
            ]
            rows.sort(key=lambda row: (row.created_at, str(row.retirement_id)))
            return tuple(rows)


__all__ = ["InMemoryLearningRepository"]

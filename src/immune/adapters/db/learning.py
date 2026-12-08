"""PostgreSQL Phase 6 learning repository.

Append-only tables reject changes in the database. Mutable aggregates use optimistic version
checks. The active artifact pointer remains in the Phase 4 registry; learning only records
candidate decisions and retirement state.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from immune.domain.errors import AggregateVersionConflict
from immune.domain.events import OutcomeKind
from immune.domain.learning import (
    AuditLabelRecord,
    AuditSampleRecord,
    AuditSampleStatus,
    AuditStratum,
    CalibrationStat,
    CandidateDecision,
    CandidateReason,
    CandidateRecord,
    CheckpointRecord,
    CheckpointStatus,
    CreditKind,
    CreditRecord,
    CreditRole,
    FamilyState,
    FamilyStateRecord,
    FitnessRecord,
    MemoryKey,
    RetirementAction,
    RetirementRecord,
    SignatureMemoryRecord,
)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _uuid(value: object) -> UUID | None:
    return UUID(str(value)) if value is not None else None


def _decimal(value: object) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None


def _json(value: object) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _fitness_from_row(row: Mapping[Any, Any]) -> FitnessRecord:
    return FitnessRecord(
        run_id=str(row["run_id"]),
        family=str(row["family"]),
        artifact_id=str(row["artifact_id"]),
        tp=int(row["tp"]),
        fp=int(row["fp"]),
        excluded_inconclusive=int(row["excluded_inconclusive"]),
        excluded_duplicate=int(row["excluded_duplicate"]),
        excluded_superseded=int(row["excluded_superseded"]),
        value_tp_cents=int(row["value_tp_cents"]),
        value_fp_cents=int(row["value_fp_cents"]),
        last_label_at=_as_utc(row["last_label_at"]) if row["last_label_at"] else None,
        version=int(row["version"]),
    )


def _memory_from_row(row: Mapping[Any, Any]) -> SignatureMemoryRecord:
    return SignatureMemoryRecord(
        key=MemoryKey(
            run_id=str(row["run_id"]),
            archetype_family=str(row["archetype_family"]),
            sku_family=str(row["sku_family"]),
            zone_key=str(row["zone_key"]),
            shift_type=str(row["shift_type"]),
            detector_family=str(row["detector_family"]),
        ),
        hit_count=int(row["hit_count"]),
        last_outcome=OutcomeKind(str(row["last_outcome"])) if row["last_outcome"] else None,
        last_outcome_at=(_as_utc(row["last_outcome_at"]) if row["last_outcome_at"] else None),
        last_outcome_id=_uuid(row["last_outcome_id"]),
        last_case_id=_uuid(row["last_case_id"]),
        prefill_action=row["prefill_action"],
        prefill_level=row["prefill_level"],
        severity_uplift=Decimal(str(row["severity_uplift"])),
        version=int(row["version"]),
    )


def _audit_sample_from_row(row: Mapping[Any, Any]) -> AuditSampleRecord:
    return AuditSampleRecord(
        sample_id=UUID(str(row["sample_id"])),
        run_id=str(row["run_id"]),
        shift_key=str(row["shift_key"]),
        stratum=AuditStratum(
            value_bucket=str(row["value_bucket"]),
            zone_risk=str(row["zone_risk"]),
            confidence_bucket=str(row["confidence_bucket"]),
            archetype_family=str(row["archetype_family"]),
        ),
        gtin=str(row["gtin"]),
        location_key=str(row["location_key"]),
        zone_key=str(row["zone_key"]),
        selection_probability=Decimal(str(row["selection_probability"])),
        selected_at=_as_utc(row["selected_at"]),
        due_at=_as_utc(row["due_at"]),
        status=AuditSampleStatus(str(row["status"])),
        owner_role=str(row["owner_role"]),
        label_id=_uuid(row["label_id"]),
        frame_size=int(row["frame_size"]),
    )


def _audit_label_from_row(row: Mapping[Any, Any]) -> AuditLabelRecord:
    return AuditLabelRecord(
        label_id=UUID(str(row["label_id"])),
        sample_id=UUID(str(row["sample_id"])),
        run_id=str(row["run_id"]),
        outcome=OutcomeKind(str(row["outcome"])),
        source=str(row["source"]),
        stratum=AuditStratum(
            value_bucket=str(row["value_bucket"]),
            zone_risk=str(row["zone_risk"]),
            confidence_bucket=str(row["confidence_bucket"]),
            archetype_family=str(row["archetype_family"]),
        ),
        selection_probability=Decimal(str(row["selection_probability"])),
        recorded_at=_as_utc(row["recorded_at"]),
    )


def _checkpoint_from_row(row: Mapping[Any, Any]) -> CheckpointRecord:
    return CheckpointRecord(
        checkpoint_id=UUID(str(row["checkpoint_id"])),
        run_id=str(row["run_id"]),
        simulated_day=row["simulated_day"],
        status=CheckpointStatus(str(row["status"])),
        window_start=_as_utc(row["window_start"]),
        window_end=_as_utc(row["window_end"]),
        seed=int(row["seed"]),
        config_hash=bytes(row["config_hash"]).hex(),
        policy_version=str(row["policy_version"]),
        candidates_evaluated=int(row["candidates_evaluated"]),
        summary=dict(_json(row["summary"]) or {}),
        created_at=_as_utc(row["created_at"]),
        completed_at=_as_utc(row["completed_at"]) if row["completed_at"] else None,
        failure_reason=row["failure_reason"],
    )


def _candidate_from_row(row: Mapping[Any, Any]) -> CandidateRecord:
    return CandidateRecord(
        candidate_id=UUID(str(row["candidate_id"])),
        checkpoint_id=UUID(str(row["checkpoint_id"])),
        run_id=str(row["run_id"]),
        family=str(row["family"]),
        base_artifact_id=str(row["base_artifact_id"]),
        candidate_artifact_id=str(row["candidate_artifact_id"]),
        mutation=dict(_json(row["mutation"]) or {}),
        seed=int(row["seed"]),
        support=int(row["support"]),
        fitness=Decimal(str(row["fitness"])),
        cost_fitness=Decimal(str(row["cost_fitness"])),
        false_positive_rate=Decimal(str(row["false_positive_rate"])),
        compute_seconds=Decimal(str(row["compute_seconds"])),
        decision=CandidateDecision(str(row["decision"])),
        reason_code=CandidateReason(str(row["reason_code"])),
    )


def _family_state_from_row(row: Mapping[Any, Any]) -> FamilyStateRecord:
    return FamilyStateRecord(
        run_id=str(row["run_id"]),
        family=str(row["family"]),
        state=FamilyState(str(row["state"])),
        active_artifact_id=row["active_artifact_id"],
        precision=_decimal(row["precision"]),
        evaluations=int(row["evaluations"]),
        reason=row["reason"],
        updated_at=_as_utc(row["updated_at"]) if row["updated_at"] else None,
        version=int(row["version"]),
    )


def _retirement_from_row(row: Mapping[Any, Any]) -> RetirementRecord:
    return RetirementRecord(
        retirement_id=UUID(str(row["retirement_id"])),
        run_id=str(row["run_id"]),
        family=str(row["family"]),
        action=RetirementAction(str(row["action"])),
        reason=str(row["reason"]),
        actor_role=str(row["actor_role"]),
        created_at=_as_utc(row["created_at"]),
    )


class PostgresLearningRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # ------------------------------------------------------------------ fitness
    def save_fitness(
        self, record: FitnessRecord, *, expected_version: int | None = None
    ) -> FitnessRecord:
        with self._engine.begin() as connection:
            inserted = connection.execute(
                text(
                    """
                    INSERT INTO learning.fitness
                        (run_id, family, artifact_id, tp, fp, excluded_inconclusive,
                         excluded_duplicate, excluded_superseded, value_tp_cents,
                         value_fp_cents, last_label_at, version)
                    VALUES
                        (:run_id, :family, :artifact_id, :tp, :fp, :excluded_inconclusive,
                         :excluded_duplicate, :excluded_superseded, :value_tp_cents,
                         :value_fp_cents, :last_label_at, :version)
                    ON CONFLICT (run_id, family, artifact_id) DO NOTHING
                    """
                ),
                {
                    "run_id": record.run_id,
                    "family": record.family,
                    "artifact_id": record.artifact_id,
                    "tp": record.tp,
                    "fp": record.fp,
                    "excluded_inconclusive": record.excluded_inconclusive,
                    "excluded_duplicate": record.excluded_duplicate,
                    "excluded_superseded": record.excluded_superseded,
                    "value_tp_cents": record.value_tp_cents,
                    "value_fp_cents": record.value_fp_cents,
                    "last_label_at": record.last_label_at,
                    "version": record.version,
                },
            )
            if inserted.rowcount == 0:
                result = connection.execute(
                    text(
                        """
                        UPDATE learning.fitness
                        SET tp=:tp, fp=:fp,
                            excluded_inconclusive=:excluded_inconclusive,
                            excluded_duplicate=:excluded_duplicate,
                            excluded_superseded=:excluded_superseded,
                            value_tp_cents=:value_tp_cents,
                            value_fp_cents=:value_fp_cents,
                            last_label_at=:last_label_at,
                            version=:version
                        WHERE run_id=:run_id AND family=:family
                          AND artifact_id=:artifact_id AND version=:expected_version
                        """
                    ),
                    {
                        "run_id": record.run_id,
                        "family": record.family,
                        "artifact_id": record.artifact_id,
                        "tp": record.tp,
                        "fp": record.fp,
                        "excluded_inconclusive": record.excluded_inconclusive,
                        "excluded_duplicate": record.excluded_duplicate,
                        "excluded_superseded": record.excluded_superseded,
                        "value_tp_cents": record.value_tp_cents,
                        "value_fp_cents": record.value_fp_cents,
                        "last_label_at": record.last_label_at,
                        "version": record.version,
                        "expected_version": (
                            expected_version if expected_version is not None else record.version - 1
                        ),
                    },
                )
                if result.rowcount == 0:
                    raise AggregateVersionConflict("fitness version mismatch")
        return record

    def get_fitness(self, run_id: str, family: str, artifact_id: str) -> FitnessRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM learning.fitness "
                        "WHERE run_id=:run_id AND family=:family AND artifact_id=:artifact_id"
                    ),
                    {"run_id": run_id, "family": family, "artifact_id": artifact_id},
                )
                .mappings()
                .first()
            )
        return _fitness_from_row(row) if row else None

    def list_fitness(self, run_id: str) -> Sequence[FitnessRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.fitness WHERE run_id=:run_id "
                    "ORDER BY family, artifact_id"
                ),
                {"run_id": run_id},
            ).mappings()
            return tuple(_fitness_from_row(row) for row in rows)

    # ------------------------------------------------------------------ credit
    def save_credit(self, record: CreditRecord) -> CreditRecord:
        with self._engine.begin() as connection:
            existing = (
                connection.execute(
                    text(
                        "SELECT * FROM learning.credit WHERE outcome_id=:outcome_id "
                        "AND family=:family AND artifact_id=:artifact_id AND role=:role"
                    ),
                    {
                        "outcome_id": str(record.outcome_id),
                        "family": record.family,
                        "artifact_id": record.artifact_id,
                        "role": record.role.value,
                    },
                )
                .mappings()
                .first()
            )
            if existing is not None:
                return _credit_from_row(existing)
            connection.execute(
                text(
                    """
                    INSERT INTO learning.credit
                        (credit_id, run_id, case_id, outcome_id, family, artifact_id, role,
                         probability, score, outcome, credit_kind, weight, attribution_rule,
                         recorded_at, value_at_risk_cents, false_positive_cents)
                    VALUES
                        (:credit_id, :run_id, :case_id, :outcome_id, :family, :artifact_id,
                         :role, :probability, :score, :outcome, :credit_kind, :weight,
                         :attribution_rule, :recorded_at, :value_at_risk_cents,
                         :false_positive_cents)
                    """
                ),
                {
                    "credit_id": str(record.credit_id),
                    "run_id": record.run_id,
                    "case_id": str(record.case_id),
                    "outcome_id": str(record.outcome_id),
                    "family": record.family,
                    "artifact_id": record.artifact_id,
                    "role": record.role.value,
                    "probability": record.probability,
                    "score": record.score,
                    "outcome": record.outcome.value,
                    "credit_kind": record.credit_kind.value,
                    "weight": record.weight,
                    "attribution_rule": record.attribution_rule,
                    "recorded_at": record.recorded_at,
                    "value_at_risk_cents": record.value_at_risk_cents,
                    "false_positive_cents": record.false_positive_cents,
                },
            )
        return record

    def list_credits(self, run_id: str, *, limit: int = 1000) -> Sequence[CreditRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.credit WHERE run_id=:run_id "
                    "ORDER BY recorded_at, credit_id LIMIT :limit"
                ),
                {"run_id": run_id, "limit": limit},
            ).mappings()
            return tuple(_credit_from_row(row) for row in rows)

    def credits_for_outcome(self, outcome_id: UUID) -> Sequence[CreditRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.credit WHERE outcome_id=:outcome_id "
                    "ORDER BY role, family, artifact_id"
                ),
                {"outcome_id": str(outcome_id)},
            ).mappings()
            return tuple(_credit_from_row(row) for row in rows)

    # ------------------------------------------------------------------ memory
    def save_memory(
        self, record: SignatureMemoryRecord, *, expected_version: int | None = None
    ) -> SignatureMemoryRecord:
        key = record.key
        values = {
            "run_id": key.run_id,
            "archetype_family": key.archetype_family,
            "sku_family": key.sku_family,
            "zone_key": key.zone_key,
            "shift_type": key.shift_type,
            "detector_family": key.detector_family,
            "hit_count": record.hit_count,
            "last_outcome": record.last_outcome.value if record.last_outcome else None,
            "last_outcome_at": record.last_outcome_at,
            "last_outcome_id": (str(record.last_outcome_id) if record.last_outcome_id else None),
            "last_case_id": str(record.last_case_id) if record.last_case_id else None,
            "prefill_action": record.prefill_action,
            "prefill_level": record.prefill_level,
            "severity_uplift": record.severity_uplift,
            "version": record.version,
        }
        with self._engine.begin() as connection:
            inserted = connection.execute(
                text(
                    """
                    INSERT INTO learning.signature_memory
                        (run_id, archetype_family, sku_family, zone_key, shift_type,
                         detector_family, hit_count, last_outcome, last_outcome_at,
                         last_outcome_id, last_case_id, prefill_action, prefill_level,
                         severity_uplift, version)
                    VALUES
                        (:run_id, :archetype_family, :sku_family, :zone_key, :shift_type,
                         :detector_family, :hit_count, :last_outcome, :last_outcome_at,
                         :last_outcome_id, :last_case_id, :prefill_action, :prefill_level,
                         :severity_uplift, :version)
                    ON CONFLICT (run_id, archetype_family, sku_family, zone_key, shift_type,
                                 detector_family) DO NOTHING
                    """
                ),
                values,
            )
            if inserted.rowcount == 0:
                result = connection.execute(
                    text(
                        """
                        UPDATE learning.signature_memory
                        SET hit_count=:hit_count, last_outcome=:last_outcome,
                            last_outcome_at=:last_outcome_at,
                            last_outcome_id=:last_outcome_id,
                            last_case_id=:last_case_id,
                            prefill_action=:prefill_action,
                            prefill_level=:prefill_level,
                            severity_uplift=:severity_uplift,
                            version=:version
                        WHERE run_id=:run_id AND archetype_family=:archetype_family
                          AND sku_family=:sku_family AND zone_key=:zone_key
                          AND shift_type=:shift_type AND detector_family=:detector_family
                          AND version=:expected_version
                        """
                    ),
                    {
                        **values,
                        "expected_version": (
                            expected_version if expected_version is not None else record.version - 1
                        ),
                    },
                )
                if result.rowcount == 0:
                    raise AggregateVersionConflict("memory version mismatch")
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
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM learning.signature_memory WHERE run_id=:run_id "
                        "AND archetype_family=:archetype_family AND sku_family=:sku_family "
                        "AND zone_key=:zone_key AND shift_type=:shift_type "
                        "AND detector_family=:detector_family"
                    ),
                    {
                        "run_id": run_id,
                        "archetype_family": archetype_family,
                        "sku_family": sku_family,
                        "zone_key": zone_key,
                        "shift_type": shift_type,
                        "detector_family": detector_family,
                    },
                )
                .mappings()
                .first()
            )
        return _memory_from_row(row) if row else None

    def list_memory(self, run_id: str, *, limit: int = 100) -> Sequence[SignatureMemoryRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.signature_memory WHERE run_id=:run_id "
                    "ORDER BY hit_count DESC, archetype_family, sku_family LIMIT :limit"
                ),
                {"run_id": run_id, "limit": limit},
            ).mappings()
            return tuple(_memory_from_row(row) for row in rows)

    # ------------------------------------------------------------------ calibration
    def save_calibration(self, rows: Sequence[CalibrationStat]) -> Sequence[CalibrationStat]:
        with self._engine.begin() as connection:
            for row in rows:
                connection.execute(
                    text(
                        """
                        INSERT INTO learning.calibration_stats
                            (run_id, family, artifact_id, bin_index, lower, upper,
                             positives, negatives, version)
                        VALUES
                            (:run_id, :family, :artifact_id, :bin_index, :lower, :upper,
                             :positives, :negatives, :version)
                        ON CONFLICT (run_id, family, artifact_id, bin_index) DO UPDATE
                        SET positives=EXCLUDED.positives, negatives=EXCLUDED.negatives,
                            version=EXCLUDED.version
                        """
                    ),
                    {
                        "run_id": row.run_id,
                        "family": row.family,
                        "artifact_id": row.artifact_id,
                        "bin_index": row.bin_index,
                        "lower": row.lower,
                        "upper": row.upper,
                        "positives": row.positives,
                        "negatives": row.negatives,
                        "version": row.version,
                    },
                )
        return rows

    def list_calibration(self, run_id: str, family: str | None = None) -> Sequence[CalibrationStat]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.calibration_stats WHERE run_id=:run_id "
                    "AND (CAST(:family AS text) IS NULL OR family=CAST(:family AS text)) "
                    "ORDER BY family, artifact_id, bin_index"
                ),
                {"run_id": run_id, "family": family},
            ).mappings()
            return tuple(
                CalibrationStat(
                    run_id=str(row["run_id"]),
                    family=str(row["family"]),
                    artifact_id=str(row["artifact_id"]),
                    bin_index=int(row["bin_index"]),
                    lower=Decimal(str(row["lower"])),
                    upper=Decimal(str(row["upper"])),
                    positives=int(row["positives"]),
                    negatives=int(row["negatives"]),
                    version=int(row["version"]),
                )
                for row in rows
            )

    # ------------------------------------------------------------------ audits
    def save_audit_sample(self, record: AuditSampleRecord) -> AuditSampleRecord:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO learning.audit_sample
                        (sample_id, run_id, shift_key, stratum, value_bucket, zone_risk,
                         confidence_bucket, archetype_family, gtin, location_key, zone_key,
                         selection_probability, selected_at, due_at, status, owner_role,
                         frame_size)
                    VALUES
                        (:sample_id, :run_id, :shift_key, :stratum, :value_bucket, :zone_risk,
                         :confidence_bucket, :archetype_family, :gtin, :location_key,
                         :zone_key, :selection_probability, :selected_at, :due_at, :status,
                         :owner_role, :frame_size)
                    ON CONFLICT (run_id, shift_key, gtin, location_key) DO NOTHING
                    """
                ),
                {
                    "sample_id": str(record.sample_id),
                    "run_id": record.run_id,
                    "shift_key": record.shift_key,
                    "stratum": record.stratum.key(),
                    "value_bucket": record.stratum.value_bucket,
                    "zone_risk": record.stratum.zone_risk,
                    "confidence_bucket": record.stratum.confidence_bucket,
                    "archetype_family": record.stratum.archetype_family,
                    "gtin": record.gtin,
                    "location_key": record.location_key,
                    "zone_key": record.zone_key,
                    "selection_probability": record.selection_probability,
                    "selected_at": record.selected_at,
                    "due_at": record.due_at,
                    "status": record.status.value,
                    "owner_role": record.owner_role,
                    "frame_size": record.frame_size,
                },
            )
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM learning.audit_sample WHERE run_id=:run_id "
                        "AND shift_key=:shift_key AND gtin=:gtin AND location_key=:location_key"
                    ),
                    {
                        "run_id": record.run_id,
                        "shift_key": record.shift_key,
                        "gtin": record.gtin,
                        "location_key": record.location_key,
                    },
                )
                .mappings()
                .first()
            )
        if row is None:  # pragma: no cover - defensive
            raise ValueError("audit sample was not stored")
        return _audit_sample_from_row(row)

    def get_audit_sample(self, sample_id: UUID) -> AuditSampleRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM learning.audit_sample WHERE sample_id=:sample_id"),
                    {"sample_id": str(sample_id)},
                )
                .mappings()
                .first()
            )
        return _audit_sample_from_row(row) if row else None

    def list_audit_samples(
        self, run_id: str, *, shift_key: str | None = None, limit: int = 1000
    ) -> Sequence[AuditSampleRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.audit_sample WHERE run_id=:run_id "
                    "AND (CAST(:shift_key AS text) IS NULL OR shift_key=CAST(:shift_key AS text)) "
                    "ORDER BY stratum, gtin, location_key LIMIT :limit"
                ),
                {"run_id": run_id, "shift_key": shift_key, "limit": limit},
            ).mappings()
            return tuple(_audit_sample_from_row(row) for row in rows)

    def update_audit_sample_status(
        self, sample_id: UUID, *, status: str, label_id: UUID | None = None
    ) -> AuditSampleRecord:
        with self._engine.begin() as connection:
            result = connection.execute(
                text(
                    "UPDATE learning.audit_sample SET status=:status, "
                    "label_id=COALESCE(:label_id, label_id) WHERE sample_id=:sample_id"
                ),
                {
                    "status": status,
                    "label_id": str(label_id) if label_id is not None else None,
                    "sample_id": str(sample_id),
                },
            )
            if result.rowcount == 0:
                raise ValueError("audit sample does not exist")
        sample = self.get_audit_sample(sample_id)
        if sample is None:  # pragma: no cover - defensive
            raise ValueError("audit sample does not exist")
        return sample

    def save_audit_label(self, record: AuditLabelRecord) -> AuditLabelRecord:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO learning.audit_label
                        (label_id, sample_id, run_id, outcome, source, stratum,
                         value_bucket, zone_risk, confidence_bucket, archetype_family,
                         selection_probability, recorded_at)
                    VALUES
                        (:label_id, :sample_id, :run_id, :outcome, :source, :stratum,
                         :value_bucket, :zone_risk, :confidence_bucket, :archetype_family,
                         :selection_probability, :recorded_at)
                    ON CONFLICT (sample_id) DO NOTHING
                    """
                ),
                {
                    "label_id": str(record.label_id),
                    "sample_id": str(record.sample_id),
                    "run_id": record.run_id,
                    "outcome": record.outcome.value,
                    "source": record.source,
                    "stratum": record.stratum.key(),
                    "value_bucket": record.stratum.value_bucket,
                    "zone_risk": record.stratum.zone_risk,
                    "confidence_bucket": record.stratum.confidence_bucket,
                    "archetype_family": record.stratum.archetype_family,
                    "selection_probability": record.selection_probability,
                    "recorded_at": record.recorded_at,
                },
            )
            row = (
                connection.execute(
                    text("SELECT * FROM learning.audit_label WHERE sample_id=:sample_id"),
                    {"sample_id": str(record.sample_id)},
                )
                .mappings()
                .first()
            )
        if row is None:  # pragma: no cover - defensive
            raise ValueError("audit label was not stored")
        return _audit_label_from_row(row)

    def list_audit_labels(
        self, run_id: str, *, shift_key: str | None = None, limit: int = 1000
    ) -> Sequence[AuditLabelRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT l.* FROM learning.audit_label l
                    JOIN learning.audit_sample s ON s.sample_id = l.sample_id
                    WHERE l.run_id=:run_id
                      AND (CAST(:shift_key AS text) IS NULL OR s.shift_key=CAST(:shift_key AS text))
                    ORDER BY l.recorded_at, l.label_id LIMIT :limit
                    """
                ),
                {"run_id": run_id, "shift_key": shift_key, "limit": limit},
            ).mappings()
            return tuple(_audit_label_from_row(row) for row in rows)

    def get_audit_label_for_sample(self, sample_id: UUID) -> AuditLabelRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM learning.audit_label WHERE sample_id=:sample_id"),
                    {"sample_id": str(sample_id)},
                )
                .mappings()
                .first()
            )
        return _audit_label_from_row(row) if row else None

    # ------------------------------------------------------------------ checkpoints
    def save_checkpoint(self, record: CheckpointRecord) -> CheckpointRecord:
        with self._engine.begin() as connection:
            try:
                connection.execute(
                    text(
                        """
                        INSERT INTO learning.checkpoint
                            (checkpoint_id, run_id, simulated_day, status, window_start,
                             window_end, seed, config_hash, policy_version,
                             candidates_evaluated, summary, created_at, completed_at,
                             failure_reason)
                        VALUES
                            (:checkpoint_id, :run_id, :simulated_day, :status, :window_start,
                             :window_end, :seed, :config_hash, :policy_version,
                             :candidates_evaluated, CAST(:summary AS jsonb), :created_at,
                             :completed_at, :failure_reason)
                        """
                    ),
                    {
                        "checkpoint_id": str(record.checkpoint_id),
                        "run_id": record.run_id,
                        "simulated_day": record.simulated_day,
                        "status": record.status.value,
                        "window_start": record.window_start,
                        "window_end": record.window_end,
                        "seed": record.seed,
                        "config_hash": bytes.fromhex(record.config_hash),
                        "policy_version": record.policy_version,
                        "candidates_evaluated": record.candidates_evaluated,
                        "summary": json.dumps(dict(record.summary), sort_keys=True),
                        "created_at": record.created_at,
                        "completed_at": record.completed_at,
                        "failure_reason": record.failure_reason,
                    },
                )
            except IntegrityError:
                existing = self.find_checkpoint(record.run_id, record.simulated_day)
                if existing is None:
                    raise
                return existing
        return record

    def get_checkpoint(self, checkpoint_id: UUID) -> CheckpointRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM learning.checkpoint WHERE checkpoint_id=:checkpoint_id"),
                    {"checkpoint_id": str(checkpoint_id)},
                )
                .mappings()
                .first()
            )
        return _checkpoint_from_row(row) if row else None

    def find_checkpoint(self, run_id: str, simulated_day: date) -> CheckpointRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM learning.checkpoint WHERE run_id=:run_id "
                        "AND simulated_day=:simulated_day"
                    ),
                    {"run_id": run_id, "simulated_day": simulated_day},
                )
                .mappings()
                .first()
            )
        return _checkpoint_from_row(row) if row else None

    def update_checkpoint(self, record: CheckpointRecord) -> CheckpointRecord:
        with self._engine.begin() as connection:
            result = connection.execute(
                text(
                    """
                    UPDATE learning.checkpoint
                    SET status=:status, candidates_evaluated=:candidates_evaluated,
                        summary=CAST(:summary AS jsonb), completed_at=:completed_at,
                        failure_reason=:failure_reason
                    WHERE checkpoint_id=:checkpoint_id
                    """
                ),
                {
                    "checkpoint_id": str(record.checkpoint_id),
                    "status": record.status.value,
                    "candidates_evaluated": record.candidates_evaluated,
                    "summary": json.dumps(dict(record.summary), sort_keys=True),
                    "completed_at": record.completed_at,
                    "failure_reason": record.failure_reason,
                },
            )
            if result.rowcount == 0:
                raise ValueError("checkpoint does not exist")
        return record

    def list_checkpoints(self, run_id: str, *, limit: int = 100) -> Sequence[CheckpointRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.checkpoint WHERE run_id=:run_id "
                    "ORDER BY simulated_day, checkpoint_id LIMIT :limit"
                ),
                {"run_id": run_id, "limit": limit},
            ).mappings()
            return tuple(_checkpoint_from_row(row) for row in rows)

    # ------------------------------------------------------------------ candidates
    def save_candidate(self, record: CandidateRecord) -> CandidateRecord:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO learning.candidate
                        (candidate_id, checkpoint_id, run_id, family, base_artifact_id,
                         candidate_artifact_id, mutation, seed, support, fitness,
                         cost_fitness, false_positive_rate, compute_seconds, decision,
                         reason_code)
                    VALUES
                        (:candidate_id, :checkpoint_id, :run_id, :family, :base_artifact_id,
                         :candidate_artifact_id, CAST(:mutation AS jsonb), :seed,
                         :support, :fitness,
                         :cost_fitness, :false_positive_rate, :compute_seconds, :decision,
                         :reason_code)
                    ON CONFLICT (checkpoint_id, family, candidate_artifact_id) DO NOTHING
                    """
                ),
                {
                    "candidate_id": str(record.candidate_id),
                    "checkpoint_id": str(record.checkpoint_id),
                    "run_id": record.run_id,
                    "family": record.family,
                    "base_artifact_id": record.base_artifact_id,
                    "candidate_artifact_id": record.candidate_artifact_id,
                    "mutation": json.dumps(dict(record.mutation), sort_keys=True),
                    "seed": record.seed,
                    "support": record.support,
                    "fitness": record.fitness,
                    "cost_fitness": record.cost_fitness,
                    "false_positive_rate": record.false_positive_rate,
                    "compute_seconds": record.compute_seconds,
                    "decision": record.decision.value,
                    "reason_code": record.reason_code.value,
                },
            )
            row = (
                connection.execute(
                    text("SELECT * FROM learning.candidate WHERE candidate_id=:candidate_id"),
                    {"candidate_id": str(record.candidate_id)},
                )
                .mappings()
                .first()
            )
        if row is None:  # pragma: no cover - defensive
            raise ValueError("candidate was not stored")
        return _candidate_from_row(row)

    def list_candidates(self, checkpoint_id: UUID) -> Sequence[CandidateRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.candidate WHERE checkpoint_id=:checkpoint_id "
                    "ORDER BY family, candidate_id"
                ),
                {"checkpoint_id": str(checkpoint_id)},
            ).mappings()
            return tuple(_candidate_from_row(row) for row in rows)

    # ------------------------------------------------------------------ family state
    def save_family_state(
        self, record: FamilyStateRecord, *, expected_version: int
    ) -> FamilyStateRecord:
        with self._engine.begin() as connection:
            inserted = connection.execute(
                text(
                    """
                    INSERT INTO learning.family_state
                        (run_id, family, state, active_artifact_id, precision, evaluations,
                         reason, updated_at, version)
                    VALUES
                        (:run_id, :family, :state, :active_artifact_id, :precision,
                         :evaluations, :reason, :updated_at, :version)
                    ON CONFLICT (run_id, family) DO NOTHING
                    """
                ),
                {
                    "run_id": record.run_id,
                    "family": record.family,
                    "state": record.state.value,
                    "active_artifact_id": record.active_artifact_id,
                    "precision": record.precision,
                    "evaluations": record.evaluations,
                    "reason": record.reason,
                    "updated_at": record.updated_at,
                    "version": record.version,
                },
            )
            if inserted.rowcount == 0:
                result = connection.execute(
                    text(
                        """
                        UPDATE learning.family_state
                        SET state=:state, active_artifact_id=:active_artifact_id,
                            precision=:precision, evaluations=:evaluations,
                            reason=:reason, updated_at=:updated_at, version=:version
                        WHERE run_id=:run_id AND family=:family AND version=:expected_version
                        """
                    ),
                    {
                        "run_id": record.run_id,
                        "family": record.family,
                        "state": record.state.value,
                        "active_artifact_id": record.active_artifact_id,
                        "precision": record.precision,
                        "evaluations": record.evaluations,
                        "reason": record.reason,
                        "updated_at": record.updated_at,
                        "version": record.version,
                        "expected_version": expected_version,
                    },
                )
                if result.rowcount == 0:
                    raise AggregateVersionConflict("family state version mismatch")
        return record

    def get_family_state(self, run_id: str, family: str) -> FamilyStateRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM learning.family_state "
                        "WHERE run_id=:run_id AND family=:family"
                    ),
                    {"run_id": run_id, "family": family},
                )
                .mappings()
                .first()
            )
        return _family_state_from_row(row) if row else None

    def list_family_states(self, run_id: str) -> Sequence[FamilyStateRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text("SELECT * FROM learning.family_state WHERE run_id=:run_id ORDER BY family"),
                {"run_id": run_id},
            ).mappings()
            return tuple(_family_state_from_row(row) for row in rows)

    # ------------------------------------------------------------------ retirement
    def save_retirement(self, record: RetirementRecord) -> RetirementRecord:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO learning.retirement
                        (retirement_id, run_id, family, action, reason, actor_role, created_at)
                    VALUES
                        (:retirement_id, :run_id, :family, :action, :reason, :actor_role,
                         :created_at)
                    ON CONFLICT (retirement_id) DO NOTHING
                    """
                ),
                {
                    "retirement_id": str(record.retirement_id),
                    "run_id": record.run_id,
                    "family": record.family,
                    "action": record.action.value,
                    "reason": record.reason,
                    "actor_role": record.actor_role,
                    "created_at": record.created_at,
                },
            )
            row = (
                connection.execute(
                    text("SELECT * FROM learning.retirement WHERE retirement_id=:retirement_id"),
                    {"retirement_id": str(record.retirement_id)},
                )
                .mappings()
                .first()
            )
        if row is None:  # pragma: no cover - defensive
            raise ValueError("retirement was not stored")
        return _retirement_from_row(row)

    def list_retirements(
        self, run_id: str, family: str | None = None
    ) -> Sequence[RetirementRecord]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT * FROM learning.retirement WHERE run_id=:run_id "
                    "AND (CAST(:family AS text) IS NULL OR family=CAST(:family AS text)) "
                    "ORDER BY created_at, retirement_id"
                ),
                {"run_id": run_id, "family": family},
            ).mappings()
            return tuple(_retirement_from_row(row) for row in rows)


def _credit_from_row(row: Mapping[Any, Any]) -> CreditRecord:
    return CreditRecord(
        credit_id=UUID(str(row["credit_id"])),
        run_id=str(row["run_id"]),
        case_id=UUID(str(row["case_id"])),
        outcome_id=UUID(str(row["outcome_id"])),
        family=str(row["family"]),
        artifact_id=str(row["artifact_id"]),
        role=CreditRole(str(row["role"])),
        probability=Decimal(str(row["probability"])),
        score=_decimal(row["score"]),
        outcome=OutcomeKind(str(row["outcome"])),
        credit_kind=CreditKind(str(row["credit_kind"])),
        weight=Decimal(str(row["weight"])),
        attribution_rule=str(row["attribution_rule"]),
        recorded_at=_as_utc(row["recorded_at"]),
        value_at_risk_cents=int(row["value_at_risk_cents"]),
        false_positive_cents=int(row["false_positive_cents"]),
    )


__all__ = ["PostgresLearningRepository"]

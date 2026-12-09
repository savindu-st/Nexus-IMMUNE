"""PostgreSQL Phase 4 alarm, artifact and registry repository.

Alarms and artifacts are append-only and immutable; the registry row is the only mutable
pointer. No foreign key crosses into ``sim_truth``: an artifact ID is an opaque content hash.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text

from immune.domain.cases import EvidenceReason
from immune.domain.detection import (
    ArtifactManifest,
    DetectionAlarm,
    DetectorFamily,
    DetectorResult,
    PromotionRecord,
    RegistryEntry,
)


def _as_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _artifact_row(row: Mapping[Any, Any]) -> ArtifactManifest:
    payload = dict(row["manifest_json"] or {})
    return ArtifactManifest(
        family=str(row["family"]),
        version=str(row["version"]),
        scope=str(row["scope"]),
        params=dict(payload.get("params", {})),
        preprocessing=tuple(payload.get("preprocessing", ())),
        calibration=dict(payload.get("calibration", {})),
        feature_schema_version=str(row["feature_schema_version"]),
        training_manifest_hash=str(row["training_manifest_hash"]),
        training_split=str(row["training_split"]),
        code_version=str(row["code_version"]),
        dependency_lock_hash=str(row["dependency_lock_hash"]),
        created_at=_as_utc(row["created_at"]),
        content_hash=str(row["artifact_id"]),
    )


def _alarm_row(row: Mapping[Any, Any]) -> DetectionAlarm:
    payload = dict(row["evidence_json"] or {})
    result_raw = payload["result"]
    result = DetectorResult(
        family=DetectorFamily(result_raw["family"]),
        archetype_family=str(result_raw["archetype_family"]),
        reason_code=EvidenceReason(result_raw["reason_code"]),
        artifact_id=str(result_raw["artifact_id"]),
        gtin=str(result_raw["gtin"]),
        location_key=str(result_raw["location_key"]),
        lot_id=result_raw.get("lot_id"),
        zone_key=result_raw.get("zone_key"),
        feature_window_ids=tuple(
            UUID(str(value)) for value in result_raw.get("feature_window_ids", [])
        ),
        feature_versions=tuple(int(value) for value in result_raw.get("feature_versions", [])),
        feature_values=dict(result_raw.get("feature_values", {})),
        context=dict(result_raw.get("context", {})),
        context_level=str(result_raw["context_level"]),
        shrinkage=Decimal(str(result_raw["shrinkage"])),
        effective_sample=Decimal(str(result_raw["effective_sample"])),
        baseline_value=Decimal(str(result_raw["baseline_value"])),
        variance_floor=Decimal(str(result_raw["variance_floor"])),
        score=Decimal(str(result_raw["score"])),
        threshold=Decimal(str(result_raw["threshold"])),
        score_components={
            str(key): Decimal(str(value))
            for key, value in result_raw.get("score_components", {}).items()
        },
        calibrated_probability=(
            Decimal(str(result_raw["calibrated_probability"]))
            if result_raw.get("calibrated_probability") is not None
            else None
        ),
        event_ids=tuple(UUID(str(value)) for value in result_raw.get("event_ids", [])),
        evidence_window_start=datetime.fromisoformat(
            str(result_raw["evidence_window_start"]).replace("Z", "+00:00")
        ),
        evidence_window_end=datetime.fromisoformat(
            str(result_raw["evidence_window_end"]).replace("Z", "+00:00")
        ),
        state_revision=int(result_raw["state_revision"]),
        state_hash=str(result_raw["state_hash"]),
        policy_version=str(result_raw["policy_version"]),
        feature_schema_version=str(result_raw["feature_schema_version"]),
    )
    return DetectionAlarm(
        alarm_id=UUID(str(payload["alarm_id"])),
        run_id=str(payload["run_id"]),
        result=result,
        raised_at=datetime.fromisoformat(str(payload["raised_at"]).replace("Z", "+00:00")),
        provisional=bool(payload.get("provisional", True)),
        opens_case=bool(payload.get("opens_case", True)),
    )


class PostgresDetectionAlarmRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save_alarm(self, alarm: DetectionAlarm) -> DetectionAlarm:
        payload = json.dumps(alarm.evidence_json(), sort_keys=True, separators=(",", ":"))
        with self._engine.begin() as connection:
            existing = connection.execute(
                text("SELECT evidence_json FROM triage.alarm WHERE alarm_id = :alarm_id"),
                {"alarm_id": alarm.alarm_id},
            ).scalar_one_or_none()
            if existing is not None:
                if json.dumps(existing, sort_keys=True, separators=(",", ":")) != payload:
                    raise ValueError("alarm ID collision with different evidence")
                return alarm
            connection.execute(
                text(
                    """
                    INSERT INTO triage.alarm (
                        alarm_id, run_id, family, archetype_family, gtin, location_key,
                        zone_key, lot_id, score, calibrated_probability, artifact_id,
                        feature_window_ids, feature_versions, feature_schema_version,
                        state_revision, state_hash, raised_at, provisional, opens_case,
                        evidence_json
                    ) VALUES (
                        :alarm_id, :run_id, :family, :archetype_family, :gtin, :location_key,
                        :zone_key, :lot_id, :score, :calibrated_probability, :artifact_id,
                        CAST(:feature_window_ids AS uuid[]), CAST(:feature_versions AS bigint[]),
                        :feature_schema_version, :state_revision, :state_hash, :raised_at,
                        :provisional, :opens_case, CAST(:evidence_json AS jsonb)
                    )
                    """
                ),
                {
                    "alarm_id": alarm.alarm_id,
                    "run_id": alarm.run_id,
                    "family": alarm.result.family.value,
                    "archetype_family": alarm.result.archetype_family,
                    "gtin": alarm.result.gtin,
                    "location_key": alarm.result.location_key,
                    "zone_key": alarm.result.zone_key,
                    "lot_id": alarm.result.lot_id,
                    "score": alarm.result.score,
                    "calibrated_probability": alarm.result.calibrated_probability,
                    "artifact_id": alarm.result.artifact_id,
                    "feature_window_ids": [str(value) for value in alarm.result.feature_window_ids],
                    "feature_versions": list(alarm.result.feature_versions),
                    "feature_schema_version": alarm.result.feature_schema_version,
                    "state_revision": alarm.result.state_revision,
                    "state_hash": alarm.result.state_hash,
                    "raised_at": alarm.raised_at,
                    "provisional": alarm.provisional,
                    "opens_case": alarm.opens_case,
                    "evidence_json": payload,
                },
            )
        return alarm

    def get_alarm(self, alarm_id: UUID) -> DetectionAlarm | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT evidence_json FROM triage.alarm WHERE alarm_id = :alarm_id"),
                    {"alarm_id": alarm_id},
                )
                .mappings()
                .first()
            )
        return _alarm_row(row) if row is not None else None

    def list_alarms(
        self, run_id: str, *, after: int = 0, limit: int = 100, family: str | None = None
    ) -> Sequence[DetectionAlarm]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT evidence_json FROM triage.alarm
                        WHERE run_id = :run_id
                          AND (CAST(:family AS text) IS NULL OR family = CAST(:family AS text))
                        ORDER BY raised_at, alarm_id
                        OFFSET :after LIMIT :limit
                        """
                    ),
                    {
                        "run_id": run_id,
                        "family": family,
                        "after": after,
                        "limit": limit,
                    },
                )
                .mappings()
                .all()
            )
        return tuple(_alarm_row(row) for row in rows)

    def save_artifact(self, manifest: ArtifactManifest) -> ArtifactManifest:
        payload = json.dumps(manifest.canonical_dict(), sort_keys=True, separators=(",", ":"))
        with self._engine.begin() as connection:
            existing = connection.execute(
                text(
                    "SELECT manifest_json FROM twin.detector_artifact "
                    "WHERE artifact_id = :artifact_id"
                ),
                {"artifact_id": manifest.artifact_id},
            ).scalar_one_or_none()
            if existing is not None:
                if json.dumps(existing, sort_keys=True, separators=(",", ":")) != payload:
                    raise ValueError("artifact ID collision with different metadata")
                return manifest
            connection.execute(
                text(
                    """
                    INSERT INTO twin.detector_artifact (
                        artifact_id, family, version, scope, feature_schema_version,
                        training_manifest_hash, training_split, code_version,
                        dependency_lock_hash, manifest_json
                    ) VALUES (
                        :artifact_id, :family, :version, :scope, :feature_schema_version,
                        :training_manifest_hash, :training_split, :code_version,
                        :dependency_lock_hash, CAST(:manifest_json AS jsonb)
                    )
                    """
                ),
                {
                    "artifact_id": manifest.artifact_id,
                    "family": manifest.family,
                    "version": manifest.version,
                    "scope": manifest.scope,
                    "feature_schema_version": manifest.feature_schema_version,
                    "training_manifest_hash": manifest.training_manifest_hash,
                    "training_split": manifest.training_split,
                    "code_version": manifest.code_version,
                    "dependency_lock_hash": manifest.dependency_lock_hash,
                    "manifest_json": payload,
                },
            )
        return manifest

    def get_artifact(self, artifact_id: str) -> ArtifactManifest | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM twin.detector_artifact WHERE artifact_id = :artifact_id"),
                    {"artifact_id": artifact_id},
                )
                .mappings()
                .first()
            )
        return _artifact_row(row) if row is not None else None

    def list_artifacts(self, family: str | None = None) -> Sequence[ArtifactManifest]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM twin.detector_artifact
                        WHERE (CAST(:family AS text) IS NULL OR family = :family)
                          AND manifest_json ? 'feature_schema_version'
                        ORDER BY family, version, artifact_id
                        """
                    ),
                    {"family": family},
                )
                .mappings()
                .all()
            )
        return tuple(_artifact_row(row) for row in rows)

    def active_artifact(self, family: str, scope: str = "run") -> RegistryEntry | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM twin.detector_registry "
                        "WHERE family = :family AND scope = :scope"
                    ),
                    {"family": family, "scope": scope},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return RegistryEntry(
            family=str(row["family"]),
            scope=str(row["scope"]),
            artifact_id=str(row["artifact_id"]),
            version=str(row["version"]),
            updated_at=_as_utc(row["updated_at"]),
        )

    def promote(
        self,
        *,
        family: str,
        scope: str,
        artifact_id: str,
        version: str,
        reason_code: str,
        actor_role: str,
        at: datetime,
    ) -> RegistryEntry:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO twin.detector_registry (
                        family, scope, artifact_id, version, updated_at
                    ) VALUES (:family, :scope, :artifact_id, :version, :updated_at)
                    ON CONFLICT (family, scope) DO UPDATE SET
                        artifact_id = EXCLUDED.artifact_id,
                        version = EXCLUDED.version,
                        updated_at = EXCLUDED.updated_at
                    """
                ),
                {
                    "family": family,
                    "scope": scope,
                    "artifact_id": artifact_id,
                    "version": version,
                    "updated_at": at,
                },
            )
        return RegistryEntry(
            family=family,
            scope=scope,
            artifact_id=artifact_id,
            version=version,
            updated_at=at,
        )

    def promote_record(self, record: PromotionRecord) -> PromotionRecord:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO twin.detector_promotion (
                        promotion_id, family, scope, from_artifact_id, to_artifact_id,
                        reason_code, actor_role, promoted_at
                    ) VALUES (
                        :promotion_id, :family, :scope, :from_artifact_id, :to_artifact_id,
                        :reason_code, :actor_role, :promoted_at
                    ) ON CONFLICT (promotion_id) DO NOTHING
                    """
                ),
                {
                    "promotion_id": record.promotion_id,
                    "family": record.family,
                    "scope": record.scope,
                    "from_artifact_id": record.from_artifact_id,
                    "to_artifact_id": record.to_artifact_id,
                    "reason_code": record.reason_code,
                    "actor_role": record.actor_role,
                    "promoted_at": record.promoted_at,
                },
            )
        return record

    def list_promotions(
        self, family: str | None = None, scope: str = "run"
    ) -> Sequence[PromotionRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM twin.detector_promotion
                        WHERE (CAST(:family AS text) IS NULL OR family = :family)
                          AND scope = :scope
                        ORDER BY promoted_at, promotion_id
                        """
                    ),
                    {"family": family, "scope": scope},
                )
                .mappings()
                .all()
            )
        return tuple(
            PromotionRecord(
                promotion_id=UUID(str(row["promotion_id"])),
                family=str(row["family"]),
                scope=str(row["scope"]),
                from_artifact_id=row["from_artifact_id"],
                to_artifact_id=str(row["to_artifact_id"]),
                reason_code=str(row["reason_code"]),
                actor_role=str(row["actor_role"]),
                promoted_at=_as_utc(row["promoted_at"]),
            )
            for row in rows
        )


__all__ = ["PostgresDetectionAlarmRepository"]

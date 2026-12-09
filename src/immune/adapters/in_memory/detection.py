"""In-memory Phase 4 alarm, artifact and registry repository.

Same semantics as PostgreSQL: alarms and artifacts are immutable, the registry pointer is
mutable, and promotion history is append-only. Used by tests, the in-process evaluation
harness and the dev profile.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from threading import RLock
from uuid import UUID

from immune.domain.detection import (
    ArtifactManifest,
    DetectionAlarm,
    PromotionRecord,
    RegistryEntry,
)


class InMemoryDetectionAlarmRepository:
    def __init__(self) -> None:
        self._alarms: dict[UUID, DetectionAlarm] = {}
        self._by_run: dict[str, list[UUID]] = {}
        self._artifacts: dict[str, ArtifactManifest] = {}
        self._registry: dict[tuple[str, str], RegistryEntry] = {}
        self._promotions: dict[tuple[str, str], list[PromotionRecord]] = {}
        self._lock = RLock()

    def save_alarm(self, alarm: DetectionAlarm) -> DetectionAlarm:
        with self._lock:
            existing = self._alarms.get(alarm.alarm_id)
            if existing is not None:
                if existing.canonical_dict() != alarm.canonical_dict():
                    raise ValueError("alarm ID collision with different evidence")
                return existing
            self._alarms[alarm.alarm_id] = alarm
            self._by_run.setdefault(alarm.run_id, []).append(alarm.alarm_id)
            return alarm

    def get_alarm(self, alarm_id: UUID) -> DetectionAlarm | None:
        with self._lock:
            return self._alarms.get(alarm_id)

    def list_alarms(
        self, run_id: str, *, after: int = 0, limit: int = 100, family: str | None = None
    ) -> Sequence[DetectionAlarm]:
        with self._lock:
            identifiers = sorted(
                (
                    value
                    for value in self._by_run.get(run_id, [])
                    if family is None or self._alarms[value].result.family.value == family
                ),
                key=lambda value: (
                    self._alarms[value].raised_at,
                    str(value),
                ),
            )
            return tuple(self._alarms[value] for value in identifiers[after : after + limit])

    def save_artifact(self, manifest: ArtifactManifest) -> ArtifactManifest:
        with self._lock:
            existing = self._artifacts.get(manifest.artifact_id)
            if existing is not None:
                if existing.canonical_dict() != manifest.canonical_dict():
                    raise ValueError("artifact ID collision")
                return existing
            self._artifacts[manifest.artifact_id] = manifest
            return manifest

    def get_artifact(self, artifact_id: str) -> ArtifactManifest | None:
        with self._lock:
            return self._artifacts.get(artifact_id)

    def list_artifacts(self, family: str | None = None) -> Sequence[ArtifactManifest]:
        with self._lock:
            rows = [
                value
                for value in self._artifacts.values()
                if family is None or value.family == family
            ]
            rows.sort(key=lambda value: (value.family, value.version, value.artifact_id))
            return tuple(rows)

    def active_artifact(self, family: str, scope: str = "run") -> RegistryEntry | None:
        with self._lock:
            return self._registry.get((family, scope))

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
        with self._lock:
            entry = RegistryEntry(
                family=family,
                scope=scope,
                artifact_id=artifact_id,
                version=version,
                updated_at=at,
            )
            self._registry[(family, scope)] = entry
            return entry

    def promote_record(self, record: PromotionRecord) -> PromotionRecord:
        with self._lock:
            rows = self._promotions.setdefault((record.family, record.scope), [])
            if any(row.promotion_id == record.promotion_id for row in rows):
                return next(row for row in rows if row.promotion_id == record.promotion_id)
            rows.append(record)
            return record

    def list_promotions(
        self, family: str | None = None, scope: str = "run"
    ) -> Sequence[PromotionRecord]:
        with self._lock:
            rows = [
                record
                for (record_family, record_scope), values in self._promotions.items()
                if (family is None or record_family == family) and record_scope == scope
                for record in values
            ]
            rows.sort(key=lambda row: (row.promoted_at, str(row.promotion_id)))
            return tuple(rows)


__all__ = ["InMemoryDetectionAlarmRepository"]

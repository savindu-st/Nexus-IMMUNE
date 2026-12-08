"""Phase 4 alarm, evidence and artifact registry use cases.

The alarm factory is the only path from a detector result to a case. It persists an
immutable alarm with a complete evidence body, then opens or attaches a case through the
stable case repository. Data-gap alarms are persisted with ``opens_case=False``.

Artifacts are immutable and content-addressed. Promotion only changes a registry pointer;
rollback points it back at the previous artifact. No active artifact is mutated.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid5

from immune.application.case_lifecycle import CaseLifecycleService
from immune.application.ports import (
    CaseRecord,
    CaseRepository,
    Clock,
    DetectionAlarmRepository,
)
from immune.domain.aggregates import CaseKey
from immune.domain.cases import EvidenceCard, EvidenceReason, ShadowAction
from immune.domain.detection import (
    DETECTION_NAMESPACE,
    ArtifactManifest,
    DetectionAlarm,
    DetectorResult,
    PromotionRecord,
    RegistryEntry,
    detection_alarm_id_for,
)
from immune.domain.errors import CaseKeyConflict, EvidenceConflict
from immune.domain.ids import case_id_for, evidence_id_for, shadow_action_id_for
from immune.observability.metrics import DETECTION_ALARMS, DETECTION_EVIDENCE_GAPS

QUANTITY = Decimal("0.001")


def alarm_from_result(
    *,
    run_id: str,
    result: DetectorResult,
    raised_at: datetime,
    opens_case: bool | None = None,
) -> DetectionAlarm:
    if result.calibrated_probability is None:
        raise ValueError(
            "a detection alarm requires a calibrated probability; calibrate before recording"
        )
    if opens_case is None:
        opens_case = result.reason_code is not EvidenceReason.DATA_GAP
    return DetectionAlarm(
        alarm_id=detection_alarm_id_for(
            run_id,
            result.family,
            f"{result.entity_key}|{result.lot_id or ''}",
            result.evidence_window_end,
            result.reason_code.value,
        ),
        run_id=run_id,
        result=result,
        raised_at=raised_at,
        provisional=True,
        opens_case=opens_case,
    )


def _evidence(
    *,
    alarm: DetectionAlarm,
    case: CaseRecord,
    version: int,
    created_at: datetime,
) -> EvidenceCard:
    result = alarm.result
    obligation_id = uuid5(DETECTION_NAMESPACE, f"{alarm.alarm_id}:evidence")
    return EvidenceCard(
        evidence_id=evidence_id_for(case.case_id, version),
        case_id=case.case_id,
        run_id=alarm.run_id,
        version=version,
        reason_code=result.reason_code,
        state_revision=result.state_revision,
        aggregate_version=result.state_revision,
        state_hash=result.state_hash,
        event_ids=tuple(dict.fromkeys(result.event_ids)),
        obligation_id=obligation_id,
        gtin=result.gtin,
        location_id=result.location_key,
        lot_id=result.lot_id or "unknown",
        qty=Decimal("0.000"),
        deadline=result.evidence_window_end,
        observed_at=result.evidence_window_end,
        provisional=alarm.provisional,
        policy_version=result.policy_version,
        created_at=created_at,
        state_basis="canonical",
        state_hash_version="twin.v2",
        feature_window_ids=result.feature_window_ids,
        canonical_state_revision=result.state_revision,
        finalized_at=result.evidence_window_end,
        alarm_id=alarm.alarm_id,
        detector_family=result.family.value,
        detector_artifact_id=result.artifact_id,
        feature_schema_version=result.feature_schema_version,
        feature_versions=result.feature_versions,
        detector_score=result.score,
        calibrated_probability=result.calibrated_probability,
        baseline_context=result.context_level,
        baseline_value=result.baseline_value,
        shrinkage=result.shrinkage,
        effective_sample=result.effective_sample,
        variance_floor=result.variance_floor,
    )


class DetectionAlarmService:
    def __init__(
        self,
        alarm_repository: DetectionAlarmRepository,
        case_repository: CaseRepository,
        clock: Clock,
        *,
        case_lifecycle: CaseLifecycleService | None = None,
        family_state_lookup: Callable[[str, str], str] | None = None,
    ) -> None:
        self._alarms = alarm_repository
        self._cases = case_repository
        self._clock = clock
        self._lifecycle = case_lifecycle
        self._family_state_lookup = family_state_lookup

    def record(
        self,
        *,
        run_id: str,
        result: DetectorResult,
        raised_at: datetime,
    ) -> DetectionAlarm | None:
        if (
            self._family_state_lookup is not None
            and self._family_state_lookup(run_id, result.family.value) == "retired"
        ):
            DETECTION_ALARMS.labels(result.family.value, result.archetype_family, "retired").inc()
            return None
        existing = self._alarms.get_alarm(
            detection_alarm_id_for(
                run_id,
                result.family,
                f"{result.entity_key}|{result.lot_id or ''}",
                result.evidence_window_end,
                result.reason_code.value,
            )
        )
        if existing is not None:
            if existing.opens_case:
                self._attach_case(existing)
            return existing
        alarm = alarm_from_result(run_id=run_id, result=result, raised_at=raised_at)
        saved = self._alarms.save_alarm(alarm)
        DETECTION_ALARMS.labels(
            saved.result.family.value,
            saved.result.archetype_family,
            "case" if saved.opens_case else "data_quality",
        ).inc()
        if not (
            saved.result.artifact_id
            and saved.result.feature_window_ids
            and saved.result.feature_versions
            and saved.result.calibrated_probability is not None
        ):
            DETECTION_EVIDENCE_GAPS.inc()
        if saved.opens_case:
            self._attach_case(saved)
        return saved

    def _attach_case(self, alarm: DetectionAlarm) -> CaseRecord | None:
        case: CaseRecord | None
        stable_key = CaseKey(
            alarm.run_id,
            alarm.gtin,
            alarm.location_key,
            alarm.result.archetype_family,
        ).as_string()
        if self._lifecycle is not None:
            lifecycle_case, _created = self._lifecycle.attach_alarm(
                run_id=alarm.run_id,
                gtin=alarm.gtin,
                location_key=alarm.location_key,
                family=alarm.result.archetype_family,
                provisional=alarm.provisional,
                at=alarm.raised_at,
                alarm_id=alarm.alarm_id,
            )
            if lifecycle_case is None:
                return None
            case = lifecycle_case
        else:
            case = self._cases.get_by_key(alarm.run_id, stable_key)
            if case is None:
                candidate = CaseRecord(
                    case_id=case_id_for(stable_key),
                    run_id=alarm.run_id,
                    case_key=stable_key,
                    status="OPEN",
                    version=0,
                    primary_archetype=alarm.result.archetype_family,
                    provisional_basis=True,
                    created_at=alarm.raised_at,
                    first_seen=alarm.result.evidence_window_start,
                    last_seen=alarm.raised_at,
                )
                try:
                    case = self._cases.create(candidate)
                except CaseKeyConflict:
                    loaded = self._cases.get_by_key(alarm.run_id, stable_key)
                    if loaded is None:
                        raise
                    case = loaded
        for card in self._cases.list_evidence(case.case_id, limit=10_000):
            if card.alarm_id == alarm.alarm_id:
                return case
        version = case.evidence_version + 1
        evidence = _evidence(
            alarm=alarm,
            case=case,
            version=version,
            created_at=alarm.raised_at,
        )
        try:
            appended = self._cases.append_evidence(evidence)
        except EvidenceConflict:
            rows = self._cases.list_evidence(case.case_id, after_version=version - 1, limit=1)
            if not rows:
                raise
            appended = rows[0]
        updated = self._cases.update(
            replace(
                case,
                evidence_version=appended.version,
                last_seen=alarm.raised_at,
                plan_revision_required=(
                    case.plan_revision_required or case.last_plan_id is not None
                ),
            ),
            expected_version=case.version,
        )
        self._cases.record_shadow_action(
            ShadowAction(
                shadow_action_id=shadow_action_id_for(updated.case_id, "L2_count"),
                run_id=alarm.run_id,
                case_id=updated.case_id,
                action="L2_count",
                target_location_id=alarm.location_key,
                reason_code=alarm.reason_code,
                policy_version=alarm.result.policy_version,
                created_at=alarm.raised_at,
            )
        )
        return updated


class ArtifactRegistry:
    """Registry pointer management around the immutable alarm/artifact repository."""

    def __init__(self, repository: DetectionAlarmRepository) -> None:
        self._repository = repository

    def register(self, manifest: ArtifactManifest) -> ArtifactManifest:
        existing = self._repository.get_artifact(manifest.artifact_id)
        if existing is not None:
            # A declared content hash is the immutable identity. Metadata can differ only
            # when an older registration recorded a different provenance envelope (for
            # example the static innate manifest before the current version); the content
            # itself is identical.
            if manifest.content_hash is not None and existing.content_hash is not None:
                return existing
            if existing.canonical_dict() != manifest.canonical_dict():
                raise ValueError("artifact ID collision with different metadata")
            return existing
        return self._repository.save_artifact(manifest)

    def promote(
        self,
        *,
        family: str,
        artifact_id: str,
        version: str,
        reason_code: str = "tournament_selection",
        actor_role: str = "system",
        scope: str = "run",
        at: datetime | None = None,
        expected_previous: str | None = None,
    ) -> RegistryEntry:
        artifact = self._repository.get_artifact(artifact_id)
        if artifact is None:
            raise ValueError("cannot promote an unknown artifact")
        if artifact.family != family:
            raise ValueError("artifact family does not match the registry family")
        current = self._repository.active_artifact(family, scope)
        previous = current.artifact_id if current is not None else None
        if expected_previous is not None and previous != expected_previous:
            raise ValueError("active artifact pointer changed concurrently")
        if previous == artifact_id:
            assert current is not None
            return current
        promoted_at = at or datetime.now(tz=UTC)
        entry = self._repository.promote(
            family=family,
            scope=scope,
            artifact_id=artifact_id,
            version=version,
            reason_code=reason_code,
            actor_role=actor_role,
            at=promoted_at,
        )
        self._repository.promote_record(
            PromotionRecord(
                promotion_id=uuid5(
                    DETECTION_NAMESPACE,
                    f"promotion:{family}:{scope}:{artifact_id}:{promoted_at.isoformat()}",
                ),
                family=family,
                scope=scope,
                from_artifact_id=previous,
                to_artifact_id=artifact_id,
                reason_code=reason_code,
                actor_role=actor_role,
                promoted_at=promoted_at,
            )
        )
        return entry

    def rollback(
        self,
        *,
        family: str,
        scope: str = "run",
        at: datetime | None = None,
    ) -> RegistryEntry:
        history = list(self._repository.list_promotions(family, scope))
        if not history:
            raise ValueError("no promotion history to roll back")
        latest = history[-1]
        if latest.from_artifact_id is None:
            raise ValueError("cannot roll back the first promotion")
        previous_artifact = self._repository.get_artifact(latest.from_artifact_id)
        if previous_artifact is None:
            raise ValueError("previous artifact is missing")
        rolled_back_at = at or datetime.now(tz=UTC)
        entry = self._repository.promote(
            family=family,
            scope=scope,
            artifact_id=latest.from_artifact_id,
            version=previous_artifact.version,
            reason_code="rollback",
            actor_role="system",
            at=rolled_back_at,
        )
        self._repository.promote_record(
            PromotionRecord(
                promotion_id=uuid5(
                    DETECTION_NAMESPACE,
                    f"rollback:{family}:{scope}:{latest.from_artifact_id}:"
                    f"{rolled_back_at.isoformat()}",
                ),
                family=family,
                scope=scope,
                from_artifact_id=latest.to_artifact_id,
                to_artifact_id=latest.from_artifact_id,
                reason_code="rollback",
                actor_role="system",
                promoted_at=rolled_back_at,
            )
        )
        return entry

    def active(self, family: str, scope: str = "run") -> RegistryEntry:
        entry = self._repository.active_artifact(family, scope)
        if entry is None:
            raise ValueError(f"no active artifact for {family}/{scope}")
        if self._repository.get_artifact(entry.artifact_id) is None:
            raise ValueError("active artifact is missing; failing closed")
        return entry

    def manifest(self, artifact_id: str) -> ArtifactManifest:
        artifact = self._repository.get_artifact(artifact_id)
        if artifact is None:
            raise ValueError("artifact does not exist")
        return artifact


__all__ = [
    "ArtifactRegistry",
    "DetectionAlarmService",
    "alarm_from_result",
]

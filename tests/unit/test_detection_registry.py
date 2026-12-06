from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.application.detection import ArtifactRegistry, DetectionAlarmService, alarm_from_result
from immune.domain.cases import EvidenceReason
from immune.domain.detection import (
    ArtifactManifest,
    DetectorFamily,
    DetectorResult,
)

pytestmark = [pytest.mark.unit, pytest.mark.detection]

START = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)


def _manifest(version: str, param: str = "x") -> ArtifactManifest:
    return ArtifactManifest(
        family="baseline",
        version=version,
        scope="run",
        params={"param": param},
        preprocessing=("log1p",),
        calibration={},
        feature_schema_version="features.v2",
        training_manifest_hash="a" * 64,
        training_split="self",
        code_version="test",
        dependency_lock_hash="b" * 64,
    )


def _result(score: str = "4.000000") -> DetectorResult:
    return DetectorResult(
        family=DetectorFamily.RESIDUAL_Z,
        archetype_family="recurring_shrink",
        reason_code=EvidenceReason.RECURRING_SHRINK,
        artifact_id="c" * 64,
        gtin="01234567890123",
        location_key="BIN-A-01",
        lot_id="LOT-1",
        zone_key="ZONE-A",
        feature_window_ids=(uuid4(),),
        feature_versions=(2,),
        feature_values={"event_count": 1},
        context={},
        context_level="stage2",
        shrinkage=Decimal("0"),
        effective_sample=Decimal("1"),
        baseline_value=Decimal("0"),
        variance_floor=Decimal("0"),
        score=Decimal(score),
        threshold=Decimal("3.500000"),
        score_components={"z": Decimal(score)},
        calibrated_probability=Decimal("0.700000"),
        event_ids=(uuid4(),),
        evidence_window_start=START,
        evidence_window_end=START + timedelta(hours=1),
        state_revision=1,
        state_hash="d" * 64,
    )


def test_registry_promotes_and_rolls_back_without_mutating_artifacts() -> None:
    repository = InMemoryDetectionAlarmRepository()
    registry = ArtifactRegistry(repository)
    first = registry.register(_manifest("baseline.v1", "first"))
    second = registry.register(_manifest("baseline.v2", "second"))
    assert first.artifact_id != second.artifact_id
    entry = registry.promote(
        family="baseline",
        artifact_id=first.artifact_id,
        version="baseline.v1",
        at=START,
    )
    assert entry.artifact_id == first.artifact_id
    assert registry.active("baseline").artifact_id == first.artifact_id
    entry = registry.promote(
        family="baseline",
        artifact_id=second.artifact_id,
        version="baseline.v2",
        at=START + timedelta(minutes=1),
        expected_previous=first.artifact_id,
    )
    assert entry.artifact_id == second.artifact_id
    history = repository.list_promotions("baseline")
    assert len(history) == 2
    rolled_back = registry.rollback(family="baseline", at=START + timedelta(minutes=2))
    assert rolled_back.artifact_id == first.artifact_id
    assert repository.get_artifact(first.artifact_id).artifact_id == first.artifact_id
    assert len(repository.list_promotions("baseline")) == 3


def test_alarm_is_immutable_on_the_repository() -> None:
    repository = InMemoryDetectionAlarmRepository()
    first = alarm_from_result(run_id="run-alarm-a", result=_result(), raised_at=START)
    repository.save_alarm(first)
    changed = alarm_from_result(run_id="run-alarm-a", result=_result("5.000000"), raised_at=START)
    with pytest.raises(ValueError, match="collision"):
        repository.save_alarm(changed)


def test_alarm_and_evidence_are_complete_and_case_linked() -> None:
    alarm_repository = InMemoryDetectionAlarmRepository()
    case_repository = InMemoryCaseRepository()
    service = DetectionAlarmService(
        alarm_repository, case_repository, FixedClock(START + timedelta(hours=1))
    )
    result = _result()
    alarm = service.record(
        run_id="run-alarm-b", result=result, raised_at=result.evidence_window_end
    )
    assert alarm.result.family is DetectorFamily.RESIDUAL_Z
    cases = case_repository.list_cases("run-alarm-b")
    assert len(cases) == 1
    evidence = case_repository.list_evidence(cases[0].case_id, limit=10)
    assert len(evidence) == 1
    card = evidence[0]
    assert card.alarm_id == alarm.alarm_id
    assert card.detector_family == "residual_z"
    assert card.detector_artifact_id == "c" * 64
    assert card.calibrated_probability == Decimal("0.700000")
    assert card.feature_window_ids
    assert card.feature_versions == (2,)
    assert card.state_hash == "d" * 64
    assert "detector" in card.canonical_dict_v2()
    restored = type(card).from_canonical_dict(card.canonical_dict_v2())
    assert restored.detector_family == card.detector_family
    assert restored.calibrated_probability == card.calibrated_probability
    assert restored.feature_versions == card.feature_versions
    assert restored.alarm_id == card.alarm_id


def test_alarm_record_exposes_templated_reason_without_free_text_fields() -> None:
    alarm = alarm_from_result(run_id="run-alarm-c", result=_result(), raised_at=START)
    body = alarm.evidence_json()
    assert body["reason"]
    assert "note" not in body
    assert "operator_id" not in body
    assert "truth" not in body["result"]

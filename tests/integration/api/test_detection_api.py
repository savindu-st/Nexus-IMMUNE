from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.application.detection import ArtifactRegistry, DetectionAlarmService
from immune.domain.cases import EvidenceReason
from immune.domain.detection import ArtifactManifest, DetectorFamily, DetectorResult

pytestmark = [pytest.mark.api, pytest.mark.detection]

READ = {"X-Immune-Demo-Role": "viewer"}
RUN = "run-detection-api-a"
START = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)


def _manifest() -> ArtifactManifest:
    return ArtifactManifest(
        family="baseline",
        version="baseline.v1",
        scope="run",
        params={"contexts": ["global"]},
        preprocessing=("log1p",),
        calibration={},
        feature_schema_version="features.v2",
        training_manifest_hash="a" * 64,
        training_split="self",
        code_version="test",
        dependency_lock_hash="b" * 64,
    )


def _result(artifact_id: str) -> DetectorResult:
    return DetectorResult(
        family=DetectorFamily.RESIDUAL_Z,
        archetype_family="recurring_shrink",
        reason_code=EvidenceReason.RECURRING_SHRINK,
        artifact_id=artifact_id,
        gtin="01234567890123",
        location_key="BIN-A-01",
        lot_id="LOT-1",
        zone_key="ZONE-A",
        feature_window_ids=(uuid4(),),
        feature_versions=(2,),
        feature_values={"event_count": 1},
        context={},
        context_level="sku_location",
        shrinkage=Decimal("0.500000"),
        effective_sample=Decimal("10.000000"),
        baseline_value=Decimal("1.000000"),
        variance_floor=Decimal("0.100000"),
        score=Decimal("4.200000"),
        threshold=Decimal("3.500000"),
        score_components={"z": Decimal("4.200000")},
        calibrated_probability=Decimal("0.800000"),
        event_ids=(uuid4(),),
        evidence_window_start=START,
        evidence_window_end=START + timedelta(hours=1),
        state_revision=10,
        state_hash="d" * 64,
    )


def _client() -> tuple[TestClient, InMemoryDetectionAlarmRepository]:
    repository = InMemoryDetectionAlarmRepository()
    cases = InMemoryCaseRepository()
    manifest = repository.save_artifact(_manifest())
    ArtifactRegistry(repository).promote(
        family="baseline",
        artifact_id=manifest.artifact_id,
        version="baseline.v1",
        at=START,
    )
    service = DetectionAlarmService(repository, cases, FixedClock(START + timedelta(hours=1)))
    result = _result(manifest.artifact_id)
    service.record(
        run_id=RUN,
        result=result,
        raised_at=result.evidence_window_end,
    )
    app = create_app(
        Settings(env="test"),
        case_repository=cases,
        alarm_repository=repository,
    )
    return TestClient(app), repository


def test_alarm_and_detector_read_models_have_no_truth_fields() -> None:
    client, _repository = _client()
    with client:
        alarms = client.get(f"/v1/runs/{RUN}/alarms", headers=READ)
        assert alarms.status_code == 200
        payload = alarms.json()
        assert len(payload["items"]) == 1
        item = payload["items"][0]
        assert item["family"] == "residual_z"
        assert item["calibrated_probability"] == "0.800000"
        assert item["feature_window_ids"]
        assert item["artifact_id"]
        text = str(item).lower()
        assert "truth" not in text
        assert "injection" not in text
        detectors = client.get(f"/v1/runs/{RUN}/detectors", headers=READ)
        assert detectors.status_code == 200
        body = detectors.json()
        assert body["artifacts"]
        assert body["active"]
        assert body["artifacts"][0]["family"] == "baseline"


def test_alarm_endpoint_requires_read_role_and_filters_family() -> None:
    client, _repository = _client()
    with client:
        unauthorized = client.get(f"/v1/runs/{RUN}/alarms")
        assert unauthorized.status_code == 401
        filtered = client.get(f"/v1/runs/{RUN}/alarms?family=innate", headers=READ)
        assert filtered.status_code == 200
        assert filtered.json()["items"] == []


def test_generated_openapi_contains_detection_paths() -> None:
    client, _repository = _client()
    with client:
        spec = client.get("/openapi.json").json()
    assert "/v1/runs/{run_id}/alarms" in spec["paths"]
    assert "/v1/runs/{run_id}/detectors" in spec["paths"]

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.domain.cases import EvidenceReason
from immune.domain.detection import (
    ArtifactManifest,
    DetectorFamily,
    DetectorResult,
    FeatureVector,
    feature_schema_hash,
    templated_reason,
)

pytestmark = [pytest.mark.unit, pytest.mark.detection]

NOW = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)


def _vector(**updates: object) -> FeatureVector:
    values: dict[str, object] = {
        "feature_window_id": uuid4(),
        "run_id": "run-detection-a",
        "entity_key": "01234567890123|BIN-A-01",
        "gtin": "01234567890123",
        "location_key": "BIN-A-01",
        "zone_key": "ZONE-A",
        "lot_id": "LOT-1",
        "sku_family": "family-a",
        "abc_class": "A",
        "window_type": "hourly",
        "window_start": NOW,
        "window_end": NOW.replace(hour=10),
        "feature_version": 2,
        "state_revision": 10,
        "state_hash": "a" * 64,
        "features": {"event_count": 2, "qty_in": "4.000"},
        "canonical_key": "2026-03-01T09:00:00Z",
        "event_ids": (uuid4(),),
    }
    values.update(updates)
    return FeatureVector(**values)  # type: ignore[arg-type]


def _result(**updates: object) -> DetectorResult:
    values: dict[str, object] = {
        "family": DetectorFamily.RESIDUAL_Z,
        "archetype_family": "recurring_shrink",
        "reason_code": EvidenceReason.RECURRING_SHRINK,
        "artifact_id": "b" * 64,
        "gtin": "01234567890123",
        "location_key": "BIN-A-01",
        "lot_id": "LOT-1",
        "zone_key": "ZONE-A",
        "feature_window_ids": (uuid4(),),
        "feature_versions": (2,),
        "feature_values": {"event_count": 2},
        "context": {"source_id": "wms.receiving"},
        "context_level": "sku_location",
        "shrinkage": Decimal("0.500000"),
        "effective_sample": Decimal("10.000000"),
        "baseline_value": Decimal("1.000000"),
        "variance_floor": Decimal("0.100000"),
        "score": Decimal("4.200000"),
        "threshold": Decimal("3.500000"),
        "score_components": {"z": Decimal("4.200000")},
        "calibrated_probability": Decimal("0.800000"),
        "event_ids": (uuid4(),),
        "evidence_window_start": NOW,
        "evidence_window_end": NOW.replace(hour=10),
        "state_revision": 10,
        "state_hash": "a" * 64,
    }
    values.update(updates)
    return DetectorResult(**values)  # type: ignore[arg-type]


def test_feature_schema_hash_is_stable_and_hex() -> None:
    first = feature_schema_hash()
    assert first == feature_schema_hash()
    assert len(first) == 64
    assert set(first) <= set("0123456789abcdef")


def test_feature_vector_rejects_floats_and_truth_fields() -> None:
    with pytest.raises(ValueError, match="integer or decimal string"):
        _vector(features={"event_count": 1.5})
    with pytest.raises(ValueError, match="unknown feature"):
        _vector(features={"truth_label": 1})
    with pytest.raises(ValueError, match="feature_version"):
        _vector(feature_version=0)


def test_detector_result_validation_and_canonical_form() -> None:
    result = _result()
    body = result.canonical_dict()
    assert body["score"] == "4.200000"
    assert body["calibrated_probability"] == "0.800000"
    assert body["context"] == {"source_id": "wms.receiving"}
    assert result.result_hash() == result.result_hash()
    with pytest.raises(ValueError, match="calibrated_probability"):
        _result(calibrated_probability=Decimal("1.2"))
    with pytest.raises(ValueError, match="event_ids"):
        _result(event_ids=())
    with pytest.raises(ValueError, match="same length"):
        _result(feature_versions=(2, 3))


def test_templated_reason_is_enumerated_and_bounded() -> None:
    text = templated_reason(
        EvidenceReason.DUPLICATE_SERIAL,
        {"serial": "SER-1", "gtin": "01234567890123", "location_key": "BIN-A-01"},
    )
    assert "SER-1" in text
    unsafe = templated_reason(
        EvidenceReason.DUPLICATE_SERIAL,
        {"serial": "free text with spaces", "gtin": "01234567890123", "location_key": "BIN-A-01"},
    )
    assert "free text" not in unsafe
    assert "unknown" in unsafe


def test_artifact_hash_excludes_created_at_and_is_deterministic() -> None:
    manifest = ArtifactManifest(
        family="baseline",
        version="baseline.v1",
        scope="run",
        params={"contexts": ["global"], "features": ["event_count"]},
        preprocessing=("log1p",),
        calibration={},
        feature_schema_version="features.v2",
        training_manifest_hash="c" * 64,
        training_split="self",
        code_version="test",
        dependency_lock_hash="d" * 64,
    )
    later = ArtifactManifest(
        family=manifest.family,
        version=manifest.version,
        scope=manifest.scope,
        params=manifest.params,
        preprocessing=manifest.preprocessing,
        calibration=manifest.calibration,
        feature_schema_version=manifest.feature_schema_version,
        training_manifest_hash=manifest.training_manifest_hash,
        training_split=manifest.training_split,
        code_version=manifest.code_version,
        dependency_lock_hash=manifest.dependency_lock_hash,
        created_at=NOW,
    )
    assert manifest.artifact_id == later.artifact_id
    assert (
        manifest.artifact_id
        != ArtifactManifest(
            family="baseline",
            version="baseline.v1",
            scope="run",
            params={"different": True},
            preprocessing=("log1p",),
            calibration={},
            feature_schema_version="features.v2",
            training_manifest_hash="c" * 64,
            training_split="self",
            code_version="test",
            dependency_lock_hash="d" * 64,
        ).artifact_id
    )


def test_artifact_content_hash_override_is_stable() -> None:
    manifest = ArtifactManifest(
        family="baseline",
        version="baseline.v1",
        scope="run",
        params={"different": True},
        preprocessing=("log1p",),
        calibration={},
        feature_schema_version="features.v2",
        training_manifest_hash="c" * 64,
        training_split="self",
        code_version="test",
        dependency_lock_hash="d" * 64,
        content_hash="e" * 64,
    )
    assert manifest.artifact_id == "e" * 64
    assert "content_hash" not in manifest.canonical_dict()

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.detectors.pipeline import _rate_limit
from immune.detectors.zoo import (
    detect_isolation_forest,
    detect_lof,
    detect_mcd,
    detect_v_detector,
    fit_v_detector,
)
from immune.domain.cases import EvidenceReason
from immune.domain.detection import (
    DetectorFamily,
    DetectorResult,
    FamiliesConfig,
    FeatureVector,
)

pytestmark = [pytest.mark.unit, pytest.mark.detection]

START = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)


def _vector(index: int, *, spike: bool = False) -> FeatureVector:
    value = 100 if spike else (index % 5) + 1
    return FeatureVector(
        feature_window_id=uuid4(),
        run_id="run-zoo-a",
        entity_key=f"01234567890123|BIN-A-{index % 3:02d}",
        gtin="01234567890123",
        location_key=f"BIN-A-{index % 3:02d}",
        zone_key="ZONE-A",
        lot_id="LOT-1",
        sku_family="family-a",
        abc_class="A",
        window_type="hourly",
        window_start=START + timedelta(hours=index),
        window_end=START + timedelta(hours=index + 1),
        feature_version=2,
        state_revision=index,
        state_hash="a" * 64,
        features={
            "event_count": value,
            "qty_in": f"{value:.3f}",
            "qty_out": f"{index % 4:.3f}",
            "allocation_qty": f"{index % 3:.3f}",
            "max_gap_minutes": f"{index % 6:.3f}",
            "overdue_obligations": 0,
            "temp_breaches": 0,
            "duplicate_serial": 0,
            "putaway_from_bin": 0,
            "pick_without_allocation_qty": "0.000",
            "rolling_24h_event_count": value,
            "source_health_penalty": 0,
            "negative_available": 0,
        },
        event_ids=(uuid4(),),
    )


def _result(family: DetectorFamily, index: int, score: str = "4.000000") -> DetectorResult:
    vector = _vector(index)
    return DetectorResult(
        family=family,
        archetype_family="recurring_shrink",
        reason_code=EvidenceReason.RECURRING_SHRINK,
        artifact_id="b" * 64,
        gtin=vector.gtin,
        location_key=vector.location_key,
        lot_id=vector.lot_id,
        zone_key=vector.zone_key,
        feature_window_ids=(vector.feature_window_id,),
        feature_versions=(2,),
        feature_values={"event_count": 10},
        context={},
        context_level="stage2",
        shrinkage=Decimal("0"),
        effective_sample=Decimal("1"),
        baseline_value=Decimal("0"),
        variance_floor=Decimal("0"),
        score=Decimal(score),
        threshold=Decimal("2.000000"),
        score_components={"score": Decimal(score)},
        calibrated_probability=None,
        event_ids=(vector.event_ids[0],),
        evidence_window_start=vector.window_start,
        evidence_window_end=vector.window_end,
        state_revision=0,
        state_hash="a" * 64,
    )


def test_isolation_forest_is_seeded_and_deterministic() -> None:
    train = [_vector(index) for index in range(40)]
    test = [_vector(index, spike=index == 0) for index in range(3)]
    first = detect_isolation_forest(
        train,
        test,
        max_trees=20,
        seed=17,
        training_manifest_hash="c" * 64,
        feature_schema_hash="d" * 64,
    )
    second = detect_isolation_forest(
        train,
        test,
        max_trees=20,
        seed=17,
        training_manifest_hash="c" * 64,
        feature_schema_hash="d" * 64,
    )
    assert [row.canonical_dict() for row in first] == [row.canonical_dict() for row in second]
    assert all(row.score.is_finite() for row in first)


def test_mcd_and_lof_respect_minimum_support() -> None:
    assert (
        detect_mcd(
            [_vector(index) for index in range(5)],
            [_vector(10)],
            min_support=30,
            seed=17,
            training_manifest_hash="c" * 64,
            feature_schema_hash="d" * 64,
        )
        == ()
    )
    assert (
        detect_lof(
            [_vector(index) for index in range(5)],
            [_vector(10)],
            min_support=30,
            seed=17,
            training_manifest_hash="c" * 64,
            feature_schema_hash="d" * 64,
        )
        == ()
    )


def test_v_detector_is_deterministic_and_disabled_by_default() -> None:
    train = [_vector(index) for index in range(30)]
    first = fit_v_detector(
        train,
        repertoire_cap=10,
        dimensions=5,
        seed=17,
        training_manifest_hash="c" * 64,
        feature_schema_hash="d" * 64,
    )
    second = fit_v_detector(
        train,
        repertoire_cap=10,
        dimensions=5,
        seed=17,
        training_manifest_hash="c" * 64,
        feature_schema_hash="d" * 64,
    )
    assert first.artifact_id == second.artifact_id
    assert [
        row.canonical_dict() for row in detect_v_detector(first, [_vector(99, spike=True)])
    ] == [row.canonical_dict() for row in detect_v_detector(second, [_vector(99, spike=True)])]
    config = FamiliesConfig.from_mapping(
        {
            "version": "families.v1",
            "families": {"v_detector": {"enabled": False, "repertoire_cap": 1000}},
        }
    )
    assert config.enabled(DetectorFamily.V_DETECTOR) is False


def test_candidate_rate_limit_caps_per_zone_and_per_run() -> None:
    config = FamiliesConfig.from_mapping(
        {
            "version": "families.v1",
            "families": {},
            "candidate_rate": {
                "per_zone_per_hour": 2,
                "per_run_per_hour": 3,
                "stage2_min_score": "2.0",
            },
        }
    )
    results = [_result(DetectorFamily.RESIDUAL_Z, index) for index in range(10)]
    limited = _rate_limit(results, config)
    assert len(limited) <= 3
    assert len({row.evidence_window_end for row in limited}) >= 1

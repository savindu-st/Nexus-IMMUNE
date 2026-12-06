from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.detectors.calibration import (
    brier_score,
    calibrate_results,
    calibration_gate,
    calibration_report,
    case_probabilities,
    expected_calibration_error,
    fit_calibrators,
    fit_isotonic,
    fit_platt,
    logistic_meta_model,
)
from immune.domain.cases import EvidenceReason
from immune.domain.detection import CalibrationMethod, DetectorFamily, DetectorResult

pytestmark = [pytest.mark.unit, pytest.mark.detection]

START = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)


def _result(index: int, family: DetectorFamily, score: str) -> DetectorResult:
    return DetectorResult(
        family=family,
        archetype_family="recurring_shrink",
        reason_code=EvidenceReason.RECURRING_SHRINK,
        artifact_id="b" * 64,
        gtin="01234567890123",
        location_key=f"BIN-A-{index % 3:02d}",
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
        threshold=Decimal("2.000000"),
        score_components={"score": Decimal(score)},
        calibrated_probability=None,
        event_ids=(uuid4(),),
        evidence_window_start=START + timedelta(hours=index),
        evidence_window_end=START + timedelta(hours=index + 1),
        state_revision=index,
        state_hash="a" * 64,
    )


def test_platt_calibration_is_monotonic_and_per_family() -> None:
    scores = [-2.0, -1.0, 0.0, 1.0, 2.0, -1.5, 1.5]
    labels = [0, 0, 0, 1, 1, 0, 1]
    calibrator = fit_platt(
        family=DetectorFamily.RESIDUAL_Z,
        scores=scores,
        labels=labels,
    )
    assert calibrator.method is CalibrationMethod.PLATT
    assert calibrator.positives == 3
    assert calibrator.negatives == 4
    ordered = sorted(scores)
    probabilities = [calibrator.probability(Decimal(str(value))) for value in ordered]
    assert probabilities == sorted(probabilities)
    assert all(Decimal("0") <= value <= Decimal("1") for value in probabilities)


def test_isotonic_guard_disables_small_positive_sets() -> None:
    assert (
        fit_isotonic(
            family=DetectorFamily.RESIDUAL_Z,
            scores=[0.1, 0.9],
            labels=[0, 1],
            minimum_positives=200,
        )
        is None
    )


def test_case_probability_is_max_not_independence() -> None:
    left = replace(
        _result(0, DetectorFamily.RESIDUAL_Z, "4.0"), calibrated_probability=Decimal("0.6")
    )
    right = replace(
        _result(1, DetectorFamily.RESIDUAL_Z, "5.0"), calibrated_probability=Decimal("0.8")
    )
    other = replace(_result(2, DetectorFamily.MCD, "3.0"), calibrated_probability=Decimal("0.4"))
    values = case_probabilities((left, right, other))
    assert max(values.values()) == Decimal("0.8")
    assert all(value >= Decimal("0.4") for value in values.values())


def test_brier_and_reliability_bins_include_every_bin() -> None:
    results = [
        replace(
            _result(index, DetectorFamily.RESIDUAL_Z, str(score)),
            calibrated_probability=Decimal(str(score)),
        )
        for index, score in enumerate([0.1, 0.2, 0.8, 0.9])
    ]
    labels = {0: 0, 1: 0, 2: 1, 3: 1}
    brier = brier_score(results, labels)
    assert 0 <= brier <= 1
    ece, bins = expected_calibration_error(
        results, labels, [Decimal("0.0"), Decimal("0.5"), Decimal("1.0")]
    )
    assert 0 <= ece <= 1
    assert len(bins) == 2
    assert sum(int(row["count"]) for row in bins) == 4


def test_calibration_report_has_family_provenance_and_no_holdout_read() -> None:
    results = [
        _result(0, DetectorFamily.RESIDUAL_Z, "0.2"),
        _result(1, DetectorFamily.RESIDUAL_Z, "4.0"),
        _result(2, DetectorFamily.INNATE, "1.0"),
    ]
    labels = {0: 0, 1: 1, 2: 1}
    calibrators = fit_calibrators(results, labels)
    calibrated = calibrate_results(results, calibrators)
    report = calibration_report(
        calibrated,
        labels,
        bins=[Decimal("0.0"), Decimal("0.5"), Decimal("1.0")],
        calibrators=calibrators,
    )
    assert report["label_provenance"] == "harness_join_after_scoring"
    assert report["holdout_read"] is False
    assert report["families"]["residual_z"]["positives"] == 1
    assert report["families"]["innate"]["positives"] == 1
    assert sum(row["positives"] for row in report["families"].values()) == 2


def test_calibration_gate_never_worsens_the_uncalibrated_prior() -> None:
    results = [
        _result(0, DetectorFamily.RESIDUAL_Z, "0.2"),
        _result(1, DetectorFamily.RESIDUAL_Z, "4.0"),
        _result(2, DetectorFamily.INNATE, "1.0"),
    ]
    labels = {0: 0, 1: 1, 2: 1}
    calibrators = fit_calibrators(results, labels)
    calibrated = calibrate_results(results, calibrators)
    gate = calibration_gate(calibrated, labels)
    assert gate["passes"] is True
    assert gate["calibrated_brier"] <= gate["uncalibrated_brier"] + 1e-9


def test_logistic_meta_model_is_an_explicit_ablation() -> None:
    results = [
        _result(0, DetectorFamily.RESIDUAL_Z, "0.2"),
        _result(1, DetectorFamily.RESIDUAL_Z, "4.0"),
        _result(2, DetectorFamily.INNATE, "1.0"),
        _result(3, DetectorFamily.INNATE, "2.0"),
    ]
    labels = {0: 0, 1: 1, 2: 1, 3: 0}
    meta = logistic_meta_model(results, labels)
    assert meta["enabled"] is True
    assert meta["label_provenance"] == "harness_join_after_scoring"
    assert len(meta["coefficients"]) == 3

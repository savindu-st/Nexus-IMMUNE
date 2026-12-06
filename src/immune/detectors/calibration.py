"""Per-family calibration and reliability reporting (CAL1-CAL7).

Calibrators are fitted only in the evaluation harness after labels are joined. Detectors,
features and artifacts never see truth. Platt scaling is the default; isotonic regression is
guarded by a positive-count minimum. ``pi_case = max(pi_i)`` is the default; the logistic
meta-model is an explicit ablation and is never presented as an independence claim.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import pairwise
from typing import Any

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

from immune.domain.detection import (
    CalibrationMethod,
    DetectorFamily,
    DetectorResult,
    PlattCalibration,
)

_SCALE = Decimal("0.000001")


def fit_calibrators(
    results: Sequence[DetectorResult],
    labels: Mapping[int, int],
    *,
    min_family_positives: int = 3,
    seed: int = 17,
) -> dict[DetectorFamily, PlattCalibration]:
    by_family: dict[DetectorFamily, list[int]] = {}
    for index, result in enumerate(results):
        by_family.setdefault(result.family, []).append(index)
    calibrators: dict[DetectorFamily, PlattCalibration] = {}
    for family, indexes in by_family.items():
        scores = [float(results[index].score) for index in indexes]
        family_labels = [labels[index] for index in indexes if index in labels]
        if not family_labels:
            continue
        calibrators[family] = fit_platt(
            family=family,
            scores=scores,
            labels=family_labels,
            min_positives=min_family_positives,
            seed=seed,
        )
    return calibrators


@dataclass(frozen=True, slots=True)
class CalibrationSummary:
    family: DetectorFamily
    calibrator: PlattCalibration
    brier: float
    ece: float
    positives: int
    negatives: int
    bins: tuple[Mapping[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family.value,
            "method": self.calibrator.method.value,
            "intercept": f"{self.calibrator.intercept:.6f}",
            "slope": f"{self.calibrator.slope:.6f}",
            "positives": self.positives,
            "negatives": self.negatives,
            "brier": round(self.brier, 6),
            "ece": round(self.ece, 6),
            "bins": [dict(bin_row) for bin_row in self.bins],
        }


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exponent = math.exp(value)
    return exponent / (1.0 + exponent)


def _prior_probability(positives: int, negatives: int) -> float:
    return (positives + 0.5) / (positives + negatives + 1.0)


def _brier_from_pairs(pairs: Sequence[tuple[float, int]]) -> float:
    if not pairs:
        return 0.0
    return sum((probability - label) ** 2 for probability, label in pairs) / len(pairs)


def fit_platt(
    *,
    family: DetectorFamily,
    scores: Sequence[float],
    labels: Sequence[int],
    min_positives: int = 3,
    seed: int = 17,
) -> PlattCalibration:
    if len(scores) != len(labels):
        raise ValueError("scores and labels must have the same length")
    positives = sum(1 for label in labels if label == 1)
    negatives = sum(1 for label in labels if label == 0)
    if positives + negatives == 0:
        return PlattCalibration(
            family=family,
            intercept=Decimal("0"),
            slope=Decimal("0"),
            positives=0,
            negatives=0,
            method=CalibrationMethod.NONE,
        )
    if positives == 0 or negatives == 0 or positives < min_positives:
        prior = (positives + 0.5) / (positives + negatives + 1.0)
        intercept = math.log(prior / (1.0 - prior))
        return PlattCalibration(
            family=family,
            intercept=Decimal(str(intercept)).quantize(_SCALE),
            slope=Decimal("0.000000"),
            positives=positives,
            negatives=negatives,
            method=CalibrationMethod.PLATT,
        )
    matrix = np.asarray(scores, dtype=float).reshape(-1, 1)
    target = np.asarray(labels, dtype=int)
    model = LogisticRegression(
        C=1.0,
        solver="lbfgs",
        max_iter=2000,
        random_state=seed,
    )
    model.fit(matrix, target)
    intercept = float(model.intercept_[0])
    slope = float(model.coef_[0][0])
    calibrated_pairs = [
        (_sigmoid(intercept + slope * score), label)
        for score, label in zip(scores, labels, strict=True)
    ]
    prior = _prior_probability(positives, negatives)
    prior_pairs = [(prior, label) for label in labels]
    if _brier_from_pairs(calibrated_pairs) > _brier_from_pairs(prior_pairs):
        # Guard against overfitting a handful of positives: the constant prior is the
        # uncalibrated baseline and must not be worsened by the calibrator.
        intercept = math.log(prior / (1.0 - prior))
        slope = 0.0
    return PlattCalibration(
        family=family,
        intercept=Decimal(str(intercept)).quantize(_SCALE),
        slope=Decimal(str(slope)).quantize(_SCALE),
        positives=positives,
        negatives=negatives,
        method=CalibrationMethod.PLATT,
    )


@dataclass(frozen=True, slots=True)
class IsotonicCalibration:
    family: DetectorFamily
    x: tuple[float, ...]
    y: tuple[float, ...]
    positives: int
    negatives: int

    def probability(self, score: float) -> float:
        if not self.x:
            return 0.5
        return float(np.interp(score, self.x, self.y))


def fit_isotonic(
    *,
    family: DetectorFamily,
    scores: Sequence[float],
    labels: Sequence[int],
    minimum_positives: int = 200,
) -> IsotonicCalibration | None:
    positives = sum(1 for label in labels if label == 1)
    if positives < minimum_positives:
        return None
    model = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(scores, labels)
    return IsotonicCalibration(
        family=family,
        x=tuple(float(value) for value in model.X_thresholds_),
        y=tuple(float(value) for value in model.y_thresholds_),
        positives=positives,
        negatives=sum(1 for label in labels if label == 0),
    )


def calibrate_results(
    results: Sequence[DetectorResult],
    calibrators: Mapping[DetectorFamily, PlattCalibration],
) -> tuple[DetectorResult, ...]:
    calibrated: list[DetectorResult] = []
    for result in results:
        calibrator = calibrators.get(result.family)
        if calibrator is None:
            calibrated.append(result)
            continue
        probability = calibrator.probability(result.score)
        calibrators_used = dict(result.context)
        calibrated.append(
            replace(
                result,
                calibrated_probability=probability,
                context={**calibrators_used, "calibrator": calibrator.family.value},
            )
        )
    return tuple(calibrated)


def brier_score(results: Sequence[DetectorResult], labels: Mapping[int, int]) -> float:
    pairs = [
        (float(result.calibrated_probability or Decimal("0")), labels[index])
        for index, result in enumerate(results)
        if index in labels
    ]
    if not pairs:
        return 0.0
    return sum((probability - label) ** 2 for probability, label in pairs) / len(pairs)


def expected_calibration_error(
    results: Sequence[DetectorResult],
    labels: Mapping[int, int],
    bins: Sequence[Decimal],
) -> tuple[float, tuple[Mapping[str, Any], ...]]:
    if len(bins) < 2:
        return 0.0, ()
    boundaries = [float(value) for value in bins]
    rows: list[dict[str, Any]] = []
    total = 0
    ece = 0.0
    for low, high in pairwise(boundaries):
        members = [
            (float(result.calibrated_probability or Decimal("0")), labels[index])
            for index, result in enumerate(results)
            if index in labels
            and low
            <= float(result.calibrated_probability or Decimal("0"))
            < (high if high < 1.0 else high + 1e-9)
        ]
        count = len(members)
        positives = sum(label for _probability, label in members)
        mean_probability = (
            sum(probability for probability, _label in members) / count if count else 0.0
        )
        mean_label = positives / count if count else 0.0
        gap = abs(mean_probability - mean_label)
        if count:
            ece += (count / max(1, len(labels))) * gap
        total += count
        rows.append(
            {
                "low": round(low, 6),
                "high": round(high, 6),
                "count": count,
                "positives": positives,
                "mean_probability": round(mean_probability, 6),
                "mean_label": round(mean_label, 6),
                "gap": round(gap, 6),
            }
        )
    if total == 0:
        return 0.0, tuple(rows)
    return ece, tuple(rows)


def calibration_gate(
    results: Sequence[DetectorResult],
    labels: Mapping[int, int],
) -> dict[str, Any]:
    """C-04: calibrated Brier must not be worse than the uncalibrated family prior."""
    calibrated_pairs: list[tuple[float, int]] = []
    uncalibrated_pairs: list[tuple[float, int]] = []
    family_counts: dict[DetectorFamily, list[int]] = {}
    for index, result in enumerate(results):
        if index not in labels:
            continue
        family_counts.setdefault(result.family, []).append(labels[index])
    priors = {
        family: _prior_probability(sum(values), len(values) - sum(values))
        for family, values in family_counts.items()
    }
    for index, result in enumerate(results):
        if index not in labels:
            continue
        probability = float(result.calibrated_probability or Decimal("0"))
        calibrated_pairs.append((probability, labels[index]))
        uncalibrated_pairs.append((priors.get(result.family, 0.5), labels[index]))
    calibrated = _brier_from_pairs(calibrated_pairs)
    uncalibrated = _brier_from_pairs(uncalibrated_pairs)
    return {
        "calibrated_brier": round(calibrated, 6),
        "uncalibrated_brier": round(uncalibrated, 6),
        "passes": calibrated <= uncalibrated + 1e-9,
        "positive_count": sum(1 for value in labels.values() if value),
        "negative_count": sum(1 for value in labels.values() if not value),
        "baseline": "family_prior_max",
    }


def calibration_report(
    results: Sequence[DetectorResult],
    labels: Mapping[int, int],
    *,
    bins: Sequence[Decimal],
    min_family_positives: int = 3,
    calibrators: Mapping[DetectorFamily, PlattCalibration] | None = None,
) -> dict[str, Any]:
    by_family: dict[DetectorFamily, list[int]] = {}
    for index, result in enumerate(results):
        by_family.setdefault(result.family, []).append(index)
    supplied = dict(calibrators or {})
    summaries: dict[str, CalibrationSummary] = {}
    for family, indexes in sorted(by_family.items(), key=lambda item: item[0].value):
        scores = [float(results[index].score) for index in indexes]
        family_labels = [labels[index] for index in indexes if index in labels]
        calibrator = supplied.get(family) or fit_platt(
            family=family,
            scores=scores,
            labels=family_labels,
            min_positives=min_family_positives,
        )
        family_results = [results[index] for index in indexes]
        family_label_map = {
            position: labels[index] for position, index in enumerate(indexes) if index in labels
        }
        calibrated = calibrate_results(family_results, {family: calibrator})
        brier = brier_score(calibrated, family_label_map)
        ece, bin_rows = expected_calibration_error(calibrated, family_label_map, bins)
        summaries[family.value] = CalibrationSummary(
            family=family,
            calibrator=calibrator,
            brier=brier,
            ece=ece,
            positives=calibrator.positives,
            negatives=calibrator.negatives,
            bins=bin_rows,
        )
    return {
        "bins": [f"{value:.6f}" for value in bins],
        "families": {key: value.to_dict() for key, value in sorted(summaries.items())},
        "gate": calibration_gate(results, labels),
        "label_provenance": "harness_join_after_scoring",
        "holdout_read": False,
    }


def case_probabilities(results: Sequence[DetectorResult]) -> dict[str, Decimal]:
    """``pi_case = max(pi_i)`` across the alarms attached to one stable case key."""
    values: dict[str, Decimal] = {}
    for result in results:
        if result.calibrated_probability is None:
            continue
        key = f"{result.gtin}|{result.location_key}|{result.archetype_family}"
        current = values.get(key)
        if current is None or result.calibrated_probability > current:
            values[key] = result.calibrated_probability
    return values


def logistic_meta_model(
    results: Sequence[DetectorResult],
    labels: Mapping[int, int],
    *,
    seed: int = 17,
) -> dict[str, Any]:
    """Optional ablation. Features are family one-hot plus score; never the default."""
    usable = [index for index in range(len(results)) if index in labels]
    if len({labels[index] for index in usable}) < 2:
        return {"enabled": False, "reason": "single_class", "coefficients": {}}
    families = sorted({results[index].family.value for index in usable})
    matrix: list[list[float]] = []
    target: list[int] = []
    for index in usable:
        row = [0.0] * len(families)
        row[families.index(results[index].family.value)] = 1.0
        row.append(float(results[index].score))
        matrix.append(row)
        target.append(labels[index])
    model = LogisticRegression(C=1.0, solver="lbfgs", max_iter=2000, random_state=seed).fit(
        np.asarray(matrix), np.asarray(target)
    )
    return {
        "enabled": True,
        "families": families,
        "coefficients": [round(float(value), 6) for value in model.coef_[0]],
        "intercept": round(float(model.intercept_[0]), 6),
        "positive_count": sum(target),
        "label_provenance": "harness_join_after_scoring",
    }


__all__ = [
    "CalibrationSummary",
    "brier_score",
    "calibrate_results",
    "calibration_gate",
    "calibration_report",
    "case_probabilities",
    "expected_calibration_error",
    "fit_calibrators",
    "fit_isotonic",
    "fit_platt",
    "logistic_meta_model",
]

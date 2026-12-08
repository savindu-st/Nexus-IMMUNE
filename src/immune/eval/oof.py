"""Out-of-fold calibrator fitting across campaign seeds (TOUR1-TOUR5).

Calibration is fitted on the calibration splits only. For each fold of seeds, the
calibrators are fitted on the other folds and applied to the held-out fold; the pooled
tournament therefore never scores a cell with a calibrator that saw that cell's labels.
After arm selection, the final calibrator is fitted on all calibration seeds and frozen in
the campaign manifest. The holdout runner only accepts that frozen artifact.

This module is pure: it takes already-scored detector results and their joined labels.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from immune.application.canonical import canonical_json, sha256_hex
from immune.detectors.calibration import fit_calibrators
from immune.domain.detection import (
    CalibrationMethod,
    DetectorFamily,
    DetectorResult,
    PlattCalibration,
)

DEFAULT_FOLDS = 5


def assign_folds(seeds: Sequence[int], *, folds: int = DEFAULT_FOLDS) -> dict[int, int]:
    """Deterministically assign sorted seeds round-robin to folds.

    With the pre-registered ten seeds and five folds, every fold holds two seeds. The
    assignment depends only on the seed values and the fold count, never on run order.
    """
    if folds < 2:
        raise ValueError("at least two folds are required")
    ordered = sorted(set(int(seed) for seed in seeds))
    if len(ordered) < folds:
        raise ValueError("each fold must contain at least one seed")
    return {seed: index % folds for index, seed in enumerate(ordered)}


@dataclass(frozen=True, slots=True)
class FoldCalibration:
    fold: int
    held_out_seeds: tuple[int, ...]
    fitted_on_seeds: tuple[int, ...]
    calibrators: Mapping[DetectorFamily, PlattCalibration]
    positives: int
    negatives: int

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "fold": self.fold,
            "held_out_seeds": list(self.held_out_seeds),
            "fitted_on_seeds": list(self.fitted_on_seeds),
            "positives": self.positives,
            "negatives": self.negatives,
            "calibrators": {
                family.value: calibrator.canonical_dict()
                for family, calibrator in sorted(self.calibrators.items())
            },
        }


def _concat(
    scores_by_seed: Mapping[int, Sequence[DetectorResult]],
    labels_by_seed: Mapping[int, Mapping[int, int]],
    seeds: Sequence[int],
) -> tuple[list[DetectorResult], dict[int, int]]:
    results: list[DetectorResult] = []
    labels: dict[int, int] = {}
    for seed in seeds:
        offset = len(results)
        seed_results = list(scores_by_seed.get(seed, ()))
        seed_labels = labels_by_seed.get(seed, {})
        results.extend(seed_results)
        for index, value in seed_labels.items():
            labels[offset + int(index)] = int(value)
    return results, labels


def fit_out_of_fold(
    scores_by_seed: Mapping[int, Sequence[DetectorResult]],
    labels_by_seed: Mapping[int, Mapping[int, int]],
    *,
    folds: int = DEFAULT_FOLDS,
    min_family_positives: int = 3,
    seed: int = 17,
) -> tuple[FoldCalibration, ...]:
    """Fit one calibrator set per fold on every seed outside that fold."""
    if set(scores_by_seed) != set(labels_by_seed):
        raise ValueError("scores and labels must cover the same seeds")
    assignment = assign_folds(tuple(scores_by_seed), folds=folds)
    rows: list[FoldCalibration] = []
    for fold in range(folds):
        held_out = tuple(
            sorted(seed_value for seed_value, value in assignment.items() if value == fold)
        )
        fitted_on = tuple(
            sorted(seed_value for seed_value, value in assignment.items() if value != fold)
        )
        results, labels = _concat(scores_by_seed, labels_by_seed, fitted_on)
        calibrators = fit_calibrators(
            results,
            labels,
            min_family_positives=min_family_positives,
            seed=seed,
        )
        rows.append(
            FoldCalibration(
                fold=fold,
                held_out_seeds=held_out,
                fitted_on_seeds=fitted_on,
                calibrators=calibrators,
                positives=sum(1 for value in labels.values() if value),
                negatives=sum(1 for value in labels.values() if not value),
            )
        )
    return tuple(rows)


def fit_final(
    scores_by_seed: Mapping[int, Sequence[DetectorResult]],
    labels_by_seed: Mapping[int, Mapping[int, int]],
    *,
    min_family_positives: int = 3,
    seed: int = 17,
) -> tuple[dict[DetectorFamily, PlattCalibration], int, int]:
    """Fit the frozen final calibrator on every calibration seed after arm selection."""
    results, labels = _concat(scores_by_seed, labels_by_seed, sorted(scores_by_seed))
    calibrators = fit_calibrators(
        results,
        labels,
        min_family_positives=min_family_positives,
        seed=seed,
    )
    return (
        calibrators,
        sum(1 for value in labels.values() if value),
        sum(1 for value in labels.values() if not value),
    )


def calibrator_manifest(
    calibrators: Mapping[DetectorFamily, PlattCalibration],
    *,
    fitted_on_seeds: Sequence[int],
    positives: int,
    negatives: int,
    phase7_protocol_hash: str,
) -> dict[str, Any]:
    payload = {
        "kind": "phase7-calibrator.v1",
        "protocol_hash": phase7_protocol_hash,
        "fitted_on_seeds": list(fitted_on_seeds),
        "positives": positives,
        "negatives": negatives,
        "calibrators": {
            family.value: calibrator.canonical_dict()
            for family, calibrator in sorted(calibrators.items())
        },
    }
    payload["artifact_id"] = sha256_hex(canonical_json(payload))
    return payload


def calibrator_identity(manifest: Mapping[str, Any]) -> str:
    return str(manifest["artifact_id"])


def frozen_calibrators(manifest: Mapping[str, Any]) -> dict[DetectorFamily, PlattCalibration]:
    rows = manifest.get("calibrators", {})
    if not isinstance(rows, Mapping):
        raise ValueError("calibrator manifest is invalid")
    calibrators: dict[DetectorFamily, PlattCalibration] = {}
    for family, raw in rows.items():
        if not isinstance(raw, Mapping):
            raise ValueError("calibrator row is invalid")
        calibrators[DetectorFamily(str(family))] = PlattCalibration(
            family=DetectorFamily(str(raw["family"])),
            intercept=Decimal(str(raw["intercept"])),
            slope=Decimal(str(raw["slope"])),
            positives=int(raw["positives"]),
            negatives=int(raw["negatives"]),
            method=CalibrationMethod(str(raw["method"])),
        )
    return calibrators


def fold_manifest(rows: Sequence[FoldCalibration]) -> list[dict[str, Any]]:
    return [row.canonical_dict() for row in rows]


def fold_for_seed(assignment: Mapping[int, int], seed: int) -> int:
    try:
        return int(assignment[int(seed)])
    except KeyError as exc:
        raise ValueError(f"seed {seed} is not part of the calibration fold plan") from exc


__all__ = [
    "DEFAULT_FOLDS",
    "FoldCalibration",
    "assign_folds",
    "calibrator_identity",
    "calibrator_manifest",
    "fit_final",
    "fit_out_of_fold",
    "fold_for_seed",
    "fold_manifest",
    "frozen_calibrators",
]

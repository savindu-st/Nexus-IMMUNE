"""Case-level calibration and decision curves (A4).

Alarm-level calibration answers "is this alarm probability right?". Triage decisions are
made per case, so this module aggregates alarms with the existing ``pi_case = max(pi_i)``
contract and reports Brier, ECE, reliability bins and a probability-threshold decision
curve using the configured value and cost model. It is evaluation-only and never changes
the calibrator.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise
from typing import Any

from immune.detectors.calibration import case_probabilities

DEFAULT_THRESHOLDS: tuple[Decimal, ...] = tuple(Decimal(index) / 10 for index in range(11))


@dataclass(frozen=True, slots=True)
class CaseObservation:
    case_key: str
    family: str
    archetype_family: str
    probability: Decimal
    label: int
    value_at_risk_cents: int
    minutes: int


def _case_key(gtin: str, location_key: str, archetype_family: str) -> str:
    return f"{gtin}|{location_key}|{archetype_family}"


def case_observations(
    results: Sequence[Any],
    labels: Mapping[int, int],
    *,
    value_at_risk_cents: Callable[[str, str], int] | None = None,
    minutes: int = 5,
) -> tuple[CaseObservation, ...]:
    grouped: dict[str, list[int]] = defaultdict(list)
    case_indexes = [
        index
        for index, result in enumerate(results)
        if getattr(getattr(result, "reason_code", None), "value", None) != "data_gap"
    ]
    for index in case_indexes:
        result = results[index]
        grouped[_case_key(result.gtin, result.location_key, result.archetype_family)].append(index)
    probabilities = case_probabilities([results[index] for index in case_indexes])
    observations: list[CaseObservation] = []
    for key, indexes in sorted(grouped.items()):
        label = max(
            (labels[index] for index in indexes if index in labels),
            default=0,
        )
        first = results[indexes[0]]
        value = (
            value_at_risk_cents(first.gtin, first.archetype_family)
            if value_at_risk_cents is not None
            else 500
        )
        probability = probabilities.get(key, Decimal("0"))
        observations.append(
            CaseObservation(
                case_key=key,
                family=first.family.value,
                archetype_family=first.archetype_family,
                probability=probability,
                label=label,
                value_at_risk_cents=value,
                minutes=minutes,
            )
        )
    return tuple(observations)


def case_level_calibration(
    observations: Sequence[CaseObservation],
    *,
    bins: Sequence[Decimal] = (
        Decimal("0.0"),
        Decimal("0.1"),
        Decimal("0.2"),
        Decimal("0.3"),
        Decimal("0.4"),
        Decimal("0.5"),
        Decimal("0.6"),
        Decimal("0.7"),
        Decimal("0.8"),
        Decimal("0.9"),
        Decimal("1.0"),
    ),
) -> dict[str, Any]:
    if not observations:
        return {
            "cases": 0,
            "positives": 0,
            "negatives": 0,
            "brier": 0.0,
            "ece": 0.0,
            "bins": [],
        }
    pairs = [(float(row.probability), row.label) for row in observations]
    brier = sum((probability - label) ** 2 for probability, label in pairs) / len(pairs)
    boundaries = [float(value) for value in bins]
    rows: list[dict[str, Any]] = []
    ece = 0.0
    for low, high in pairwise(boundaries):
        members = [
            (probability, label)
            for probability, label in pairs
            if low <= probability < (high if high < 1.0 else high + 1e-9)
        ]
        count = len(members)
        if count:
            mean_probability = sum(probability for probability, _label in members) / count
            mean_label = sum(label for _probability, label in members) / count
            gap = abs(mean_probability - mean_label)
            ece += (count / len(pairs)) * gap
        else:
            mean_probability = 0.0
            mean_label = 0.0
            gap = 0.0
        rows.append(
            {
                "low": round(low, 6),
                "high": round(high, 6),
                "count": count,
                "positives": sum(label for _probability, label in members),
                "mean_probability": round(mean_probability, 6),
                "mean_label": round(mean_label, 6),
                "gap": round(gap, 6),
            }
        )
    return {
        "cases": len(observations),
        "positives": sum(row.label for row in observations),
        "negatives": sum(1 for row in observations if not row.label),
        "brier": round(brier, 6),
        "ece": round(ece, 6),
        "bins": rows,
    }


def decision_curve(
    observations: Sequence[CaseObservation],
    *,
    thresholds: Sequence[Decimal] = DEFAULT_THRESHOLDS,
    false_alarm_cents: int = 100,
    labour_cost_cents_per_minute: int = 40,
) -> dict[str, Any]:
    points: list[dict[str, Any]] = []
    for threshold in thresholds:
        selected = [row for row in observations if row.probability >= threshold]
        expected_true = sum(float(row.probability) for row in selected)
        expected_false = sum(1.0 - float(row.probability) for row in selected)
        value = sum(
            float(row.probability) * row.value_at_risk_cents
            - (1.0 - float(row.probability)) * false_alarm_cents
            - row.minutes * labour_cost_cents_per_minute
            for row in selected
        )
        points.append(
            {
                "threshold": f"{threshold:.6f}",
                "selected_cases": len(selected),
                "expected_true_positives": round(expected_true, 6),
                "expected_false_positives": round(expected_false, 6),
                "expected_net_cents": round(value, 6),
                "expected_net_cents_per_case": round(
                    value / len(observations) if observations else 0.0, 6
                ),
            }
        )
    best = max(points, key=lambda row: (row["expected_net_cents"], float(row["threshold"])))
    return {
        "thresholds": [f"{threshold:.6f}" for threshold in thresholds],
        "points": points,
        "best_threshold": best["threshold"],
        "best_expected_net_cents": best["expected_net_cents"],
        "false_alarm_cents": false_alarm_cents,
        "labour_cost_cents_per_minute": labour_cost_cents_per_minute,
    }


def case_calibration_report(
    results: Sequence[Any],
    labels: Mapping[int, int],
    *,
    bins: Sequence[Decimal],
    value_at_risk_cents: Callable[[str, str], int] | None = None,
    minutes: int = 5,
    false_alarm_cents: int = 100,
    labour_cost_cents_per_minute: int = 40,
) -> dict[str, Any]:
    observations = case_observations(
        results,
        labels,
        value_at_risk_cents=value_at_risk_cents,
        minutes=minutes,
    )
    by_family: dict[str, list[CaseObservation]] = defaultdict(list)
    by_archetype: dict[str, list[CaseObservation]] = defaultdict(list)
    for row in observations:
        by_family[row.family].append(row)
        by_archetype[row.archetype_family].append(row)
    return {
        "method": "case_max_probability",
        "overall": case_level_calibration(observations, bins=bins),
        "by_detector_family": {
            family: case_level_calibration(rows, bins=bins)
            for family, rows in sorted(by_family.items())
        },
        "by_archetype": {
            archetype: case_level_calibration(rows, bins=bins)
            for archetype, rows in sorted(by_archetype.items())
        },
        "decision_curve": decision_curve(
            observations,
            false_alarm_cents=false_alarm_cents,
            labour_cost_cents_per_minute=labour_cost_cents_per_minute,
        ),
        "holdout_read": False,
    }


__all__ = [
    "CaseObservation",
    "case_calibration_report",
    "case_level_calibration",
    "case_observations",
    "decision_curve",
]

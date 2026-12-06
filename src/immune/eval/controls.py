"""Negative controls for Phase 3 (MAT8).

Random alarms and shuffled labels must not beat the real matcher by chance. Results are
reported beside the real metrics and are exploratory, not gated.
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import replace
from datetime import timedelta
from typing import Any

from immune.domain.evaluation import (
    Episode,
    EvaluationCase,
    EvaluationScenario,
    TolerancePolicy,
)
from immune.eval.matcher import match_cases

_FAMILIES = (
    "phantom_receipt",
    "wrong_location",
    "sku_substitution",
    "negative_available",
    "duplicate_serial",
    "cold_chain",
    "expiry_drift",
    "recurring_shrink",
)


def shuffled_label_control(
    *,
    cases: tuple[EvaluationCase, ...],
    episodes: tuple[Episode, ...],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    seed: int,
) -> dict[str, Any]:
    if not cases or not episodes:
        return {
            "control": "shuffled_labels",
            "precision": 0.0,
            "recall": 0.0,
            "matched": 0,
        }
    rng = random.Random(seed)
    labels = [case.archetype_family for case in cases]
    rng.shuffle(labels)
    rows = [
        replace(case, archetype_family=label) for case, label in zip(cases, labels, strict=True)
    ]
    table = match_cases(tuple(rows), episodes, tolerances, zones)
    eligible = [
        case for case in rows if not case.superseded and case.archetype_family != "data_gap"
    ]
    precision = len(table.matches) / len(eligible) if eligible else 0.0
    recall = len(table.matched_episode_ids) / len(episodes) if episodes else 0.0
    return {
        "control": "shuffled_labels",
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "matched": len(table.matches),
    }


def random_alarm_control(
    *,
    cases: tuple[EvaluationCase, ...],
    episodes: tuple[Episode, ...],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    scenario: EvaluationScenario,
    seed: int,
) -> dict[str, Any]:
    if not cases or not episodes:
        return {"control": "random_alarms", "precision": 0.0, "recall": 0.0, "matched": 0}
    rng = random.Random(seed + 1)
    span = scenario.run_end - scenario.start
    pseudo: list[EvaluationCase] = []
    for case in cases:
        index = rng.randrange(max(1, scenario.demand.sku_count))
        location = f"A-{index % 8 + 1:02d}"
        pseudo.append(
            replace(
                case,
                gtin=f"{4_000_000_000_000 + index:013d}",
                location_key=location,
                zone_key=zones.get(location, location),
                archetype_family=_FAMILIES[rng.randrange(len(_FAMILIES))],
                detection_at=scenario.start
                + timedelta(seconds=rng.randrange(int(span.total_seconds()))),
            )
        )
    table = match_cases(tuple(pseudo), episodes, tolerances, zones)
    precision = len(table.matches) / len(pseudo) if pseudo else 0.0
    recall = len(table.matched_episode_ids) / len(episodes) if episodes else 0.0
    return {
        "control": "random_alarms",
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "matched": len(table.matches),
    }


def detector_free_control() -> dict[str, Any]:
    return {"control": "detector_free", "precision": 0.0, "recall": 0.0, "matched": 0}


def build_controls(
    *,
    cases: tuple[EvaluationCase, ...],
    episodes: tuple[Episode, ...],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    scenario: EvaluationScenario,
    seed: int,
) -> list[dict[str, Any]]:
    return [
        detector_free_control(),
        shuffled_label_control(
            cases=cases,
            episodes=episodes,
            tolerances=tolerances,
            zones=zones,
            seed=seed,
        ),
        random_alarm_control(
            cases=cases,
            episodes=episodes,
            tolerances=tolerances,
            zones=zones,
            scenario=scenario,
            seed=seed,
        ),
    ]


__all__ = [
    "build_controls",
    "detector_free_control",
    "random_alarm_control",
    "shuffled_label_control",
]

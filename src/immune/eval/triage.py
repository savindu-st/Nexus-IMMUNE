"""Phase 5 capacity-constrained triage equal-budget curve."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from random import Random
from typing import Any

from immune.domain.evaluation import BudgetPolicy, Episode, EvaluationCase, EvaluationScenario
from immune.domain.triage import (
    CostPolicy,
    TriageInput,
    ValuationPolicy,
    decide_action,
)
from immune.eval.baseline import _abc_periods, _representative_location


@dataclass(frozen=True, slots=True)
class CurveArm:
    arm: str
    selected_cases: int
    count_minutes: int
    value_found_cents: int
    episodes_found: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "arm": self.arm,
            "selected_cases": self.selected_cases,
            "count_minutes": self.count_minutes,
            "value_found_cents": self.value_found_cents,
            "episodes_found": self.episodes_found,
            "value_per_minute": round(
                self.value_found_cents / self.count_minutes if self.count_minutes else 0.0, 6
            ),
        }


@dataclass(frozen=True, slots=True)
class CurvePoint:
    budget_fraction: str
    budget_minutes: int
    arms: tuple[CurveArm, ...]
    delta_vs_abc_cents: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "budget_fraction": self.budget_fraction,
            "budget_minutes": self.budget_minutes,
            "arms": [arm.to_dict() for arm in self.arms],
            "delta_vs_abc_cents": self.delta_vs_abc_cents,
        }


@dataclass(frozen=True, slots=True)
class TriageCurve:
    run_id: str
    dataset_id: str
    valuation_hash: str
    cost_policy_hash: str
    points: tuple[CurvePoint, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "dataset_id": self.dataset_id,
            "valuation_hash": self.valuation_hash,
            "cost_policy_hash": self.cost_policy_hash,
            "points": [point.to_dict() for point in self.points],
        }


def _episodes_by_key(episodes: tuple[Episode, ...]) -> dict[tuple[str, str], list[Episode]]:
    grouped: dict[tuple[str, str], list[Episode]] = {}
    for episode in episodes:
        grouped.setdefault((episode.gtin, episode.location_key), []).append(episode)
    return grouped


def _value_found(
    cases: list[EvaluationCase],
    grouped: dict[tuple[str, str], list[Episode]],
) -> tuple[int, int]:
    value = 0
    found = 0
    seen: set[object] = set()
    for case in cases:
        for episode in grouped.get((case.gtin, case.location_key), []):
            if episode.episode_id in seen:
                continue
            seen.add(episode.episode_id)
            value += episode.value_at_risk_cents
            found += 1
    return value, found


def _triage_ranked(
    cases: tuple[EvaluationCase, ...],
    *,
    valuation: ValuationPolicy,
    costs: CostPolicy,
) -> list[tuple[EvaluationCase, int, int]]:
    ranked: list[tuple[EvaluationCase, int, int]] = []
    for case in cases:
        if case.status == "SUPERSEDED":
            continue
        value = valuation.value_at_risk_cents(
            gtin=case.gtin,
            family=case.archetype_family,
            qty=Decimal("1"),
        )
        decision = decide_action(
            TriageInput(
                probability=Decimal("0.8"),
                value_at_risk_cents=value,
                perishability=(
                    Decimal("0.9")
                    if case.archetype_family in {"cold_chain", "expiry_drift"}
                    else Decimal("0.2")
                ),
                zone_criticality=Decimal("0.5"),
                robust_score=Decimal("1.0"),
                provisional=case.provisional,
                cold_chain=case.archetype_family == "cold_chain",
                negative_available=case.archetype_family == "negative_available",
            ),
            costs,
        )
        if decision.chosen is None:
            continue
        ranked.append((case, decision.chosen.benefit_cents, decision.chosen.minutes))
    ranked.sort(
        key=lambda row: (
            -(row[1] / row[2] if row[2] else 0),
            row[0].detection_at,
            str(row[0].case_id),
        )
    )
    return ranked


def triage_curve(
    *,
    scenario: EvaluationScenario,
    episodes: tuple[Episode, ...],
    cases: tuple[EvaluationCase, ...],
    budget: BudgetPolicy,
    valuation: ValuationPolicy,
    costs: CostPolicy,
    budget_minutes: int,
    seed: int = 17,
    fractions: tuple[str, ...] = ("0.25", "0.50", "0.75", "1.00", "1.25"),
) -> TriageCurve:
    grouped = _episodes_by_key(episodes)
    ranked = _triage_ranked(cases, valuation=valuation, costs=costs)
    points: list[CurvePoint] = []
    for fraction in fractions:
        minutes = max(0, int(budget_minutes * Decimal(fraction)))
        capacity = minutes // max(1, budget.count_minutes)
        triage_cases = [row[0] for row in ranked[:capacity]]
        detection_cases = sorted(cases, key=lambda row: (row.detection_at, str(row.case_id)))[
            :capacity
        ]
        rng = Random(seed + int(Decimal(fraction) * 100))
        random_cases = [cases[rng.randrange(len(cases))] for _ in range(capacity)] if cases else []
        arms = [
            _arm("triage", triage_cases, grouped, budget),
            _arm("detection_only", detection_cases, grouped, budget),
            _arm("random", random_cases, grouped, budget),
            _abc_arm(scenario, grouped, budget, capacity),
        ]
        triage_value = arms[0].value_found_cents
        abc_value = arms[3].value_found_cents
        points.append(
            CurvePoint(
                budget_fraction=fraction,
                budget_minutes=minutes,
                arms=tuple(arms),
                delta_vs_abc_cents=triage_value - abc_value,
            )
        )
    return TriageCurve(
        run_id=scenario.run_id,
        dataset_id=scenario.name,
        valuation_hash=valuation.config_hash,
        cost_policy_hash=costs.config_hash,
        points=tuple(points),
    )


def _abc_arm(
    scenario: EvaluationScenario,
    grouped: dict[tuple[str, str], list[Episode]],
    budget: BudgetPolicy,
    capacity: int,
) -> CurveArm:
    periods = _abc_periods(scenario.days, budget)
    keys: list[tuple[str, str]] = []
    for index in range(scenario.demand.sku_count):
        gtin = f"{4_000_000_000_000 + index:013d}"
        location = _representative_location(index)
        if index % 5 == 0:
            repeats = periods["A"]
        elif index % 5 in {1, 2}:
            repeats = periods["B"]
        else:
            repeats = periods["C"]
        keys.extend([(gtin, location)] * repeats)
    if not keys:
        keys = [
            (
                f"{4_000_000_000_000 + index:013d}",
                _representative_location(index),
            )
            for index in range(min(10, scenario.demand.sku_count))
        ]
    selected = keys[:capacity]
    value, found = _value_found_keys(selected, grouped)
    return CurveArm(
        arm="abc",
        selected_cases=len(selected),
        count_minutes=len(selected) * budget.count_minutes,
        value_found_cents=value,
        episodes_found=found,
    )


def _value_found_keys(
    keys: list[tuple[str, str]],
    grouped: dict[tuple[str, str], list[Episode]],
) -> tuple[int, int]:
    value = 0
    found = 0
    seen: set[object] = set()
    for key in keys:
        for episode in grouped.get(key, []):
            if episode.episode_id in seen:
                continue
            seen.add(episode.episode_id)
            value += episode.value_at_risk_cents
            found += 1
    return value, found


def _arm(
    name: str,
    cases: list[EvaluationCase],
    grouped: dict[tuple[str, str], list[Episode]],
    budget: BudgetPolicy,
) -> CurveArm:
    value, found = _value_found(cases, grouped)
    minutes = len(cases) * budget.count_minutes
    return CurveArm(
        arm=name,
        selected_cases=len(cases),
        count_minutes=minutes,
        value_found_cents=value,
        episodes_found=found,
    )


def write_curve(curve: TriageCurve, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "curve.json"
    json_path.write_text(json.dumps(curve.to_dict(), indent=2, sort_keys=True), encoding="utf-8")
    lines = [
        "# Triage equal-budget curve",
        "",
        f"- run_id: `{curve.run_id}`",
        f"- dataset_id: `{curve.dataset_id}`",
        f"- valuation hash: `{curve.valuation_hash}`",
        f"- cost policy hash: `{curve.cost_policy_hash}`",
        "",
        "| Budget | Minutes | Triage value/min | Detection-only value/min | "
        "ABC value/min | Random value/min | Δ vs ABC (cents) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for point in curve.points:
        by_arm = {arm.arm: arm for arm in point.arms}
        per_minute = {
            name: (
                f"{arm.value_found_cents / arm.count_minutes:.2f}" if arm.count_minutes else "0.00"
            )
            for name, arm in by_arm.items()
        }
        lines.append(
            f"| {point.budget_fraction} | {point.budget_minutes} | "
            f"{per_minute['triage']} | {per_minute['detection_only']} | "
            f"{per_minute['abc']} | {per_minute['random']} | "
            f"{point.delta_vs_abc_cents} |"
        )
    markdown_path = out_dir / "curve.md"
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": json_path, "markdown": markdown_path}


__all__ = ["CurveArm", "CurvePoint", "TriageCurve", "triage_curve", "write_curve"]

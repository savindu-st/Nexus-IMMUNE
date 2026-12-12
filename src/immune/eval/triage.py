"""Capacity-constrained triage equal-budget curve (D1-D4).

The curve is an evaluation harness, not a router. It uses the case's evidence-derived
quantity and calibrated probability, the configured valuation and cost policy, and a
minute budget for every arm. Every arm reports spent and unspent minutes; an arm is never
allowed to exceed the budget. ABC remains the control and the `abc_only` arm is the explicit
D2 control. Oracle arms use truth only inside this harness; the engine never sees them.

The legacy hardcoded probability/value inputs are available only through
``legacy_inputs=True`` for a comparison report; the default path is faithful.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from random import Random
from typing import Any

from immune.domain.evaluation import (
    BudgetPolicy,
    Episode,
    EvaluationCase,
    EvaluationScenario,
    TolerancePolicy,
)
from immune.domain.triage import (
    CostPolicy,
    TriageInput,
    ValuationPolicy,
    decide_action,
)
from immune.eval.baseline import _abc_periods, _representative_location
from immune.eval.matcher import match_cases

LEGACY_PROBABILITY = Decimal("0.8")
DEFAULT_PROBABILITY = Decimal("0.5")
HIGH_CONFIDENCE = Decimal("0.8")


@dataclass(frozen=True, slots=True)
class CurveArm:
    arm: str
    selected_cases: int
    count_minutes: int
    value_found_cents: int
    episodes_found: int
    budget_minutes: int = 0
    spent_minutes: int = 0
    unspent_minutes: int = 0
    incremental_value_vs_abc_cents: int = 0
    value_from_abc_cents: int = 0
    oracle_gap_cents: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "arm": self.arm,
            "selected_cases": self.selected_cases,
            "count_minutes": self.count_minutes,
            "budget_minutes": self.budget_minutes,
            "spent_minutes": self.spent_minutes,
            "unspent_minutes": self.unspent_minutes,
            "value_found_cents": self.value_found_cents,
            "episodes_found": self.episodes_found,
            "value_per_minute": round(
                self.value_found_cents / self.spent_minutes if self.spent_minutes else 0.0,
                6,
            ),
            "incremental_value_vs_abc_cents": self.incremental_value_vs_abc_cents,
            "value_from_abc_cents": self.value_from_abc_cents,
            "oracle_gap_cents": self.oracle_gap_cents,
        }


@dataclass(frozen=True, slots=True)
class CurvePoint:
    budget_fraction: str
    budget_minutes: int
    arms: tuple[CurveArm, ...]
    delta_vs_abc_cents: int
    oracle_gap_cents: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "budget_fraction": self.budget_fraction,
            "budget_minutes": self.budget_minutes,
            "arms": [arm.to_dict() for arm in self.arms],
            "delta_vs_abc_cents": self.delta_vs_abc_cents,
            "oracle_gap_cents": self.oracle_gap_cents,
        }


@dataclass(frozen=True, slots=True)
class TriageCurve:
    run_id: str
    dataset_id: str
    valuation_hash: str
    cost_policy_hash: str
    points: tuple[CurvePoint, ...]
    seed: int = 17
    legacy_inputs: bool = False
    alert_cap: int = 50

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "dataset_id": self.dataset_id,
            "valuation_hash": self.valuation_hash,
            "cost_policy_hash": self.cost_policy_hash,
            "seed": self.seed,
            "legacy_inputs": self.legacy_inputs,
            "alert_cap": self.alert_cap,
            "points": [point.to_dict() for point in self.points],
        }


@dataclass(frozen=True, slots=True)
class _Candidate:
    case: EvaluationCase
    probability: Decimal
    value_at_risk_cents: int
    minutes: int
    benefit_cents: int
    episode_value_cents: int
    episode_ids: tuple[str, ...]
    matched: bool

    @property
    def benefit_per_minute(self) -> float:
        return self.benefit_cents / self.minutes if self.minutes else 0.0

    @property
    def value_per_minute(self) -> float:
        return self.episode_value_cents / self.minutes if self.minutes else 0.0


def _episodes_by_key(episodes: Sequence[Episode]) -> dict[tuple[str, str], list[Episode]]:
    grouped: dict[tuple[str, str], list[Episode]] = {}
    for episode in episodes:
        grouped.setdefault((episode.gtin, episode.location_key), []).append(episode)
    return grouped


def _case_truth(
    cases: Sequence[EvaluationCase],
    episodes: Sequence[Episode],
    *,
    tolerances: TolerancePolicy | None,
    zones: Mapping[str, str] | None,
) -> dict[Any, tuple[int, tuple[str, ...]]]:
    if tolerances is not None and zones is not None:
        table = match_cases(tuple(cases), tuple(episodes), tolerances, zones)
        by_id = {episode.episode_id: episode for episode in episodes}
        values: dict[Any, tuple[int, tuple[str, ...]]] = {}
        for match in table.matches:
            episode = by_id[match.episode_id]
            values[match.case_id] = (
                episode.value_at_risk_cents,
                (str(episode.episode_id),),
            )
        return values
    grouped = _episodes_by_key(episodes)
    fallback: dict[Any, tuple[int, tuple[str, ...]]] = {}
    for case in cases:
        episodes_at_key = grouped.get((case.gtin, case.location_key), [])
        if episodes_at_key:
            fallback[case.case_id] = (
                sum(episode.value_at_risk_cents for episode in episodes_at_key),
                tuple(str(episode.episode_id) for episode in episodes_at_key),
            )
    return fallback


def _candidates(
    cases: Sequence[EvaluationCase],
    *,
    valuation: ValuationPolicy,
    costs: CostPolicy,
    budget: BudgetPolicy,
    truth: Mapping[Any, tuple[int, tuple[str, ...]]],
    legacy_inputs: bool,
) -> tuple[_Candidate, ...]:
    rows: list[_Candidate] = []
    for case in cases:
        if case.status == "SUPERSEDED" or case.archetype_family == "data_gap":
            continue
        probability = (
            LEGACY_PROBABILITY
            if legacy_inputs
            else (case.calibrated_probability or DEFAULT_PROBABILITY)
        )
        qty = Decimal("1") if legacy_inputs else (case.qty or Decimal("1"))
        if qty <= 0:
            qty = Decimal("1")
        value = (
            valuation.value_at_risk_cents(gtin=case.gtin, family=case.archetype_family, qty=qty)
            if case.value_at_risk_cents is None
            else case.value_at_risk_cents
        )
        minutes = case.action_minutes or budget.count_minutes
        decision = decide_action(
            TriageInput(
                probability=probability,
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
        episode_value, episode_ids = truth.get(case.case_id, (0, ()))
        rows.append(
            _Candidate(
                case=case,
                probability=probability,
                value_at_risk_cents=value,
                minutes=(
                    decision.chosen.minutes
                    if decision.chosen is not None and not legacy_inputs
                    else minutes
                ),
                benefit_cents=decision.chosen.benefit_cents if decision.chosen else 0,
                episode_value_cents=episode_value,
                episode_ids=episode_ids,
                matched=bool(episode_ids),
            )
        )
    return tuple(rows)


def _select_cases(
    candidates: Sequence[_Candidate],
    *,
    budget_minutes: int,
    alert_cap: int,
    score: str,
    rng: Random | None = None,
    require_benefit: bool = False,
    high_confidence: bool = False,
) -> tuple[list[_Candidate], int]:
    if rng is not None:
        ordered = list(candidates)
        rng.shuffle(ordered)
    elif score == "detection":
        ordered = sorted(
            candidates,
            key=lambda row: (row.case.detection_at, str(row.case.case_id)),
        )
    elif score == "oracle_value":
        ordered = sorted(
            candidates,
            key=lambda row: (
                -row.value_per_minute,
                -row.episode_value_cents,
                row.case.detection_at,
                str(row.case.case_id),
            ),
        )
    elif score == "oracle_probability":
        ordered = sorted(
            candidates,
            key=lambda row: (
                -(1.0 if row.matched else 0.0),
                -row.episode_value_cents,
                row.case.detection_at,
                str(row.case.case_id),
            ),
        )
    elif score == "oracle_duration":
        ordered = sorted(
            candidates,
            key=lambda row: (
                row.minutes,
                -row.episode_value_cents,
                row.case.detection_at,
                str(row.case.case_id),
            ),
        )
    else:
        ordered = sorted(
            candidates,
            key=lambda row: (
                -row.benefit_per_minute,
                -row.benefit_cents,
                row.case.detection_at,
                str(row.case.case_id),
            ),
        )
    selected: list[_Candidate] = []
    spent = 0
    for row in ordered:
        if len(selected) >= alert_cap:
            break
        if require_benefit and row.benefit_cents <= 0:
            continue
        if high_confidence and row.probability < HIGH_CONFIDENCE:
            continue
        if spent + row.minutes > budget_minutes:
            continue
        selected.append(row)
        spent += row.minutes
    return selected, spent


def _value_for_candidates(
    selected: Sequence[_Candidate],
) -> tuple[int, int, set[str]]:
    seen: set[str] = set()
    value = 0
    for row in selected:
        for episode_id in row.episode_ids:
            if episode_id in seen:
                continue
            seen.add(episode_id)
            value += row.episode_value_cents // max(1, len(row.episode_ids))
    return value, len(seen), seen


def _episode_values(grouped: Mapping[tuple[str, str], list[Episode]]) -> dict[str, int]:
    return {
        str(episode.episode_id): episode.value_at_risk_cents
        for episodes in grouped.values()
        for episode in episodes
    }


def _abc_keys(scenario: EvaluationScenario, budget: BudgetPolicy) -> list[tuple[str, str]]:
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
            (f"{4_000_000_000_000 + index:013d}", _representative_location(index))
            for index in range(min(10, scenario.demand.sku_count))
        ]
    return keys


def _select_abc(
    *,
    scenario: EvaluationScenario,
    grouped: Mapping[tuple[str, str], list[Episode]],
    budget: BudgetPolicy,
    budget_minutes: int,
    alert_cap: int,
) -> tuple[list[tuple[str, str]], int, int, int, set[str]]:
    selected: list[tuple[str, str]] = []
    spent = 0
    seen: set[str] = set()
    value = 0
    for key in _abc_keys(scenario, budget):
        if len(selected) >= alert_cap:
            break
        if spent + budget.count_minutes > budget_minutes:
            break
        selected.append(key)
        spent += budget.count_minutes
        for episode in grouped.get(key, []):
            identifier = str(episode.episode_id)
            if identifier in seen:
                continue
            seen.add(identifier)
            value += episode.value_at_risk_cents
    return selected, spent, value, len(seen), seen


def _arm(
    name: str,
    *,
    selected_cases: int,
    spent: int,
    budget_minutes: int,
    value: int,
    episodes_found: int,
    abc_only_value: int = 0,
    oracle_value: int = 0,
    value_from_abc: int = 0,
) -> CurveArm:
    return CurveArm(
        arm=name,
        selected_cases=selected_cases,
        count_minutes=spent,
        value_found_cents=value,
        episodes_found=episodes_found,
        budget_minutes=budget_minutes,
        spent_minutes=spent,
        unspent_minutes=max(0, budget_minutes - spent),
        incremental_value_vs_abc_cents=value - abc_only_value,
        value_from_abc_cents=value_from_abc,
        oracle_gap_cents=max(0, oracle_value - value),
    )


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
    tolerances: TolerancePolicy | None = None,
    zones: Mapping[str, str] | None = None,
    alert_cap: int = 50,
    legacy_inputs: bool = False,
) -> TriageCurve:
    grouped = _episodes_by_key(episodes)
    truth = _case_truth(cases, episodes, tolerances=tolerances, zones=zones)
    candidates = _candidates(
        cases,
        valuation=valuation,
        costs=costs,
        budget=budget,
        truth=truth,
        legacy_inputs=legacy_inputs,
    )
    points: list[CurvePoint] = []
    for fraction in fractions:
        minutes = max(0, int(budget_minutes * Decimal(fraction)))
        abc_selected, abc_spent, abc_value, abc_found, _abc_seen = _select_abc(
            scenario=scenario,
            grouped=grouped,
            budget=budget,
            budget_minutes=minutes,
            alert_cap=alert_cap,
        )
        triage_selected, triage_spent = _select_cases(
            candidates,
            budget_minutes=minutes,
            alert_cap=alert_cap,
            score="benefit",
            require_benefit=True,
        )
        detection_selected, detection_spent = _select_cases(
            candidates,
            budget_minutes=minutes,
            alert_cap=alert_cap,
            score="detection",
        )
        rng = Random(seed + int(Decimal(fraction) * 100))
        random_selected, random_spent = _select_cases(
            candidates,
            budget_minutes=minutes,
            alert_cap=alert_cap,
            score="random",
            rng=rng,
        )
        oracle_probability_selected, oracle_probability_spent = _select_cases(
            candidates,
            budget_minutes=minutes,
            alert_cap=alert_cap,
            score="oracle_probability",
        )
        oracle_value_selected, oracle_value_spent = _select_cases(
            [row for row in candidates if row.matched],
            budget_minutes=minutes,
            alert_cap=alert_cap,
            score="oracle_value",
        )
        oracle_duration_selected, oracle_duration_spent = _select_cases(
            [row for row in candidates if row.matched],
            budget_minutes=minutes,
            alert_cap=alert_cap,
            score="oracle_duration",
        )
        triage_value, triage_found, _ = _value_for_candidates(triage_selected)
        detection_value, detection_found, _ = _value_for_candidates(detection_selected)
        random_value, random_found, _ = _value_for_candidates(random_selected)
        oracle_probability_value, oracle_probability_found, _ = _value_for_candidates(
            oracle_probability_selected
        )
        oracle_value_value, oracle_value_found, _ = _value_for_candidates(oracle_value_selected)
        oracle_duration_value, oracle_duration_found, _ = _value_for_candidates(
            oracle_duration_selected
        )
        oracle_best = max(
            oracle_probability_value,
            oracle_value_value,
            oracle_duration_value,
        )
        arms = [
            _arm(
                "triage",
                selected_cases=len(triage_selected),
                spent=triage_spent,
                budget_minutes=minutes,
                value=triage_value,
                episodes_found=triage_found,
                abc_only_value=abc_value,
                oracle_value=oracle_best,
            ),
            _arm(
                "detection_only",
                selected_cases=len(detection_selected),
                spent=detection_spent,
                budget_minutes=minutes,
                value=detection_value,
                episodes_found=detection_found,
                abc_only_value=abc_value,
                oracle_value=oracle_best,
            ),
            _arm(
                "random",
                selected_cases=len(random_selected),
                spent=random_spent,
                budget_minutes=minutes,
                value=random_value,
                episodes_found=random_found,
                abc_only_value=abc_value,
                oracle_value=oracle_best,
            ),
            _arm(
                "abc",
                selected_cases=len(abc_selected),
                spent=abc_spent,
                budget_minutes=minutes,
                value=abc_value,
                episodes_found=abc_found,
                abc_only_value=abc_value,
                oracle_value=oracle_best,
            ),
            _arm(
                "abc_only",
                selected_cases=len(abc_selected),
                spent=abc_spent,
                budget_minutes=minutes,
                value=abc_value,
                episodes_found=abc_found,
                abc_only_value=abc_value,
                oracle_value=oracle_best,
            ),
            _arm(
                "oracle_probability",
                selected_cases=len(oracle_probability_selected),
                spent=oracle_probability_spent,
                budget_minutes=minutes,
                value=oracle_probability_value,
                episodes_found=oracle_probability_found,
                abc_only_value=abc_value,
                oracle_value=oracle_best,
            ),
            _arm(
                "oracle_value",
                selected_cases=len(oracle_value_selected),
                spent=oracle_value_spent,
                budget_minutes=minutes,
                value=oracle_value_value,
                episodes_found=oracle_value_found,
                abc_only_value=abc_value,
                oracle_value=oracle_best,
            ),
            _arm(
                "oracle_duration",
                selected_cases=len(oracle_duration_selected),
                spent=oracle_duration_spent,
                budget_minutes=minutes,
                value=oracle_duration_value,
                episodes_found=oracle_duration_found,
                abc_only_value=abc_value,
                oracle_value=oracle_best,
            ),
        ]
        if fraction == "1.00":
            hybrid_selected, hybrid_spent = _select_cases(
                candidates,
                budget_minutes=minutes,
                alert_cap=alert_cap,
                score="benefit",
                require_benefit=True,
                high_confidence=True,
            )
            hybrid_value, hybrid_found, hybrid_seen = _value_for_candidates(hybrid_selected)
            remaining = minutes - hybrid_spent
            abc_fill, abc_fill_spent, _abc_fill_value, _abc_fill_found, abc_fill_seen = _select_abc(
                scenario=scenario,
                grouped=grouped,
                budget=budget,
                budget_minutes=remaining,
                alert_cap=max(0, alert_cap - len(hybrid_selected)),
            )
            episode_values = _episode_values(grouped)
            abc_fill_value = sum(
                episode_values[episode_id]
                for episode_id in abc_fill_seen
                if episode_id not in hybrid_seen
            )
            abc_fill_found = sum(1 for episode_id in abc_fill_seen if episode_id not in hybrid_seen)
            hybrid_spent += abc_fill_spent
            hybrid_value += abc_fill_value
            hybrid_found += abc_fill_found
            arms.append(
                _arm(
                    "abc_hybrid",
                    selected_cases=len(hybrid_selected) + len(abc_fill),
                    spent=hybrid_spent,
                    budget_minutes=minutes,
                    value=hybrid_value,
                    episodes_found=hybrid_found,
                    abc_only_value=abc_value,
                    oracle_value=oracle_best,
                    value_from_abc=abc_fill_value,
                )
            )
            del hybrid_seen
        by_arm = {arm.arm: arm for arm in arms}
        points.append(
            CurvePoint(
                budget_fraction=fraction,
                budget_minutes=minutes,
                arms=tuple(arms),
                delta_vs_abc_cents=(
                    by_arm["triage"].value_found_cents - by_arm["abc_only"].value_found_cents
                ),
                oracle_gap_cents=by_arm["triage"].oracle_gap_cents,
            )
        )
    return TriageCurve(
        run_id=scenario.run_id,
        dataset_id=scenario.name,
        valuation_hash=valuation.config_hash,
        cost_policy_hash=costs.config_hash,
        points=tuple(points),
        seed=seed,
        legacy_inputs=legacy_inputs,
        alert_cap=alert_cap,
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
        f"- legacy inputs: `{str(curve.legacy_inputs).lower()}`",
        "",
        "All arms share the same minute budget. Unspent minutes are reported; no arm may",
        "exceed the budget.",
        "",
        "| Budget | Arm | Selected | Spent/Unspent min | Value cents | Episodes | "
        "Δ vs ABC | Oracle gap |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for point in curve.points:
        for arm in point.arms:
            lines.append(
                f"| {point.budget_fraction} | {arm.arm} | {arm.selected_cases} "
                f"| {arm.spent_minutes}/{arm.unspent_minutes} | {arm.value_found_cents} "
                f"| {arm.episodes_found} | {arm.incremental_value_vs_abc_cents} "
                f"| {arm.oracle_gap_cents} |"
            )
    markdown_path = out_dir / "curve.md"
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": json_path, "markdown": markdown_path}


__all__ = ["CurveArm", "CurvePoint", "TriageCurve", "triage_curve", "write_curve"]

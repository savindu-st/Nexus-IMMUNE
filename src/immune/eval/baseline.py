"""ABC cycle-count baseline and equal-budget comparison (Phase 3, BASE1-BASE4).

The baseline is a cost model, not a routing simulation. It runs on the same physical world
and the same truth episodes as IMMUNE and never reads engine cases through the engine role.
All money is integer cents.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from random import Random
from typing import Any

from immune.domain.evaluation import (
    BudgetPolicy,
    Episode,
    EvaluationCase,
    EvaluationScenario,
    PhysicalBalanceRow,
)
from immune.eval.matcher import MatchTable
from immune.eval.stats import Interval, bootstrap_mean_interval

_COUNT_UNITS = {"A": 0.20, "B": 0.30, "C": 0.50}


@dataclass(frozen=True, slots=True)
class BaselineArm:
    arm: str
    counts_performed: int
    count_minutes: int
    cost_cents: int
    value_found_cents: int
    episodes_found: int
    interval: Interval

    def to_dict(self) -> dict[str, Any]:
        return {
            "arm": self.arm,
            "counts_performed": self.counts_performed,
            "count_minutes": self.count_minutes,
            "cost_cents": self.cost_cents,
            "value_found_cents": self.value_found_cents,
            "episodes_found": self.episodes_found,
            "value_found_interval": {
                "low": round(self.interval.low, 2),
                "high": round(self.interval.high, 2),
                "method": self.interval.method,
            },
        }


@dataclass(frozen=True, slots=True)
class EqualBudgetComparison:
    budget_minutes: int
    budget_cents: int
    immune: BaselineArm
    abc: BaselineArm
    random: BaselineArm
    immune_delta_cents: int
    immune_value_per_minute: float
    abc_value_per_minute: float
    random_value_per_minute: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "budget_minutes": self.budget_minutes,
            "budget_cents": self.budget_cents,
            "immune": self.immune.to_dict(),
            "abc": self.abc.to_dict(),
            "random": self.random.to_dict(),
            "immune_delta_cents": self.immune_delta_cents,
            "value_per_minute": {
                "immune": round(self.immune_value_per_minute, 6),
                "abc": round(self.abc_value_per_minute, 6),
                "random": round(self.random_value_per_minute, 6),
            },
        }


def abc_schedule(*, sku_count: int, days: int, budget: BudgetPolicy) -> dict[str, int]:
    classes = {"A": max(0, round(sku_count * _COUNT_UNITS["A"]))}
    classes["B"] = max(0, round(sku_count * _COUNT_UNITS["B"]))
    classes["C"] = max(0, sku_count - classes["A"] - classes["B"])
    periods = _abc_periods(days, budget)
    return {name: classes[name] * periods[name] for name in ("A", "B", "C")}


def _abc_periods(days: int, budget: BudgetPolicy) -> dict[str, int]:
    periods = {
        "A": days // budget.a_period_days,
        "B": days // budget.b_period_days,
        "C": days // budget.c_period_days,
    }
    if days >= budget.a_period_days and periods["A"] == 0:
        periods["A"] = 1
    if days >= budget.b_period_days and periods["B"] == 0:
        periods["B"] = 1
    return periods


def _episode_by_key(episodes: tuple[Episode, ...]) -> dict[tuple[str, str], list[Episode]]:
    grouped: dict[tuple[str, str], list[Episode]] = {}
    for episode in episodes:
        grouped.setdefault((episode.gtin, episode.location_key), []).append(episode)
    return grouped


def _value_found(
    keys: list[tuple[str, str]],
    grouped: Mapping[tuple[str, str], list[Episode]],
    *,
    rng: Random,
    detection_rate: float,
) -> tuple[int, int, list[float]]:
    value = 0
    found = 0
    per_count: list[float] = []
    seen: set[Any] = set()
    for key in keys:
        episodes = grouped.get(key, [])
        if episodes and rng.random() < detection_rate:
            for episode in episodes:
                if episode.episode_id not in seen:
                    seen.add(episode.episode_id)
                    value += episode.value_at_risk_cents
                    found += 1
        per_count.append(float(episodes[0].value_at_risk_cents) if episodes else 0.0)
    return value, found, per_count


def run_abc(
    *,
    scenario: EvaluationScenario,
    episodes: tuple[Episode, ...],
    budget: BudgetPolicy,
    seed: int,
) -> BaselineArm:
    rng = Random(seed)
    grouped = _episode_by_key(episodes)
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
    value, found, per_count = _value_found(keys, grouped, rng=rng, detection_rate=0.85)
    minutes = len(keys) * budget.count_minutes
    interval = bootstrap_mean_interval(per_count, seed=seed + 1, resamples=400)
    return BaselineArm(
        arm="abc",
        counts_performed=len(keys),
        count_minutes=minutes,
        cost_cents=minutes * budget.labour_cost_cents_per_minute,
        value_found_cents=value,
        episodes_found=found,
        interval=interval,
    )


def run_random(
    *,
    scenario: EvaluationScenario,
    episodes: tuple[Episode, ...],
    budget_minutes: int,
    budget: BudgetPolicy,
    seed: int,
) -> BaselineArm:
    rng = Random(seed)
    grouped = _episode_by_key(episodes)
    capacity = budget_minutes // budget.count_minutes
    keys: list[tuple[str, str]] = []
    for _ in range(capacity):
        index = rng.randrange(scenario.demand.sku_count)
        keys.append((f"{4_000_000_000_000 + index:013d}", _representative_location(index)))
    value, found, per_count = _value_found(keys, grouped, rng=rng, detection_rate=0.85)
    minutes = len(keys) * budget.count_minutes
    interval = bootstrap_mean_interval(per_count, seed=seed + 2, resamples=400)
    return BaselineArm(
        arm="random",
        counts_performed=len(keys),
        count_minutes=minutes,
        cost_cents=minutes * budget.labour_cost_cents_per_minute,
        value_found_cents=value,
        episodes_found=found,
        interval=interval,
    )


def run_immune(
    *,
    cases: tuple[EvaluationCase, ...],
    matches: MatchTable,
    episodes: tuple[Episode, ...],
    budget_minutes: int,
    budget: BudgetPolicy,
) -> BaselineArm:
    by_id = {episode.episode_id: episode for episode in episodes}
    ordered = sorted(
        matches.matches,
        key=lambda match: (match.detection_at, str(match.case_id)),
    )
    capacity = budget_minutes // budget.count_minutes
    selected = ordered[:capacity]
    values = [
        float(by_id[match.episode_id].value_at_risk_cents)
        for match in selected
        if match.episode_id in by_id
    ]
    value = sum(int(item) for item in values)
    minutes = len(selected) * budget.count_minutes
    interval = bootstrap_mean_interval(values, seed=11, resamples=400)
    return BaselineArm(
        arm="immune",
        counts_performed=len(selected),
        count_minutes=minutes,
        cost_cents=minutes * budget.labour_cost_cents_per_minute,
        value_found_cents=value,
        episodes_found=len(selected),
        interval=interval,
    )


def equal_budget(
    *,
    scenario: EvaluationScenario,
    episodes: tuple[Episode, ...],
    cases: tuple[EvaluationCase, ...],
    matches: MatchTable,
    budget: BudgetPolicy,
    seed: int,
    budget_minutes: int | None = None,
) -> EqualBudgetComparison:
    abc = run_abc(scenario=scenario, episodes=episodes, budget=budget, seed=seed)
    minutes = budget_minutes if budget_minutes is not None else abc.count_minutes
    immune = run_immune(
        cases=cases,
        matches=matches,
        episodes=episodes,
        budget_minutes=minutes,
        budget=budget,
    )
    random_arm = run_random(
        scenario=scenario,
        episodes=episodes,
        budget_minutes=minutes,
        budget=budget,
        seed=seed + 10,
    )
    return EqualBudgetComparison(
        budget_minutes=minutes,
        budget_cents=minutes * budget.labour_cost_cents_per_minute,
        immune=immune,
        abc=abc,
        random=random_arm,
        immune_delta_cents=immune.value_found_cents - abc.value_found_cents,
        immune_value_per_minute=(
            immune.value_found_cents / immune.count_minutes if immune.count_minutes else 0.0
        ),
        abc_value_per_minute=(
            abc.value_found_cents / abc.count_minutes if abc.count_minutes else 0.0
        ),
        random_value_per_minute=(
            random_arm.value_found_cents / random_arm.count_minutes
            if random_arm.count_minutes
            else 0.0
        ),
    )


def _representative_location(index: int) -> str:
    if index % 5 == 0:
        return f"COLD-{index % 4 + 1:02d}"
    if index % 2 == 0:
        return f"A-{index % 8 + 1:02d}"
    return f"B-{index % 8 + 1:02d}"


def baseline_inventory_value(balances: tuple[PhysicalBalanceRow, ...]) -> Decimal:
    total = Decimal("0.000")
    for row in balances:
        total += row.qty
    return total


__all__ = [
    "BaselineArm",
    "EqualBudgetComparison",
    "abc_schedule",
    "baseline_inventory_value",
    "equal_budget",
    "run_abc",
    "run_immune",
    "run_random",
]

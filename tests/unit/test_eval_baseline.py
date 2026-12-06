from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from immune.domain.evaluation import (
    BudgetPolicy,
    DemandProfile,
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    EvaluationCase,
    EvaluationScenario,
    TolerancePolicy,
)
from immune.eval.baseline import abc_schedule, equal_budget, run_abc
from immune.eval.matcher import match_cases

pytestmark = [pytest.mark.unit, pytest.mark.eval]

START = datetime(2026, 3, 1, tzinfo=UTC)
GTIN = "4000000000000"


def scenario(days: int = 120) -> EvaluationScenario:
    return EvaluationScenario(
        name="baseline",
        version=1,
        run_id="run-base",
        seed=3,
        start=START,
        days=days,
        tick_minutes=60,
        split="calibration",
        noise_profile="profile-clean.v1",
        demand=DemandProfile(sku_count=100, unit_value_cents=100),
    )


def episode() -> Episode:
    return Episode(
        episode_id=uuid4(),
        run_id="run-base",
        archetype=EpisodeArchetype.PHANTOM_RECEIPT,
        source=EpisodeSource.INJECTION,
        gtin=GTIN,
        location_key="A-01",
        started_at=START,
        ended_at=START + timedelta(hours=6),
        severity="medium",
        value_at_risk_cents=500,
        injection_id=uuid4(),
        tolerance_version="tolerances.v1",
    )


def case(detected_at: datetime) -> EvaluationCase:
    return EvaluationCase(
        case_id=uuid4(),
        run_id="run-base",
        gtin=GTIN,
        location_key="A-01",
        zone_key="ZONE-A",
        archetype_family="phantom_receipt",
        status="CLOSED_CONFIRMED",
        provisional=False,
        detection_at=detected_at,
        first_seen=detected_at,
        finalized_at=detected_at,
    )


def test_abc_schedule_periods() -> None:
    budget = BudgetPolicy(version="budget.v1")
    schedule = abc_schedule(sku_count=100, days=365, budget=budget)
    assert schedule == {"A": 240, "B": 120, "C": 50}
    short = abc_schedule(sku_count=100, days=120, budget=budget)
    assert short == {"A": 80, "B": 30, "C": 0}


def test_abc_is_deterministic() -> None:
    first = run_abc(
        scenario=scenario(30),
        episodes=(episode(),),
        budget=BudgetPolicy(version="budget.v1"),
        seed=9,
    )
    second = run_abc(
        scenario=scenario(30),
        episodes=(episode(),),
        budget=BudgetPolicy(version="budget.v1"),
        seed=9,
    )
    assert first == second
    assert first.count_minutes == first.counts_performed * 5
    assert first.cost_cents == first.count_minutes * 40


def test_equal_budget_applies_one_budget() -> None:
    target = episode()
    cases = (case(START + timedelta(minutes=5)),)
    tolerances = TolerancePolicy(version="tolerances.v1")
    zones = {"A-01": "ZONE-A"}
    matches = match_cases(cases, (target,), tolerances, zones)
    comparison = equal_budget(
        scenario=scenario(30),
        episodes=(target,),
        cases=cases,
        matches=matches,
        budget=BudgetPolicy(version="budget.v1"),
        seed=4,
    )
    assert comparison.budget_minutes == comparison.abc.count_minutes
    assert comparison.immune.count_minutes <= comparison.budget_minutes
    assert comparison.random.count_minutes <= comparison.budget_minutes
    assert comparison.budget_cents == (comparison.budget_minutes * 40)
    assert isinstance(comparison.immune_value_per_minute, float)
    assert comparison.immune.value_found_cents == 500
    assert comparison.immune_delta_cents == (
        comparison.immune.value_found_cents - comparison.abc.value_found_cents
    )

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.application.triage_config import load_cost_policy, load_valuation_policy
from immune.domain.evaluation import (
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    EvaluationCase,
    Severity,
    TolerancePolicy,
)
from immune.eval.config import DEFAULT_SCENARIO, load_budget, load_scenario
from immune.eval.triage import triage_curve

pytestmark = [pytest.mark.unit, pytest.mark.triage]

START = datetime(2026, 9, 1, 8, 0, tzinfo=UTC)
TOLERANCES = TolerancePolicy(version="tolerances.triage-portfolio")


def _episode(index: int, *, value: int) -> Episode:
    return Episode(
        episode_id=uuid4(),
        run_id="run-portfolio",
        archetype=EpisodeArchetype.COLD_CHAIN,
        source=EpisodeSource.INJECTION,
        gtin=f"012345678901{index:02d}",
        location_key=f"COLD-{index:02d}",
        started_at=START,
        ended_at=START + timedelta(hours=2),
        severity=Severity.HIGH,
        value_at_risk_cents=value,
        tolerance_version=TOLERANCES.version,
        injection_id=uuid4(),
    )


def _case(
    index: int,
    *,
    probability: str,
    value: int,
    minutes: int,
    qty: str = "2.000",
) -> EvaluationCase:
    return EvaluationCase(
        case_id=uuid4(),
        run_id="run-portfolio",
        gtin=f"012345678901{index:02d}",
        location_key=f"COLD-{index:02d}",
        zone_key="COLD",
        archetype_family="cold_chain",
        status="CLOSED_CONFIRMED",
        provisional=False,
        detection_at=START,
        first_seen=START,
        finalized_at=START,
        qty=Decimal(qty),
        calibrated_probability=Decimal(probability),
        action_minutes=minutes,
        value_at_risk_cents=value,
    )


def _curve(cases: tuple[EvaluationCase, ...], episodes: tuple[Episode, ...], minutes: int):
    return triage_curve(
        scenario=load_scenario(DEFAULT_SCENARIO),
        episodes=episodes,
        cases=cases,
        budget=load_budget(),
        valuation=load_valuation_policy(),
        costs=load_cost_policy(),
        budget_minutes=minutes,
        seed=7,
        fractions=("0.00", "0.50", "1.00"),
        tolerances=TOLERANCES,
        zones={f"COLD-{index:02d}": "COLD" for index in range(4)},
        alert_cap=10,
    )


def test_faithful_inputs_drive_triage_ranking() -> None:
    cases = (
        _case(0, probability="0.95", value=100_000, minutes=10),
        _case(1, probability="0.45", value=1_000, minutes=10),
    )
    episodes = (_episode(0, value=100_000), _episode(1, value=1_000))
    curve = _curve(cases, episodes, 15)
    point = next(row for row in curve.points if row.budget_fraction == "1.00")
    triage = next(arm for arm in point.arms if arm.arm == "triage")
    assert triage.selected_cases == 1
    assert triage.value_found_cents == 100_000


def test_equal_budget_accounting_zero_partial_full() -> None:
    cases = (_case(0, probability="0.9", value=50_000, minutes=5),)
    episodes = (_episode(0, value=50_000),)
    curve = _curve(cases, episodes, 20)
    for point in curve.points:
        assert all(arm.budget_minutes == point.budget_minutes for arm in point.arms)
        assert all(arm.spent_minutes <= point.budget_minutes for arm in point.arms)
        assert all(
            arm.spent_minutes + arm.unspent_minutes == point.budget_minutes for arm in point.arms
        )
    zero = next(point for point in curve.points if point.budget_fraction == "0.00")
    assert all(arm.spent_minutes == 0 for arm in zero.arms)
    full = next(point for point in curve.points if point.budget_fraction == "1.00")
    by_arm = {arm.arm: arm for arm in full.arms}
    assert by_arm["abc"].value_found_cents == by_arm["abc_only"].value_found_cents
    assert by_arm["abc"].spent_minutes == by_arm["abc_only"].spent_minutes


def test_oracle_arms_dominate_and_respect_the_budget() -> None:
    cases = (
        _case(0, probability="0.55", value=50_000, minutes=5),
        _case(1, probability="0.90", value=10_000, minutes=5),
    )
    episodes = (_episode(0, value=50_000), _episode(1, value=10_000))
    curve = _curve(cases, episodes, 10)
    point = next(row for row in curve.points if row.budget_fraction == "1.00")
    by_arm = {arm.arm: arm for arm in point.arms}
    assert by_arm["oracle_value"].value_found_cents >= by_arm["triage"].value_found_cents
    assert by_arm["oracle_probability"].value_found_cents >= by_arm["triage"].value_found_cents
    assert by_arm["oracle_duration"].value_found_cents >= by_arm["triage"].value_found_cents
    for name in ("oracle_probability", "oracle_value", "oracle_duration"):
        assert by_arm[name].spent_minutes <= point.budget_minutes
    assert curve.to_dict() == _curve(cases, episodes, 10).to_dict()


def test_hybrid_reports_abc_value_without_double_counting() -> None:
    cases = (_case(0, probability="0.95", value=50_000, minutes=5),)
    episodes = (_episode(0, value=50_000), _episode(1, value=10_000))
    curve = _curve(cases, episodes, 30)
    point = next(row for row in curve.points if row.budget_fraction == "1.00")
    hybrid = next(arm for arm in point.arms if arm.arm == "abc_hybrid")
    assert hybrid.spent_minutes <= point.budget_minutes
    assert 0 <= hybrid.value_from_abc_cents <= hybrid.value_found_cents
    assert hybrid.episodes_found <= len(episodes)

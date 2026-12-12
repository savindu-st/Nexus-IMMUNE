from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from immune.application.triage_config import load_cost_policy, load_valuation_policy
from immune.domain.evaluation import (
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    EvaluationCase,
    Severity,
)
from immune.eval.config import DEFAULT_SCENARIO, load_budget, load_scenario
from immune.eval.triage import triage_curve, write_curve


def _case(index: int, family: str, at: datetime) -> EvaluationCase:
    return EvaluationCase(
        case_id=uuid4(),
        run_id="run-triage-curve",
        gtin=f"{4_000_000_000_000 + index:013d}",
        location_key=f"BIN-A-{index:02d}",
        zone_key="A",
        archetype_family=family,
        status="CLOSED_CONFIRMED",
        provisional=False,
        detection_at=at,
        first_seen=at,
        finalized_at=at,
    )


def _episode(index: int, family: EpisodeArchetype, at: datetime) -> Episode:
    return Episode(
        episode_id=uuid4(),
        run_id="run-triage-curve",
        archetype=family,
        source=EpisodeSource.INJECTION,
        gtin=f"{4_000_000_000_000 + index:013d}",
        location_key=f"BIN-A-{index:02d}",
        started_at=at,
        ended_at=at + timedelta(hours=2),
        severity=Severity.HIGH,
        value_at_risk_cents=100_000 + index * 1000,
        tolerance_version="tolerances.v1",
        injection_id=uuid4(),
    )


def test_curve_has_all_arms_and_writes_reports(tmp_path: Path) -> None:
    start = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
    cases = tuple(
        _case(index, "cold_chain" if index % 2 == 0 else "phantom_receipt", start)
        for index in range(8)
    )
    episodes = tuple(_episode(index, EpisodeArchetype.COLD_CHAIN, start) for index in range(8))
    scenario = load_scenario(DEFAULT_SCENARIO)
    curve = triage_curve(
        scenario=scenario,
        episodes=episodes,
        cases=cases,
        budget=load_budget(),
        valuation=load_valuation_policy(),
        costs=load_cost_policy(),
        budget_minutes=160,
        seed=3,
        fractions=("0.50", "1.00"),
    )
    assert len(curve.points) == 2
    required = {
        "triage",
        "detection_only",
        "random",
        "abc",
        "abc_only",
        "oracle_probability",
        "oracle_value",
        "oracle_duration",
    }
    for point in curve.points:
        names = {arm.arm for arm in point.arms}
        assert required <= names
        assert all(arm.spent_minutes <= point.budget_minutes for arm in point.arms)
        assert all(arm.unspent_minutes >= 0 for arm in point.arms)
    full = next(point for point in curve.points if point.budget_fraction == "1.00")
    assert "abc_hybrid" in {arm.arm for arm in full.arms}
    by_arm = {arm.arm: arm for arm in full.arms}
    assert by_arm["oracle_value"].value_found_cents >= by_arm["triage"].value_found_cents
    assert curve.valuation_hash
    assert curve.cost_policy_hash
    paths = write_curve(curve, tmp_path)
    assert paths["json"].exists()
    assert "Triage equal-budget curve" in paths["markdown"].read_text(encoding="utf-8")

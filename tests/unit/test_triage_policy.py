from __future__ import annotations

from decimal import Decimal

from immune.application.triage_config import (
    load_control_policy,
    load_cost_policy,
    load_triage_policy,
    load_valuation_policy,
)
from immune.domain.events import ActionLevel
from immune.domain.triage import (
    TriageAction,
    TriageInput,
    TriageLevel,
    decide_action,
    severity_for,
)


def _input(**overrides: object) -> TriageInput:
    values: dict[str, object] = {
        "probability": Decimal("0.8"),
        "value_at_risk_cents": 100_000,
        "perishability": Decimal("0.2"),
        "zone_criticality": Decimal("0.5"),
        "robust_score": Decimal("1.5"),
    }
    values.update(overrides)
    return TriageInput(**values)  # type: ignore[arg-type]


def test_policy_files_load_and_hash() -> None:
    triage = load_triage_policy()
    costs = load_cost_policy()
    control = load_control_policy()
    valuation = load_valuation_policy()

    assert triage.policy_version == "policy.triage.v1"
    assert costs.policy_version == "policy.costs.v1"
    assert control.mode.value == "shadow"
    assert valuation.default_unit_cost_cents == 1000
    assert len(triage.config_hash) == 64
    assert len(costs.config_hash) == 64


def test_severity_increases_with_probability_and_value() -> None:
    costs = load_cost_policy()
    low = severity_for(_input(probability=Decimal("0.1")), costs)
    high = severity_for(_input(probability=Decimal("0.9")), costs)
    rich = severity_for(_input(value_at_risk_cents=1_000_000), costs)
    assert high > low
    assert rich > severity_for(_input(), costs)


def test_regular_decision_selects_positive_benefit() -> None:
    decision = decide_action(_input(), load_cost_policy())
    assert decision.chosen is not None
    assert decision.chosen.benefit_cents > 0
    assert decision.chosen.action is TriageAction.L3_QUARANTINE
    assert decision.reason.value in {"ranked", "guardrail"}


def test_cold_chain_guardrail_forces_l3() -> None:
    decision = decide_action(_input(cold_chain=True), load_cost_policy())
    assert decision.chosen is not None
    assert decision.chosen.action is TriageAction.L3_QUARANTINE
    assert decision.chosen.level is ActionLevel.L3
    assert decision.guardrail is True


def test_negative_available_guardrail_forces_at_least_l2() -> None:
    decision = decide_action(_input(negative_available=True), load_cost_policy())
    assert decision.chosen is not None
    assert decision.chosen.action in {TriageAction.L2_COUNT, TriageAction.L3_QUARANTINE}


def test_provisional_cases_are_capped_at_l2() -> None:
    decision = decide_action(_input(cold_chain=True, provisional=True), load_cost_policy())
    assert decision.chosen is not None
    assert decision.chosen.action in {TriageAction.L1_OBSERVE, TriageAction.L2_COUNT}


def test_no_action_when_benefit_is_non_positive() -> None:
    decision = decide_action(_input(probability=Decimal("0.0")), load_cost_policy())
    assert decision.chosen is None
    assert decision.reason.value == "no_action"


def test_shift_boundary_uses_local_timezone() -> None:
    from datetime import UTC, datetime

    policy = load_triage_policy()
    window = policy.planning_shift(datetime(2026, 1, 5, 17, 0, tzinfo=UTC))
    assert window.shift_key == "2026-01-05|evening"
    assert window.end < datetime(2026, 1, 5, 18, 0, tzinfo=UTC)


def test_triage_level_rank() -> None:
    assert TriageLevel.L1.value == "L1"
    assert TriageLevel.L4.value == "L4"

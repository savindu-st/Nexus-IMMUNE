from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from immune.eval.case_calibration import (
    case_calibration_report,
    case_level_calibration,
    case_observations,
    decision_curve,
)

pytestmark = [pytest.mark.unit, pytest.mark.detection]


def _result(
    *,
    gtin: str = "01234567890123",
    location: str = "BIN-A-01",
    family: str = "innate",
    archetype_family: str = "phantom_receipt",
    probability: str = "0.5",
):
    return SimpleNamespace(
        gtin=gtin,
        location_key=location,
        family=SimpleNamespace(value=family),
        archetype_family=archetype_family,
        calibrated_probability=Decimal(probability),
    )


def test_case_observations_use_max_probability_and_any_positive_label() -> None:
    results = (
        _result(probability="0.4"),
        _result(probability="0.8"),
        _result(gtin="01234567890199", probability="0.3"),
    )
    observations = case_observations(
        results,
        {0: 0, 1: 1, 2: 1},
        value_at_risk_cents=lambda gtin, family: 700 if gtin.endswith("23") else 300,
        minutes=5,
    )
    by_key = {row.case_key: row for row in observations}
    first = by_key["01234567890123|BIN-A-01|phantom_receipt"]
    assert first.probability == Decimal("0.8")
    assert first.label == 1
    assert first.value_at_risk_cents == 700
    assert first.minutes == 5
    assert by_key["01234567890199|BIN-A-01|phantom_receipt"].label == 1


def test_data_gap_alarms_do_not_enter_case_calibration() -> None:
    result = _result(probability="0.9")
    result.reason_code = SimpleNamespace(value="data_gap")
    assert case_observations((result,), {0: 0}) == ()


def test_perfect_and_anti_calibration_fixtures() -> None:
    perfect = case_observations(
        (_result(probability="0.0"), _result(gtin="01234567890199", probability="1.0")),
        {0: 0, 1: 1},
    )
    perfect_report = case_level_calibration(perfect)
    assert perfect_report["brier"] == 0.0
    assert perfect_report["ece"] == 0.0
    anti = case_observations(
        (_result(probability="0.9"), _result(gtin="01234567890199", probability="0.1")),
        {0: 0, 1: 1},
    )
    anti_report = case_level_calibration(anti)
    assert anti_report["brier"] == pytest.approx(0.81, abs=1e-9)
    assert anti_report["ece"] > 0.0


def test_empty_case_calibration_is_defined() -> None:
    report = case_level_calibration(())
    assert report["cases"] == 0
    assert report["brier"] == 0.0
    assert report["ece"] == 0.0
    assert report["bins"] == []


def test_decision_curve_matches_hand_calculation() -> None:
    observations = case_observations(
        (_result(probability="0.5"),),
        {0: 1},
        value_at_risk_cents=lambda gtin, family: 1000,
        minutes=5,
    )
    curve = decision_curve(
        observations,
        thresholds=(Decimal("0.0"), Decimal("0.5"), Decimal("0.6")),
        false_alarm_cents=100,
        labour_cost_cents_per_minute=40,
    )
    points = {row["threshold"]: row for row in curve["points"]}
    assert points["0.500000"]["selected_cases"] == 1
    assert points["0.500000"]["expected_net_cents"] == 250.0
    assert points["0.600000"]["selected_cases"] == 0
    assert points["0.600000"]["expected_net_cents"] == 0.0
    assert curve["best_threshold"] == "0.500000"


def test_report_has_overall_family_archetype_and_curve() -> None:
    results = (
        _result(probability="0.2"),
        _result(family="residual_z", location="BIN-A-02", probability="0.9"),
        _result(
            gtin="01234567890199",
            family="residual_z",
            archetype_family="recurring_shrink",
            probability="0.7",
        ),
    )
    report = case_calibration_report(
        results,
        {0: 0, 1: 1, 2: 1},
        bins=[Decimal("0.0"), Decimal("0.5"), Decimal("1.0")],
        value_at_risk_cents=lambda gtin, family: 500,
        false_alarm_cents=100,
    )
    assert report["method"] == "case_max_probability"
    assert report["holdout_read"] is False
    assert report["overall"]["cases"] == 3
    assert set(report["by_detector_family"]) == {"innate", "residual_z"}
    assert set(report["by_archetype"]) == {"phantom_receipt", "recurring_shrink"}
    assert report["decision_curve"]["points"]

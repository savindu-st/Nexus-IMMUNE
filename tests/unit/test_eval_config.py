from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from immune.domain.evaluation import EvaluationScenario, NoiseProfile, TolerancePolicy
from immune.eval.config import load_budget, load_noise, load_scenario, load_splits, load_tolerances

pytestmark = [pytest.mark.unit, pytest.mark.eval]


def test_scenario_rejects_unknown_fields() -> None:
    raw = {
        "name": "bad",
        "version": 1,
        "run_id": "run-bad",
        "seed": 1,
        "start": "2026-03-01T00:00:00Z",
        "days": 1,
        "tick_minutes": 60,
        "split": "calibration",
        "noise_profile": "profile-a.v1",
        "operator_id": "nope",
    }
    with pytest.raises(ValueError, match="unknown scenario fields"):
        EvaluationScenario.from_mapping(raw)


def test_configs_load_and_hash() -> None:
    scenario = load_scenario(Path("configs/scenarios/eval_demo.yaml"))
    noise = load_noise(Path("configs/noise/profile-a.v1.yaml"))
    tolerances = load_tolerances(Path("configs/eval/tolerances.v1.yaml"))
    splits = load_splits(Path("configs/eval/splits.v1.yaml"))
    budget = load_budget(Path("configs/eval/budget.v1.yaml"))
    assert scenario.split == "calibration"
    assert noise.scan_miss_rate > 0
    assert tolerances.pre_grace_hours == 2
    assert splits.get("detection_holdout").sealed
    assert budget.count_minutes == 5


def test_noise_rejects_out_of_range_rate() -> None:
    with pytest.raises(ValueError, match="scan_miss_rate"):
        NoiseProfile.from_mapping(
            {
                "version": "bad",
                "scan_miss_rate": "1.5",
                "scan_delay_minutes": 0,
                "duplicate_rate": "0",
                "sensor_latency_minutes": 0,
                "wrong_scan_rate": "0",
                "outage_rate": "0",
                "outage_duration_minutes": 0,
                "correction_rate": "0",
                "calibration_source": "synthetic",
                "calibration_version": "1",
            }
        )


def test_tolerance_quantity_bound() -> None:
    policy = TolerancePolicy(version="t")
    assert not policy.quantities_diverge(Decimal("100"), Decimal("102"))
    assert policy.quantities_diverge(Decimal("100"), Decimal("102.001"))

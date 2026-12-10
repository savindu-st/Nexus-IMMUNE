from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from immune.demo.runtime import DemoDatasetSource, scenario_catalog, seed_scenario

pytestmark = pytest.mark.demo


def _scenario(path: Path, *, noise: str = "profile-clean.v1") -> Path:
    payload = {
        "name": "demo_test_slice",
        "version": 1,
        "run_id": "demo-test-slice",
        "seed": 99,
        "start": "2026-05-04T00:00:00Z",
        "days": 1,
        "tick_minutes": 15,
        "split": "calibration",
        "noise_profile": noise,
        "demand": {
            "mode": "synthetic",
            "sku_count": 4,
            "receipts_per_day": 1,
            "orders_per_day": 1,
            "moves_per_day": 0,
            "temperature_readings_per_day": 1,
            "unit_value_cents": 500,
        },
        "archetypes": [],
        "injections_per_archetype": 0,
        "legitimate_patterns": ["quiet_night"],
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def test_seed_writes_a_manifest_and_replays_in_order(tmp_path: Path) -> None:
    manifest = seed_scenario(
        scenario_path=_scenario(tmp_path / "demo_test.yaml"),
        out_root=tmp_path / "out",
    )
    assert manifest.event_count > 0
    assert manifest.truth_hash
    index = json.loads((tmp_path / "out" / "index.json").read_text())
    assert index["demo_test"]["manifest_hash"] == manifest.manifest_hash
    source = DemoDatasetSource(tmp_path / "out")
    events = source.events("demo_test")
    assert len(events) == manifest.event_count
    offsets = [event.simulated_offset_seconds for event in events]
    assert offsets == sorted(offsets)


def test_seed_is_deterministic_for_the_same_scenario(tmp_path: Path) -> None:
    scenario = _scenario(tmp_path / "demo_test.yaml")
    first = seed_scenario(scenario_path=scenario, out_root=tmp_path / "a")
    second = seed_scenario(scenario_path=scenario, out_root=tmp_path / "b")
    assert first.manifest_hash == second.manifest_hash
    assert first.truth_hash == second.truth_hash
    assert first.event_count == second.event_count


def test_two_runs_of_the_same_seeded_slice_hash_equal(tmp_path: Path) -> None:
    from immune.eval.config import (
        load_budget,
        load_noise,
        load_scenario,
        load_splits,
        load_tolerances,
    )
    from immune.eval.dataset import generate_dataset
    from immune.eval.harness import run_in_memory

    scenario = load_scenario(_scenario(tmp_path / "deterministic.yaml"))
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(),
        tolerances=load_tolerances(),
        budget=load_budget(),
        splits=load_splits(),
        out_root=tmp_path / "datasets",
        cache=True,
    )
    first = run_in_memory(dataset, tolerances=load_tolerances(), budget=load_budget())
    second = run_in_memory(dataset, tolerances=load_tolerances(), budget=load_budget())
    assert first.summary.action_log_hash == second.summary.action_log_hash
    assert first.summary.state_hash == second.summary.state_hash


def test_committed_demo_scenarios_are_seven_day_slices() -> None:
    catalog = scenario_catalog(Path("configs/scenarios"))
    assert set(catalog) == {
        "demo_7day_a",
        "demo_7day_b",
        "demo_7day_chaos",
        "demo_legitimate",
    }
    for scenario in catalog.values():
        assert scenario["days"] == 7
        assert scenario["tick_minutes"] == 1
        assert scenario["run_id"]

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

import pytest

from immune.eval.config import (
    load_budget,
    load_noise,
    load_scenario,
    load_splits,
    load_tolerances,
)
from immune.eval.dataset import generate_dataset
from immune.eval.harness import run_in_memory

pytestmark = [pytest.mark.perf, pytest.mark.eval_perf]


def test_seven_day_evaluation_slice(tmp_path: Path) -> None:
    scenario = load_scenario(Path("configs/scenarios/eval_demo.yaml"))
    scenario = replace(
        scenario,
        run_id="perf-seven-day",
        days=7,
        demand=replace(scenario.demand, sku_count=50),
    )
    started = time.perf_counter()
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(Path("configs/noise/profile-a.v1.yaml")),
        tolerances=load_tolerances(),
        budget=load_budget(),
        splits=load_splits(),
        out_root=tmp_path,
        code_version_value="test",
        cache=False,
    )
    generated = time.perf_counter()
    result = run_in_memory(dataset, tolerances=load_tolerances(), budget=load_budget())
    finished = time.perf_counter()
    events = dataset.manifest.event_count + dataset.manifest.tick_count
    print(
        f"\n7-day slice: generation={generated - started:.2f}s "
        f"evaluation={finished - generated:.2f}s "
        f"events+ticks={events} "
        f"ms/event={((finished - generated) * 1000.0 / events):.3f}"
    )
    assert result.cases
    assert finished - generated < 90.0

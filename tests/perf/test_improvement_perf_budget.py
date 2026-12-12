from __future__ import annotations

import json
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

pytestmark = [pytest.mark.perf, pytest.mark.perf_budget]

BUDGET_FILE = Path(__file__).with_name("perf_budget.json")


def test_fourteen_day_performance_budget(tmp_path: Path) -> None:
    budget = json.loads(BUDGET_FILE.read_text(encoding="utf-8"))
    workload = budget["workload"]
    scenario = load_scenario(Path(str(workload["scenario"])))
    scenario = replace(
        scenario,
        run_id="perf-budget-14d",
        days=int(workload["days"]),
        demand=replace(scenario.demand, sku_count=int(workload["sku_count"])),
    )
    tolerances = load_tolerances()
    evaluation_budget = load_budget()
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(),
        tolerances=tolerances,
        budget=evaluation_budget,
        splits=load_splits(),
        out_root=tmp_path / "datasets",
        code_version_value="perf-budget",
        cache=False,
    )
    assert dataset.manifest.event_count == workload["events"]
    assert dataset.manifest.tick_count == workload["ticks"]
    runs: list[float] = []
    result = None
    for _ in range(3):
        started = time.perf_counter()
        result = run_in_memory(dataset, tolerances=tolerances, budget=evaluation_budget)
        runs.append(time.perf_counter() - started)
    median = sorted(runs)[1]
    print(
        f"\n14-day/100-SKU budget: runs={[round(value, 3) for value in runs]} "
        f"median={median:.3f}s budget={budget['budget_seconds']}s"
    )
    assert result is not None
    assert result.cases
    assert median <= float(budget["budget_seconds"]), (
        f"median {median:.3f}s exceeds {budget['budget_seconds']}s; "
        f"baseline median was {budget['measured']['median_seconds']}s"
    )

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

import pytest

from immune.application.detection_config import load_baseline_config, load_families_config
from immune.detectors.baseline import fit_baseline
from immune.detectors.pipeline import DetectionConfig, run_detection
from immune.domain.detection import feature_schema_hash
from immune.eval.config import load_budget, load_noise, load_scenario, load_splits, load_tolerances
from immune.eval.dataset import generate_dataset
from immune.eval.detection import build_vectors
from immune.eval.harness import run_in_memory

pytestmark = [pytest.mark.detection_perf]


def test_detection_slice_records_candidate_budget(tmp_path: Path) -> None:
    scenario = load_scenario(Path("configs/scenarios/eval_legitimate.yaml"))
    scenario = replace(
        scenario,
        days=4,
        demand=replace(scenario.demand, sku_count=40),
        run_id="detection-perf-a",
    )
    tolerances = load_tolerances()
    budget = load_budget()
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
        tolerances=tolerances,
        budget=budget,
        splits=load_splits(),
        out_root=tmp_path / "datasets",
        code_version_value="perf",
        cache=False,
    )
    result = run_in_memory(dataset, tolerances=tolerances, budget=budget)
    started = time.perf_counter()
    vectors = build_vectors(result)
    hourly = tuple(row for row in vectors if row.window_type == "hourly")
    baseline_config = load_baseline_config()
    families = load_families_config()
    baseline = fit_baseline(
        hourly,
        config=baseline_config,
        training_manifest_hash=dataset.manifest.manifest_hash(),
        training_split="self",
        code_version=dataset.manifest.code_version,
        dependency_lock_hash=dataset.manifest.dependency_lock_hash or "0" * 64,
        feature_schema_hash=feature_schema_hash(),
    )
    detection = run_detection(
        state=result.state,
        events=result.events,
        vectors=hourly,
        baseline=baseline,
        training_vectors=hourly,
        config=DetectionConfig(
            baseline=baseline_config,
            families=families,
            seed=17,
        ),
        state_hash=result.summary.state_hash,
    )
    elapsed = time.perf_counter() - started
    print(
        f"detection slice: windows={len(hourly)} candidates={detection.candidate_windows} "
        f"results={len(detection.results)} seconds={elapsed:.3f}"
    )
    assert detection.scored_windows == len(hourly)
    assert detection.candidate_windows <= families.candidate_rate.per_run_per_hour
    assert elapsed < 60
    assert baseline.artifact_id
    assert all(row.feature_schema_version == "features.v2" for row in detection.results)

from __future__ import annotations

from pathlib import Path

import pytest

from immune.domain.evaluation import EpisodeArchetype, FailureArchetype
from immune.eval.config import load_budget, load_noise, load_scenario, load_splits, load_tolerances
from immune.eval.dataset import generate_dataset
from immune.eval.harness import run_in_memory

pytestmark = [pytest.mark.unit, pytest.mark.eval]


def test_phase3_demo_is_deterministic(tmp_path: Path) -> None:
    scenario = load_scenario(Path("configs/scenarios/eval_demo.yaml"))
    noise = load_noise(Path("configs/noise/profile-a.v1.yaml"))
    tolerances = load_tolerances()
    budget = load_budget()
    splits = load_splits()
    first = generate_dataset(
        scenario=scenario,
        noise=noise,
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=tmp_path / "a",
        code_version_value="test",
        cache=False,
    )
    second = generate_dataset(
        scenario=scenario,
        noise=noise,
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=tmp_path / "b",
        code_version_value="test",
        cache=False,
    )
    assert first.dataset_id == second.dataset_id
    assert first.manifest.truth_hash == second.manifest.truth_hash
    assert {episode.archetype for episode in first.episodes if episode.injection_id} == {
        EpisodeArchetype(archetype.value) for archetype in FailureArchetype
    }
    left = run_in_memory(first, tolerances=tolerances, budget=budget)
    right = run_in_memory(second, tolerances=tolerances, budget=budget)
    assert left.summary.action_log_hash == right.summary.action_log_hash
    assert left.summary.state_hash == right.summary.state_hash
    assert left.metrics.to_dict() == right.metrics.to_dict()
    assert left.metrics.injection_only.metrics.total_episodes == 8
    assert left.metrics.all_truth.metrics.total_episodes >= 8
    assert left.cases

from __future__ import annotations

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

pytestmark = [pytest.mark.phase7, pytest.mark.phase7_chaos]


def test_chaos_profile_runs_without_crash_and_is_deterministic(tmp_path: Path) -> None:
    """40% missing scans, duplicates, disorder, outages and corrections must not crash.

    The chaos profile is intentionally harsher than profile B. This is an in-process
    deterministic drill; Docker database-restart and notification-loss drills are separate
    and are recorded `not_run` when the daemon is absent.
    """
    scenario = load_scenario(Path("configs/scenarios/eval_demo.yaml"))
    tolerances = load_tolerances()
    budget = load_budget()
    splits = load_splits()
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(Path("configs/noise/profile-chaos.v1.yaml")),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=tmp_path / "datasets",
        code_version_value="chaos-test",
        cache=False,
    )
    first = run_in_memory(dataset, tolerances=tolerances, budget=budget)
    second = run_in_memory(dataset, tolerances=tolerances, budget=budget)
    assert dataset.manifest.event_count > 0
    assert first.summary.action_log_hash == second.summary.action_log_hash
    assert first.summary.state_hash == second.summary.state_hash
    assert first.summary.events_ingested > 0
    assert first.summary.state_hash_version


def test_lost_notification_is_caught_by_the_safety_poll() -> None:
    from immune.adapters.db.notifications import PostgresPhase2Listener

    assert PostgresPhase2Listener.safety_poll(source_head=101, committed_cursor=100) == (
        True,
        True,
    )
    assert PostgresPhase2Listener.safety_poll(source_head=100, committed_cursor=100) == (
        False,
        True,
    )

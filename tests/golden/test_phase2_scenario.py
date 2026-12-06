from __future__ import annotations

import json
from pathlib import Path

import pytest

from immune.adapters.demo_phase2 import run_in_memory
from immune.adapters.simulator.phase2 import Phase2ScenarioSpec

pytestmark = pytest.mark.golden

EXPECTED = Path(__file__).parent / "fixtures" / "phase2_expected.json"


def test_phase2_reference_scenario_matches_the_golden_hashes() -> None:
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    spec = Phase2ScenarioSpec.from_path()
    first = run_in_memory(spec)
    second = run_in_memory(spec)

    assert first.summary.action_log_hash == second.summary.action_log_hash
    assert first.summary.state_hash == second.summary.state_hash
    assert first.summary.action_log_hash == expected["action_log_hash"]
    assert first.summary.state_hash == expected["state_hash"]
    assert first.summary.state_hash_version == expected["state_hash_version"]
    for field in (
        "state_revision",
        "live_revision",
        "tick_index",
        "events_processed",
        "events_live_updated",
        "corrections",
        "open_gaps",
        "promoted_cases",
    ):
        assert getattr(first.summary, field) == expected[field]

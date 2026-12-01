from __future__ import annotations

import json
from pathlib import Path

import pytest

from immune.adapters.demo import run_in_memory
from immune.adapters.simulator.scenario import ScenarioSpec

pytestmark = pytest.mark.golden

EXPECTED = Path(__file__).parent / "fixtures" / "phase1_expected.json"


def test_phase1_replay_hash_matches_the_golden_fixture() -> None:
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    spec = ScenarioSpec.from_path()
    first = run_in_memory(spec)
    second = run_in_memory(spec)

    assert first.summary.action_log_hash == second.summary.action_log_hash
    assert first.summary.state_hash == second.summary.state_hash
    assert first.summary.action_log_hash == expected["action_log_hash"]
    assert first.summary.state_hash == expected["state_hash"]
    assert first.summary.events_ingested == expected["events_ingested"]
    assert first.summary.cases_opened == expected["cases_opened"]
    assert first.summary.evidence_cards == expected["evidence_cards"]
    assert first.summary.shadow_actions == expected["shadow_actions"]

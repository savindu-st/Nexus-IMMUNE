from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from immune.eval.config import load_scenario
from immune.eval.splits import HoldoutSealedError, assert_evaluable

pytestmark = [pytest.mark.unit, pytest.mark.phase7]

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/eval/improvement_holdout.v1.yaml"
SCENARIO = ROOT / "configs/scenarios/improvement_holdout_candidate.yaml"


def test_holdout_readiness_config_is_not_generation_ready() -> None:
    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert raw["status"] == "authorized-pending-stage-a-and-signatures"
    assert raw["protocol_hash"] == "pending-owner-signature"
    assert raw["power"]["target_eligible_episodes"] == 320
    assert raw["power"]["min_injection_episodes_per_archetype"] == 40
    assert raw["access"]["required_roles"] == ["evaluation_owner", "project_owner"]
    assert raw["access"]["allowed_evaluations"] == 1
    assert raw["access"]["post_unseal_tuning"] == 0
    assert raw["analysis"]["unresolved_in_denominator"] is True
    assert list((ROOT / "artifacts/reports/improvements/A6").glob("*/DETECTION_UNSEAL.json")) == []


def test_candidate_scenario_is_a_new_sealed_split_not_the_opened_holdout() -> None:
    scenario = load_scenario(SCENARIO)
    assert scenario.split == "detection_holdout"
    assert scenario.run_id == "improvement-holdout-candidate"
    assert scenario.seed == 2029
    assert scenario.injections_per_archetype == 40
    assert len(scenario.archetypes) == 8
    with pytest.raises(HoldoutSealedError):
        assert_evaluable(scenario.split)


def test_holdout_access_template_requires_both_roles() -> None:
    template = (ROOT / "docs/improvement-holdout-access-template.md").read_text(encoding="utf-8")
    assert "Evaluation owner" in template
    assert "Project owner" in template
    assert "HOLDOUT_ACCESS.log" in template
    assert "No post-unseal tuning" in template

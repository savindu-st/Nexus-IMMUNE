from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from immune.eval.campaign import (
    CampaignSpec,
    ScoringTask,
    load_scores,
    run_scoring_task,
)
from immune.eval.protocol import CampaignMatrix, Phase7Protocol, load_protocol

pytestmark = [pytest.mark.unit, pytest.mark.phase7]


def _scenario(path: Path, *, name: str, run_id: str, split: str = "calibration") -> Path:
    payload = {
        "name": name,
        "version": 1,
        "run_id": run_id,
        "seed": 42,
        "start": "2026-03-01T00:00:00Z",
        "days": 2,
        "tick_minutes": 15,
        "split": split,
        "noise_profile": "profile-a.v1",
        "demand": {
            "mode": "synthetic",
            "sku_count": 4,
            "receipts_per_day": 2,
            "orders_per_day": 2,
            "moves_per_day": 1,
            "temperature_readings_per_day": 1,
            "unit_value_cents": 500,
        },
        "archetypes": [
            "phantom_receipt",
            "wrong_location_putaway",
            "sku_substitution",
            "negative_available",
            "duplicate_serial",
            "cold_chain",
            "expiry_drift",
            "recurring_shrink",
        ],
        "injections_per_archetype": 1,
        "legitimate_patterns": ["slow_putaway", "quiet_night"],
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _training(path: Path) -> Path:
    payload = {
        "name": "tiny-training",
        "version": 1,
        "run_id": "tiny-training",
        "seed": 42,
        "start": "2026-03-01T00:00:00Z",
        "days": 1,
        "tick_minutes": 60,
        "split": "calibration",
        "noise_profile": "profile-clean.v1",
        "demand": {
            "mode": "synthetic",
            "sku_count": 2,
            "receipts_per_day": 1,
            "orders_per_day": 1,
            "moves_per_day": 1,
            "temperature_readings_per_day": 1,
            "unit_value_cents": 500,
        },
        "archetypes": [],
        "injections_per_archetype": 0,
        "legitimate_patterns": ["slow_putaway"],
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _task(tmp_path: Path, scenario: Path, training: Path, *, seed: int = 42) -> ScoringTask:
    return ScoringTask(
        campaign_id="campaign-test",
        section="calibration",
        scenario_path=str(scenario),
        noise_profile="profile-a.v1",
        seed=seed,
        run_id=f"tiny-calibration-s{seed}",
        arm="scoring",
        mode="score",
        dataset_root=str(tmp_path / "datasets"),
        cell_root=str(tmp_path / "cells"),
        baseline_path=None,
        training_scenario_path=str(training),
        code_version_value="test",
        protocol_hash="a" * 64,
    )


def test_cell_identity_is_deterministic(tmp_path: Path) -> None:
    scenario = _scenario(tmp_path / "scenario.yaml", name="tiny", run_id="tiny")
    training = _training(tmp_path / "training.yaml")
    first = _task(tmp_path, scenario, training, seed=42)
    second = _task(tmp_path, scenario, training, seed=42)
    other = _task(tmp_path, scenario, training, seed=43)
    assert first.task_id == second.task_id
    assert first.task_id != other.task_id


def test_scoring_round_trip_is_deterministic(tmp_path: Path) -> None:
    scenario = _scenario(tmp_path / "scenario.yaml", name="tiny", run_id="tiny")
    training = _training(tmp_path / "training.yaml")
    task = _task(tmp_path, scenario, training)
    first = run_scoring_task(task)
    second = run_scoring_task(task)
    assert first.status == second.status == "completed"
    assert first.scores_hash == second.scores_hash
    assert first.result_count == second.result_count
    assert first.positive_labels + first.negative_labels == first.result_count
    results, labels = load_scores(Path(first.scores_path))
    assert len(results) == first.result_count
    assert set(labels) == {index for index in range(len(results)) if index in labels}
    assert Path(first.scores_path).exists()
    assert Path(task.cell_manifest_path).exists()


def test_holdout_prepare_refuses_a_short_power_check(tmp_path: Path) -> None:
    from immune.eval.campaign import prepare_holdout

    protocol_raw = load_protocol().canonical_dict()
    protocol_raw["holdout"] = {
        **protocol_raw["holdout"],
        "dataset_ids": [],
        "manifest_hashes": [],
        "truth_hashes": [],
        "split_config_hash": "",
        "code_version": "",
    }
    protocol = Phase7Protocol.from_mapping(protocol_raw)
    holdout = _scenario(
        tmp_path / "holdout.yaml",
        name="tiny-holdout",
        run_id="tiny-holdout",
        split="detection_holdout",
    )
    matrix = CampaignMatrix.from_mapping(
        {
            "version": "phase7-campaign.v1",
            "protocol": "configs/eval/phase7_protocol.v1.yaml",
            "calibration": {
                "scenario": str(holdout),
                "seeds": [42],
                "noise_profiles": ["profile-a.v1"],
            },
            "self": {
                "scenario": str(holdout),
                "seeds": [42],
                "noise_profiles": ["profile-a.v1"],
            },
            "shift": {
                "scenario": str(holdout),
                "seeds": [42],
                "noise_profiles": ["profile-a.v1"],
            },
            "ablation": {"seeds": [42]},
            "learning": {"seeds": [42]},
            "triage": {"seeds": [42]},
            "holdout": {
                "scenario": str(holdout),
                "seeds": [2027],
                "noise_profiles": ["profile-a.v1"],
            },
        }
    )
    with pytest.raises(ValueError, match="below the pre-registered power target"):
        prepare_holdout(
            protocol=protocol,
            matrix=matrix,
            out_root=tmp_path / "artifacts",
            authorized=True,
        )


def test_holdout_prepare_refuses_without_owner_authorization(tmp_path: Path) -> None:
    from immune.eval.campaign import prepare_holdout
    from immune.eval.protocol import load_campaign_matrix, load_protocol

    with pytest.raises(ValueError, match="explicit owner authorization"):
        prepare_holdout(
            protocol=load_protocol(),
            matrix=load_campaign_matrix(),
            out_root=tmp_path / "artifacts",
        )


def test_campaign_spec_requires_explicit_holdout_mode(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="explicit --holdout"):
        CampaignSpec(
            protocol=load_protocol(),
            matrix=CampaignMatrix.from_mapping(
                {
                    "version": "phase7-campaign.v1",
                    "protocol": "configs/eval/phase7_protocol.v1.yaml",
                    "calibration": {
                        "scenario": "configs/scenarios/eval_demo.yaml",
                        "seeds": [42],
                        "noise_profiles": ["profile-a.v1"],
                    },
                    "self": {
                        "scenario": "configs/scenarios/eval_legitimate.yaml",
                        "seeds": [42],
                        "noise_profiles": ["profile-clean.v1"],
                    },
                    "shift": {
                        "scenario": "configs/scenarios/eval_demo.yaml",
                        "seeds": [42],
                        "noise_profiles": ["profile-b.v1"],
                    },
                    "ablation": {"seeds": [42]},
                    "learning": {"seeds": [42]},
                    "triage": {"seeds": [42]},
                    "holdout": {
                        "scenario": "configs/scenarios/eval_detection_holdout.yaml",
                        "seeds": [2027],
                        "noise_profiles": ["profile-b.v1"],
                    },
                }
            ),
            out_root=tmp_path,
            sections=("holdout",),
        )


def test_process_pool_matches_sequential_scoring(tmp_path: Path) -> None:
    from immune.eval.campaign import _run_tasks

    scenario = _scenario(tmp_path / "scenario.yaml", name="tiny", run_id="tiny")
    training = _training(tmp_path / "training.yaml")
    sequential_root = tmp_path / "sequential"
    parallel_root = tmp_path / "parallel"
    sequential_tasks = [
        _task(sequential_root, scenario, training, seed=42),
        _task(sequential_root, scenario, training, seed=43),
    ]
    parallel_tasks = [
        _task(parallel_root, scenario, training, seed=42),
        _task(parallel_root, scenario, training, seed=43),
    ]
    sequential = _run_tasks(sequential_tasks, workers=1, resume=False)
    parallel = _run_tasks(parallel_tasks, workers=2, resume=False)
    assert [row.status for row in sequential] == ["completed", "completed"]
    assert [row.status for row in parallel] == ["completed", "completed"]
    sequential_hashes = {
        row.task_id: row.cell.scores_hash for row in sequential if row.cell is not None
    }
    parallel_hashes = {
        row.task_id: row.cell.scores_hash for row in parallel if row.cell is not None
    }
    assert sequential_hashes == parallel_hashes


def test_campaign_defaults_to_the_bound_holdout_code_version(tmp_path: Path) -> None:
    from immune.eval.protocol import load_campaign_matrix, load_protocol

    spec = CampaignSpec(
        protocol=load_protocol(),
        matrix=load_campaign_matrix(),
        out_root=tmp_path,
        sections=("calibration",),
    )
    assert spec.code == load_protocol().holdout["code_version"]


def test_holdout_campaign_fails_fast_for_missing_bound_datasets(tmp_path: Path) -> None:
    from immune.eval.protocol import load_campaign_matrix, load_protocol

    with pytest.raises(ValueError, match="bound holdout dataset directories are missing"):
        CampaignSpec(
            protocol=load_protocol(),
            matrix=load_campaign_matrix(),
            out_root=tmp_path,
            sections=("holdout",),
            holdout=True,
            signoff_roles=("evaluation_owner", "project_owner"),
        )


def test_holdout_campaign_rejects_a_code_version_that_changes_dataset_ids(tmp_path: Path) -> None:
    from immune.eval.protocol import load_campaign_matrix, load_protocol

    with pytest.raises(ValueError, match="does not reproduce the bound holdout dataset IDs"):
        CampaignSpec(
            protocol=load_protocol(),
            matrix=load_campaign_matrix(),
            out_root=tmp_path,
            sections=("holdout",),
            holdout=True,
            signoff_roles=("evaluation_owner", "project_owner"),
            code_version_value="not-the-bound-version",
        )


def test_holdout_run_id_uses_the_scenario_run_id_not_the_filename() -> None:
    from immune.eval.campaign import _holdout_run_id

    assert (
        _holdout_run_id(
            "configs/scenarios/eval_detection_holdout_powered.yaml",
            2027,
            "profile-a.v1",
        )
        == "eval-holdout-powered-a-s2027-profile-a.v1"
    )


def test_holdout_scenario_uses_the_task_noise_profile() -> None:
    from immune.eval.campaign import _holdout_run_id, _scenario_for

    scenario, _digest = _scenario_for(
        "configs/scenarios/eval_detection_holdout_powered.yaml",
        seed=2027,
        run_id=_holdout_run_id(
            "configs/scenarios/eval_detection_holdout_powered.yaml",
            2027,
            "profile-b.v1",
        ),
        noise_profile="profile-b.v1",
    )
    assert scenario.noise_profile == "profile-b.v1"


def test_ablation_scoring_task_has_a_distinct_identity(tmp_path: Path) -> None:
    from immune.eval.protocol import load_campaign_matrix, load_protocol

    spec = CampaignSpec(
        protocol=load_protocol(),
        matrix=load_campaign_matrix(),
        out_root=tmp_path,
        sections=("calibration", "ablation"),
    )
    calibration = next(
        task for task in spec.scoring_tasks() if task.section == "calibration" and task.seed == 101
    )
    ablation = next(
        task for task in spec.scoring_tasks() if task.section == "ablation" and task.seed == 101
    )
    assert calibration.task_id != ablation.task_id
    assert ablation.arm == "ablation_scoring"

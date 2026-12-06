from __future__ import annotations

import json
from pathlib import Path

import pytest

from immune.adapters.wms.task_context import JsonTaskContext
from immune.domain.evaluation import FailureArchetype
from immune.eval.config import (
    load_budget,
    load_noise,
    load_scenario,
    load_splits,
    load_tolerances,
)
from immune.eval.dataset import generate_dataset
from immune.eval.detection import evaluate_detection
from immune.eval.detection_report import (
    write_detection_report,
)
from immune.eval.parquet import read_rows
from immune.eval.splits import HoldoutSealedError, assert_evaluable

pytestmark = [pytest.mark.detection]


@pytest.fixture(scope="module")
def evaluation(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("detection")
    tolerances = load_tolerances()
    budget = load_budget()
    splits = load_splits()
    scenario = load_scenario(Path("configs/scenarios/eval_demo.yaml"))
    training_scenario = load_scenario(Path("configs/scenarios/eval_legitimate.yaml"))
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=root / "datasets",
        code_version_value="test",
        cache=False,
    )
    training = generate_dataset(
        scenario=training_scenario,
        noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=root / "datasets",
        code_version_value="test",
        cache=False,
    )
    result = evaluate_detection(
        dataset,
        training_dataset=training,
        tolerances=tolerances,
        budget=budget,
    )
    return result, root


def test_detection_recall_evidence_and_tournament(evaluation) -> None:
    result, _root = evaluation
    injection = result.metrics.injection_only.metrics
    assert injection.total_episodes == 8
    assert injection.recall >= 0.5
    assert injection.precision >= 0.5
    assert result.evidence_complete == result.evidence_total
    assert result.evidence_total > 0
    families = {row.family.value for row in result.detection.results}
    assert "innate" in families
    assert "duplicate_serial" in {row.archetype_family for row in result.detection.results}
    assert result.tournament["holdout_read"] is False
    assert result.tournament["underpowered"] is True
    assert result.tournament["disabled_families"]
    assert {arm["name"] for arm in result.tournament["arms"]} >= {
        "innate_only",
        "stage1",
        "stage1_zoo",
    }
    assert result.calibration["holdout_read"] is False
    assert result.calibration["label_provenance"] == "harness_join_after_scoring"
    assert result.metrics.by_archetype["expiry_drift"].matched_episodes == 1
    assert result.metrics.by_archetype["recurring_shrink"].matched_episodes == 1
    assert all(alarm.result.calibrated_probability is not None for alarm in result.alarms)
    for alarm in result.alarms:
        body = alarm.evidence_json()
        assert body["result"]["feature_window_ids"]
        assert body["result"]["artifact_id"]
        assert body["result"]["state_hash"]
        assert "truth" not in json.dumps(body).lower()
        assert "injection" not in json.dumps(body).lower()


def test_task_context_activates_substitution_rule(evaluation) -> None:
    result, _root = evaluation
    candidate = next(
        event
        for event in result.phase3.events
        if event.type.value == "pick" and getattr(event, "task_id", None)
    )
    context = JsonTaskContext({(result.dataset.run_id, str(candidate.task_id)): "99999999999999"})
    rerun = evaluate_detection(
        result.dataset,
        training_dataset=result.training_dataset,
        tolerances=load_tolerances(),
        budget=load_budget(),
        task_context=context,
    )
    assert any(
        row.context.get("task_id") == str(candidate.task_id) for row in rerun.detection.results
    )
    assert any(
        row.archetype_family == "sku_substitution"
        and row.context.get("task_id") == str(candidate.task_id)
        for row in rerun.detection.results
    )


def test_every_injected_archetype_is_represented_in_the_dataset(evaluation) -> None:
    result, _root = evaluation
    archetypes = {episode.archetype.value for episode in result.dataset.episodes}
    assert {archetype.value for archetype in FailureArchetype} <= archetypes
    assert len(result.training.dataset.injections) == 0


def test_report_files_and_alarm_parquet(evaluation, tmp_path: Path) -> None:
    result, _root = evaluation
    paths = write_detection_report(result, out_root=tmp_path)
    for key in ("metrics", "calibration", "tournament", "manifest", "alarms"):
        assert paths[key].exists(), key
    rows = read_rows(paths["alarms"])
    assert rows
    assert all("truth" not in name for name in rows[0])
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    assert manifest["holdout_read"] is False
    assert manifest["feature_schema_hash"]
    assert manifest["baseline_artifact_id"]


def test_holdout_is_refused_before_any_scoring(evaluation) -> None:
    _result, root = evaluation
    tolerances = load_tolerances()
    budget = load_budget()
    splits = load_splits()
    holdout = load_scenario(Path("configs/scenarios/eval_detection_holdout.yaml"))
    dataset = generate_dataset(
        scenario=holdout,
        noise=load_noise(Path("configs/noise/profile-b.v1.yaml")),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=root / "holdout-datasets",
        code_version_value="test",
        cache=False,
    )
    with pytest.raises(HoldoutSealedError):
        assert_evaluable(dataset.scenario.split, splits)
    with pytest.raises(HoldoutSealedError):
        evaluate_detection(
            dataset,
            training_dataset=dataset,
            tolerances=tolerances,
            budget=budget,
        )

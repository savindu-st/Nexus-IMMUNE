from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from immune.application.learning_config import load_learning_policy
from immune.eval.config import (
    load_budget,
    load_noise,
    load_scenario,
    load_splits,
    load_tolerances,
)
from immune.eval.dataset import generate_dataset
from immune.eval.detection import evaluate_detection
from immune.eval.learning import (
    SimOperatorLabelPolicy,
    evaluate_learning,
    load_learning_protocol,
)
from immune.eval.splits import (
    HoldoutSealedError,
    assert_evaluable,
    learning_holdout_opened,
    open_learning_holdout,
    seal_dataset,
)

pytestmark = pytest.mark.learning


@pytest.fixture(scope="module")
def evaluation(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("learning")
    tolerances = load_tolerances()
    budget = load_budget()
    splits = load_splits()
    dataset = generate_dataset(
        scenario=load_scenario(Path("configs/scenarios/eval_demo.yaml")),
        noise=load_noise(),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=root / "datasets",
        code_version_value="test",
        cache=False,
    )
    training = generate_dataset(
        scenario=load_scenario(Path("configs/scenarios/eval_legitimate.yaml")),
        noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=root / "datasets",
        code_version_value="test",
        cache=False,
    )
    return (
        evaluate_detection(
            dataset,
            training_dataset=training,
            tolerances=tolerances,
            budget=budget,
        ),
        root,
    )


def test_protocol_hash_is_stable_and_detection_holdout_stays_sealed() -> None:
    protocol = load_learning_protocol()
    assert len(protocol.protocol_hash()) == 64
    assert protocol.protocol_hash() == load_learning_protocol().protocol_hash()
    assert protocol.detection_holdout == "sealed"
    with pytest.raises(HoldoutSealedError):
        assert_evaluable("detection_holdout")
    with pytest.raises(HoldoutSealedError):
        assert_evaluable("learning_holdout")


def test_learning_holdout_requires_protocol_and_signoff(tmp_path: Path) -> None:
    protocol = load_learning_protocol()
    with pytest.raises(HoldoutSealedError):
        open_learning_holdout(
            tmp_path / "holdout", protocol_hash="", signoff_role="evaluation_owner"
        )
    with pytest.raises(HoldoutSealedError):
        open_learning_holdout(
            tmp_path / "holdout",
            protocol_hash=protocol.protocol_hash(),
            signoff_role="viewer",
        )
    holdout = tmp_path / "holdout"
    seal_dataset(
        holdout,
        dataset_id="ds-learning-test",
        manifest_hash="0" * 64,
        split="learning_holdout",
    )
    record = open_learning_holdout(
        holdout,
        protocol_hash=protocol.protocol_hash(),
        signoff_role="evaluation_owner",
    )
    assert record["split"] == "learning_holdout"
    assert learning_holdout_opened(tmp_path / "holdout", protocol_hash=protocol.protocol_hash())
    access = (tmp_path / "holdout" / "HOLDOUT_ACCESS.log").read_text().splitlines()
    assert json.loads(access[-1])["action"] == "learning_holdout_opened"


def test_learning_evaluation_arms_negative_control_and_audits(evaluation) -> None:
    result, _root = evaluation
    protocol = load_learning_protocol()
    policy = load_learning_policy()
    learning = evaluate_learning(
        result,
        protocol=protocol,
        learning_policy=policy,
        audit_policy=policy.audit,
        audit_reserve_share=Decimal("0.10"),
        controller_minutes=180,
    )
    payload = learning.to_dict()
    assert {arm["name"] for arm in payload["arms"]} == {
        "learning_on",
        "frozen",
        "strong_baseline",
    }
    assert payload["negative_control"]["method"] == "shuffled_labels"
    assert payload["audits"]["planned"] >= 0
    assert payload["censoring"]["censored"] >= 0
    assert payload["detection_holdout_read"] is False
    assert payload["holdout_opened"] is False
    assert payload["non_degeneracy"]["degenerate"] is True
    assert payload["non_degeneracy"]["valid"] is False
    assert payload["audits"]["frame_source"] == "eligible_location"
    assert payload["audits"]["frame_size"] >= payload["audits"]["detected_frame_size"]


def test_sim_operator_labels_are_deterministic(evaluation) -> None:
    result, _root = evaluation
    protocol = load_learning_protocol()
    rows = [
        {
            "case_id": str(case.case_id),
            "detection_at": case.detection_at,
        }
        for case in result.cases
    ]
    truth = {
        str(case_id): True for case_id in result.phase3.metrics.all_truth.table.matched_case_ids
    }
    policy = SimOperatorLabelPolicy(protocol)
    first = policy.labels(cases=rows, truth_positive=truth, at=result.dataset.scenario.run_end)
    second = policy.labels(cases=rows, truth_positive=truth, at=result.dataset.scenario.run_end)
    assert [(row.case_id, row.outcome, row.delay_minutes, row.recorded_at) for row in first] == [
        (row.case_id, row.outcome, row.delay_minutes, row.recorded_at) for row in second
    ]
    assert all(row.source == "sim_operator" for row in first)


def test_learning_modules_do_not_import_the_evaluation_harness_or_truth() -> None:
    files = [
        Path("src/immune/domain/learning.py"),
        Path("src/immune/application/learning.py"),
        *sorted(Path("src/immune/memory").glob("*.py")),
    ]
    for path in files:
        text = path.read_text(encoding="utf-8")
        forbidden = [
            line
            for line in text.splitlines()
            if line.strip().startswith(
                ("import immune.eval", "from immune.eval", "import sim_truth", "from sim_truth")
            )
        ]
        assert forbidden == [], (path, forbidden)

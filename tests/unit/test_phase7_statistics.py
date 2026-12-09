from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from immune.domain.cases import EvidenceReason
from immune.domain.detection import DetectorFamily, DetectorResult
from immune.eval.oof import assign_folds, fit_final, fit_out_of_fold
from immune.eval.pooled import ArmEvaluation, build_gates, pool_arms
from immune.eval.protocol import load_campaign_matrix, load_protocol
from immune.eval.stats import (
    design_effect,
    holm_bonferroni,
    two_level_cluster_bootstrap_interval,
)

pytestmark = [pytest.mark.unit, pytest.mark.phase7]


def test_protocol_and_campaign_matrix_are_frozen_and_hashed() -> None:
    protocol = load_protocol()
    assert protocol.frozen
    assert len(protocol.protocol_hash()) == 64
    assert protocol.primary_metric == "case_precision_injection_only"
    assert protocol.recall_gate["frozen_value"] == "0.75"
    assert protocol.signoff_roles == ("evaluation_owner", "project_owner")
    assert protocol.holdout_identity_frozen() is True
    assert len(protocol.holdout_identity()["dataset_ids"]) == 6
    matrix = load_campaign_matrix()
    assert len(matrix.matrix_hash()) == 64
    assert matrix.section("calibration").seeds == (42, 43, 101, 102, 103, 104, 105, 106, 107, 108)
    assert matrix.section("holdout").seeds == (2027, 2031, 2032)


def test_protocol_rejects_an_unsigned_holdout() -> None:
    protocol = load_protocol()
    raw = protocol.canonical_dict()
    raw["holdout"] = {**raw["holdout"], "signoff_roles": ["evaluation_owner"]}
    with pytest.raises(ValueError, match="sign-off roles"):
        type(protocol).from_mapping(raw)


def test_two_level_bootstrap_is_reproducible_and_design_effect_is_positive() -> None:
    values = [1.0] * 25 + [0.0] * 25
    runs = ["run-a"] * 25 + ["run-b"] * 25
    clusters = [f"c{index // 5}" for index in range(50)]
    first = two_level_cluster_bootstrap_interval(values, runs, clusters, seed=7, resamples=200)
    second = two_level_cluster_bootstrap_interval(values, runs, clusters, seed=7, resamples=200)
    assert first == second
    assert 0.0 <= first.low <= first.high <= 1.0
    deff, ess, n = design_effect(values, clusters)
    assert n == 50
    assert deff >= 1.0
    assert 0 < ess <= 50


def test_holm_bonferroni_is_step_down_and_deterministic() -> None:
    first = holm_bonferroni({"b": 0.01, "a": 0.04, "c": 0.20})
    second = holm_bonferroni({"a": 0.04, "c": 0.20, "b": 0.01})
    assert first.to_dict() == second.to_dict()
    assert first.rejected["b"] is True
    assert first.rejected["c"] is False
    assert 0.02 <= first.adjusted["b"] <= 0.03


def _result(index: int, family: DetectorFamily, score: str) -> DetectorResult:
    from datetime import UTC, datetime, timedelta

    start = datetime(2026, 3, 1, tzinfo=UTC) + timedelta(hours=index)
    return DetectorResult(
        family=family,
        archetype_family="recurring_shrink",
        reason_code=EvidenceReason.RECURRING_SHRINK,
        artifact_id="b" * 64,
        gtin="01234567890123",
        location_key=f"BIN-A-{index % 3:02d}",
        lot_id="LOT-1",
        zone_key="ZONE-A",
        feature_window_ids=(uuid4(),),
        feature_versions=(2,),
        feature_values={"event_count": 1},
        context={},
        context_level="stage2",
        shrinkage=Decimal("0"),
        effective_sample=Decimal("1"),
        baseline_value=Decimal("0"),
        variance_floor=Decimal("0"),
        score=Decimal(score),
        threshold=Decimal("2.000000"),
        score_components={"score": Decimal(score)},
        calibrated_probability=None,
        event_ids=(uuid4(),),
        evidence_window_start=start,
        evidence_window_end=start + timedelta(hours=1),
        state_revision=index,
        state_hash="a" * 64,
    )


def test_out_of_fold_fits_only_on_other_seeds_and_final_fits_on_all() -> None:
    scores = {}
    labels = {}
    for seed in (101, 102, 103, 104):
        scores[seed] = [
            _result(0, DetectorFamily.RESIDUAL_Z, str(seed / 10)),
            _result(1, DetectorFamily.RESIDUAL_Z, str(seed / 10 + 1)),
        ]
        labels[seed] = {0: 0, 1: 1}
    folds = fit_out_of_fold(scores, labels, folds=2)
    assert [(row.held_out_seeds, row.fitted_on_seeds) for row in folds] == [
        ((101, 103), (102, 104)),
        ((102, 104), (101, 103)),
    ]
    assert all(row.calibrators for row in folds)
    final, positives, negatives = fit_final(scores, labels)
    assert set(final) == {DetectorFamily.RESIDUAL_Z}
    assert positives == negatives == 4


def test_assign_folds_requires_a_seed_per_fold() -> None:
    assert assign_folds((42, 43, 101, 102, 103, 104, 105, 106, 107, 108), folds=5) == {
        42: 0,
        43: 1,
        101: 2,
        102: 3,
        103: 4,
        104: 0,
        105: 1,
        106: 2,
        107: 3,
        108: 4,
    }
    with pytest.raises(ValueError):
        assign_folds((42,), folds=5)


def _evaluation(run_id: str, seed: int, tp: int, fp: int) -> ArmEvaluation:
    return ArmEvaluation(
        section="calibration",
        run_id=run_id,
        seed=seed,
        arm="innate_only",
        true_positives=tp,
        false_positives=fp,
        false_negatives=0,
        unresolved_cases=0,
        superseded_cases=0,
        data_gap_cases=0,
        total_cases=tp + fp,
        total_episodes=tp,
        alarms=tp + fp,
        cases=tp + fp,
        brier=0.1,
        ece=0.05,
        brier_samples=tp + fp,
        latency_ms=(1000,) * tp,
        precision_values=tuple([1.0] * tp + [0.0] * fp),
        precision_clusters=tuple(f"c-{run_id}-{index}" for index in range(tp + fp)),
        recall_values=tuple([1.0] * tp),
        recall_clusters=tuple(f"e-{run_id}-{index}" for index in range(tp)),
        evidence_complete=tp + fp,
        evidence_total=tp + fp,
    )


def test_pooled_counts_and_gates_never_default_to_pass() -> None:
    pooled = pool_arms([_evaluation("run-1", 1, 8, 2), _evaluation("run-2", 2, 7, 3)])
    assert pooled.true_positives == 15
    assert pooled.false_positives == 5
    assert pooled.precision == 0.75
    assert pooled.cell_count == 2
    protocol = load_protocol().canonical_dict()
    not_run = build_gates(protocol=protocol, primary=None)
    assert {gate.status for gate in not_run} == {"not_run"}
    run = build_gates(protocol=protocol, primary=pooled)
    failing = {gate.name: gate for gate in run}
    assert failing["primary_precision"].status == "fail"
    assert failing["recall"].status == "pass"
    assert failing["distribution_shift"].status == "not_run"


def test_campaign_manifest_hash_excludes_wall_clock_fields() -> None:
    from immune.eval.campaign import campaign_manifest_hash

    manifest = {
        "campaign_id": "campaign-1",
        "generated_at": "2026-12-08T00:00:00Z",
        "elapsed_seconds": 12.5,
        "cells": [
            {"task_id": "a", "elapsed_seconds": 1.0, "state_hash": "x"},
            {"task_id": "b", "elapsed_seconds": 2.0, "state_hash": "y"},
        ],
    }
    later = {
        **manifest,
        "generated_at": "2026-12-09T00:00:00Z",
        "elapsed_seconds": 99.0,
        "cells": [
            {"task_id": "a", "elapsed_seconds": 9.0, "state_hash": "x"},
            {"task_id": "b", "elapsed_seconds": 8.0, "state_hash": "y"},
        ],
    }
    assert campaign_manifest_hash(manifest) == campaign_manifest_hash(later)
    later["cells"][0]["state_hash"] = "z"
    assert campaign_manifest_hash(manifest) != campaign_manifest_hash(later)


def test_calibration_brier_gate_compares_pooled_values() -> None:
    protocol = load_protocol().canonical_dict()
    pooled = pool_arms([_evaluation("run-1", 1, 8, 2)])
    passing = build_gates(
        protocol=protocol,
        primary=pooled,
        calibration={"calibrated_brier": 0.10, "uncalibrated_brier": 0.20},
    )
    failing = build_gates(
        protocol=protocol,
        primary=pooled,
        calibration={"calibrated_brier": 0.30, "uncalibrated_brier": 0.20},
    )
    assert {gate.name: gate for gate in passing}["calibration_brier"].status == "pass"
    assert {gate.name: gate for gate in failing}["calibration_brier"].status == "fail"


def test_gate_evaluator_always_emits_every_mandatory_gate() -> None:
    names = {
        gate.name for gate in build_gates(protocol=load_protocol().canonical_dict(), primary=None)
    }
    assert names == {
        "primary_precision",
        "recall",
        "detection_latency",
        "design_effect",
        "calibration_brier",
        "count_efficiency",
        "distribution_shift",
        "negative_controls",
        "ablations",
        "learning_scale",
        "stress_chaos",
        "archive_recovery",
        "performance",
        "reproducibility",
        "safety",
        "truth_isolation",
    }

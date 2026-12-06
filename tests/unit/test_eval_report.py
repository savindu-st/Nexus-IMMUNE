from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from immune.application.canonical import sha256_hex
from immune.domain.evaluation import DemandProfile, EvaluationScenario, FailureArchetype
from immune.eval.config import load_budget, load_noise, load_splits, load_tolerances
from immune.eval.dataset import generate_dataset
from immune.eval.harness import run_in_memory
from immune.eval.query import match_counts
from immune.eval.report import write_report
from immune.eval.splits import HoldoutSealedError

pytestmark = [pytest.mark.unit, pytest.mark.eval]

START = datetime(2026, 3, 1, tzinfo=UTC)


def scenario(split: str = "calibration") -> EvaluationScenario:
    return EvaluationScenario(
        name="report-unit",
        version=1,
        run_id="run-report",
        seed=13,
        start=START,
        days=1,
        tick_minutes=30,
        split=split,
        noise_profile="profile-clean.v1",
        demand=DemandProfile(
            sku_count=6,
            receipts_per_day=3,
            orders_per_day=3,
            moves_per_day=1,
            temperature_readings_per_day=1,
            unit_value_cents=100,
        ),
        archetypes=(FailureArchetype.PHANTOM_RECEIPT,),
        injections_per_archetype=1,
    )


def build(tmp_path: Path, split: str = "calibration"):
    return generate_dataset(
        scenario=scenario(split),
        noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
        tolerances=load_tolerances(),
        budget=load_budget(),
        splits=load_splits(),
        out_root=tmp_path,
        code_version_value="test",
        cache=False,
    )


def test_json_markdown_matches_and_manifest(tmp_path: Path) -> None:
    bundle = build(tmp_path)
    result = run_in_memory(bundle, tolerances=load_tolerances(), budget=load_budget())
    paths = write_report(
        result,
        out_dir=tmp_path / "report",
        tolerances=load_tolerances(),
        budget=load_budget(),
    )
    for path in paths.values():
        assert path.exists()
    report = json.loads(paths["metrics"].read_text(encoding="utf-8"))
    assert {"injection_only", "all_truth", "by_archetype", "baseline", "intervals"} <= set(report)
    assert report["truth_hash"] == bundle.manifest.truth_hash
    assert "Injection-only" in paths["markdown"].read_text(encoding="utf-8")
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    raw = paths["metrics"].read_bytes()
    assert manifest["metrics_hash"] == sha256_hex(raw.rstrip(b"\n"))
    counts = match_counts(paths["matches"])
    assert counts.get("all_truth", 0) == len(result.metrics.all_truth.table.matches)
    assert counts.get("injection_only", 0) == len(result.metrics.injection_only.table.matches)


def test_no_truth_fields_in_feature_windows(tmp_path: Path) -> None:
    bundle = build(tmp_path)
    result = run_in_memory(bundle, tolerances=load_tolerances(), budget=load_budget())
    assert result.feature_windows
    for window in result.feature_windows:
        keys = set(window.features)
        assert not any("truth" in key for key in keys)
        assert not any("episode" in key for key in keys)
        assert not any("injection" in key for key in keys)


def test_holdout_is_not_evaluated(tmp_path: Path) -> None:
    bundle = build(tmp_path, split="detection_holdout")
    with pytest.raises(HoldoutSealedError):
        run_in_memory(bundle, tolerances=load_tolerances(), budget=load_budget())
    log = (bundle.directory / "HOLDOUT_ACCESS.log").read_text(encoding="utf-8")
    assert "evaluation_refused" in log
    assert not (bundle.directory / "metrics.json").exists()

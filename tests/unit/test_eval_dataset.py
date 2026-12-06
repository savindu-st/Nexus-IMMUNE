from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from immune.domain.evaluation import DemandProfile, EvaluationScenario, FailureArchetype
from immune.eval.config import (
    load_budget,
    load_noise,
    load_splits,
    load_tolerances,
)
from immune.eval.dataset import generate_dataset, load_dataset
from immune.eval.manifest import DatasetManifest
from immune.eval.query import episode_counts
from immune.eval.splits import HoldoutSealedError, assert_evaluable, seal_dataset, sealed_record

pytestmark = [pytest.mark.unit, pytest.mark.eval]

START = datetime(2026, 3, 1, tzinfo=UTC)


def scenario(**overrides: object) -> EvaluationScenario:
    base = EvaluationScenario(
        name="dataset-unit",
        version=1,
        run_id="run-dataset",
        seed=11,
        start=START,
        days=1,
        tick_minutes=60,
        split="calibration",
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
    return replace(base, **overrides)  # type: ignore[arg-type]


def build(tmp_path: Path, **overrides: object):
    return generate_dataset(
        scenario=scenario(**overrides),
        noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
        tolerances=load_tolerances(),
        budget=load_budget(),
        splits=load_splits(),
        out_root=tmp_path,
        code_version_value="test",
        cache=False,
    )


def test_dataset_is_reproducible(tmp_path: Path) -> None:
    first = build(tmp_path / "a")
    second = build(tmp_path / "b")
    assert first.dataset_id == second.dataset_id
    assert first.manifest.manifest_hash() == second.manifest.manifest_hash()
    assert first.manifest.truth_hash == second.manifest.truth_hash
    assert [entry.sha256 for entry in first.manifest.files] == [
        entry.sha256 for entry in second.manifest.files
    ]
    assert first.manifest.event_count > 0
    assert first.manifest.tick_count > 0


def test_cached_dataset_is_not_regenerated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = build(tmp_path)
    import immune.eval.dataset as dataset_module

    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError("cached dataset must not regenerate")

    monkeypatch.setattr(dataset_module, "build_world", explode)
    second = generate_dataset(
        scenario=first.scenario,
        noise=first.noise,
        tolerances=load_tolerances(),
        budget=load_budget(),
        splits=load_splits(),
        out_root=tmp_path,
        code_version_value="test",
        cache=True,
    )
    assert second.dataset_id == first.dataset_id
    assert second.manifest.manifest_hash() == first.manifest.manifest_hash()


def test_manifest_schema_validates(tmp_path: Path) -> None:
    bundle = build(tmp_path)
    schema = DatasetManifest.model_json_schema()
    Draft202012Validator(schema).validate(json.loads(bundle.manifest.model_dump_json()))


def test_query_episode_counts_match_dataset(tmp_path: Path) -> None:
    bundle = build(tmp_path)
    counts = episode_counts(bundle.directory)
    expected: dict[str, int] = {}
    for episode in bundle.episodes:
        expected[episode.archetype.value] = expected.get(episode.archetype.value, 0) + 1
    assert counts == expected


def test_detection_holdout_is_sealed_and_not_evaluable(tmp_path: Path) -> None:
    splits = load_splits()
    bundle = build(tmp_path, split="detection_holdout")
    payload = seal_dataset(
        bundle.directory,
        dataset_id=bundle.dataset_id,
        manifest_hash=bundle.manifest.manifest_hash(),
        split="detection_holdout",
        splits=splits,
    )
    assert payload["split"] == "detection_holdout"
    assert sealed_record(bundle.directory) is not None
    with pytest.raises(HoldoutSealedError):
        assert_evaluable("detection_holdout", splits)
    assert not (bundle.directory / "metrics.json").exists()


def test_load_verifies_file_hashes(tmp_path: Path) -> None:
    bundle = build(tmp_path)
    events = bundle.directory / "events.parquet"
    original = events.read_bytes()
    events.write_bytes(original + b"tamper")
    with pytest.raises(ValueError, match="hash mismatch"):
        load_dataset(bundle.directory)


def test_committed_eval_manifest_schemas_match_models() -> None:
    from immune.eval.manifest import ReportManifest

    root = Path(__file__).parents[2] / "contracts" / "eval"
    assert (
        json.loads((root / "dataset-manifest.v1.schema.json").read_text(encoding="utf-8"))
        == DatasetManifest.model_json_schema()
    )
    assert (
        json.loads((root / "report-manifest.v1.schema.json").read_text(encoding="utf-8"))
        == ReportManifest.model_json_schema()
    )

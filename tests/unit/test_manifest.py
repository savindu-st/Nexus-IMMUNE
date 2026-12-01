from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator

from immune.contract_schemas import manifest_schema
from immune.eval.manifest import RunManifest, build_manifest, hash_config, hash_file

pytestmark = pytest.mark.unit


def test_config_hash_is_key_order_independent() -> None:
    assert hash_config({"b": 2, "a": 1}) == hash_config({"a": 1, "b": 2})
    assert hash_config({"a": 1}) != hash_config({"a": 2})


def test_manifest_is_schema_valid_and_deterministic(tmp_path: object) -> None:
    lock = tmp_path / "uv.lock"  # type: ignore[operator]
    lock.write_text("locked")
    manifest = build_manifest(
        run_id="run-1",
        scenario="phantom-receipt",
        seed=7,
        config={"policy": "policy.v1"},
        lock_path=lock,
    )
    assert manifest.seed == 7
    assert manifest.event_schema_versions["receipt"] == 1
    assert manifest.dependency_lock_hash == hash_file(lock)
    assert manifest.generated_at.tzinfo is not None
    schema = json.loads(manifest_schema())
    Draft202012Validator(schema).validate(json.loads(manifest.model_dump_json()))
    assert isinstance(manifest, RunManifest)

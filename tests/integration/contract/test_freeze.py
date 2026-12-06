from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

ROOT = Path(__file__).parents[3]
EVENTS = ROOT / "contracts" / "events"
MANIFEST = EVENTS / "v1-freeze.json"


def test_freeze_manifest_covers_every_committed_event_schema() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    schemas = manifest["schemas"]
    committed = {
        f"contracts/events/{path.name}": hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(EVENTS.glob("*.schema.json"))
    }
    assert schemas == committed
    assert manifest["schema_version"] == 1
    assert manifest["state_hash_version"] == "twin.v2"
    assert manifest["action_log_scopes"] == ["finalized", "fixed_arrival"]


def test_freeze_drift_is_detected() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    path = EVENTS / "receipt.v1.schema.json"
    assert (
        manifest["schemas"][f"contracts/events/{path.name}"]
        == hashlib.sha256(path.read_bytes()).hexdigest()
    )
    mutated = path.read_bytes() + b"\n"
    assert (
        manifest["schemas"][f"contracts/events/{path.name}"] != hashlib.sha256(mutated).hexdigest()
    )

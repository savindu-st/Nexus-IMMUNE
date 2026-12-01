from __future__ import annotations

import json
from pathlib import Path

import pytest

from immune.application.canonical import (
    action_log_hash,
    audit_entry_hash,
    canonical_json,
    event_hash,
    state_hash,
)
from immune.domain.events import parse_event

pytestmark = pytest.mark.golden

GOLDEN = Path(__file__).parent / "fixtures"
EVENTS = Path(__file__).parents[1] / "fixtures" / "events"


def _expected() -> dict[str, object]:
    return json.loads((GOLDEN / "expected_hashes.json").read_text(encoding="utf-8"))


def test_rfc8785_published_vectors() -> None:
    assert canonical_json([None, True, False]) == b"[null,true,false]"
    assert canonical_json([333333333.33333329, 1e30, 4.50, 2e-3, 1e-27]) == (
        b"[333333333.3333333,1e+30,4.5,0.002,1e-27]"
    )
    assert canonical_json(
        {
            "\u20ac": "Euro Sign",
            "\u000f": "Control Character",
            "\u0041": "Latin Capital Letter A",
        }
    ) == (
        b'{"\\u000f":"Control Character","A":"Latin Capital Letter A","\xe2\x82\xac":"Euro Sign"}'
    )


def test_same_object_serializes_identically() -> None:
    value = {"z": [1, 2, 3], "a": {"b": None, "c": True}}
    assert canonical_json(value) == canonical_json(value)


def test_event_golden_hashes() -> None:
    expected = _expected()["events"]
    assert isinstance(expected, dict)
    for path in sorted(EVENTS.glob("*.json")):
        if path.name.startswith("invalid_"):
            continue
        event = parse_event(json.loads(path.read_text(encoding="utf-8")))
        assert event_hash(event).hex() == expected[path.stem], path.stem


def test_state_golden_hash_and_wall_clock_exclusion() -> None:
    state = json.loads((GOLDEN / "state.json").read_text(encoding="utf-8"))
    expected = _expected()["state"]
    assert state_hash(state).hex() == expected
    mutated = dict(state)
    mutated["updated_at"] = "2030-01-01T00:00:00Z"
    mutated["live_updated_at"] = "2030-01-01T00:00:00Z"
    assert state_hash(mutated).hex() == expected
    mutated["on_hand"] = "11.000"
    assert state_hash(mutated).hex() != expected


def test_action_log_golden_hash_and_wall_clock_exclusion() -> None:
    records = json.loads((GOLDEN / "action_log.json").read_text(encoding="utf-8"))
    expected = _expected()["action_log"]
    assert action_log_hash(records).hex() == expected
    mutated = [dict(record) for record in records]
    mutated[0]["created_at"] = "2030-01-01T00:00:00Z"
    mutated[2]["ingested_at"] = "2030-01-01T00:00:00Z"
    assert action_log_hash(mutated).hex() == expected
    mutated[1]["minutes"] = 10
    assert action_log_hash(mutated).hex() != expected


def test_event_hash_excludes_ingested_at_and_changes_on_payload() -> None:
    payload = json.loads((EVENTS / "receipt.json").read_text(encoding="utf-8"))
    event = parse_event(payload)
    baseline = event_hash(event)
    with_ingested = {
        **event.model_dump(mode="python", exclude_none=True),
        "ingested_at": "2026-01-05T08:15:01Z",
    }
    assert event_hash(with_ingested) == baseline
    changed = dict(payload)
    changed["qty"] = "13.000"
    assert event_hash(changed) != baseline


def test_audit_entry_hash_golden() -> None:
    expected = _expected()["audit_entry"]
    payload = json.dumps({"event": "approval.created"}, separators=(",", ":")).encode()
    assert audit_entry_hash(b"\x00" * 32, payload).hex() == expected

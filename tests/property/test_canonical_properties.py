from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from immune.application.canonical import (
    action_log_hash,
    audit_entry_hash,
    canonical_json,
    event_hash,
    state_hash,
)
from immune.domain.events import parse_event
from immune.domain.ids import simulated_event_id

key = st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=8)
scalar = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-(2**31), max_value=2**31),
    st.text(max_size=12),
)
json_value = st.recursive(
    st.one_of(scalar, st.lists(scalar, max_size=4)),
    lambda children: st.one_of(
        st.dictionaries(key, children, max_size=4),
        st.lists(children, max_size=4),
    ),
    max_leaves=12,
)


pytestmark = pytest.mark.property


@given(json_value)
def test_canonical_json_is_stable(value: object) -> None:
    assert canonical_json(value) == canonical_json(value)


@given(st.dictionaries(key, scalar, max_size=6))
def test_insertion_order_does_not_change_hash(value: dict[str, object]) -> None:
    reordered = dict(reversed(list(value.items())))
    assert canonical_json(value) == canonical_json(reordered)


@given(st.dictionaries(key, scalar, max_size=6))
def test_state_hash_ignores_wall_clock_fields(value: dict[str, object]) -> None:
    base = dict(value)
    base["updated_at"] = "2026-01-05T08:00:00Z"
    base["live_updated_at"] = "2026-01-05T08:00:01Z"
    changed = dict(base)
    changed["updated_at"] = "2027-01-05T08:00:00Z"
    changed["live_updated_at"] = "2027-01-05T08:00:01Z"
    assert state_hash(base) == state_hash(changed)


def _receipt(source_seq: int, qty: str) -> dict[str, object]:
    return {
        "event_id": str(simulated_event_id("run-1", "wms.receiving", source_seq)),
        "run_id": "run-1",
        "type": "receipt",
        "event_class": "observation",
        "occurred_at": "2026-01-05T08:15:00Z",
        "source_id": "wms.receiving",
        "source_seq": source_seq,
        "schema_version": 1,
        "supersedes_event_id": None,
        "gtin": "01234567890123",
        "lot_id": "LOT-1",
        "to_location": "DOCK-1",
        "qty": qty,
        "uom": "EA",
    }


@given(st.integers(min_value=0, max_value=1_000_000), st.integers(0, 999))
def test_event_hash_is_deterministic(source_seq: int, frac: int) -> None:
    event = _receipt(source_seq, f"12.{frac:03d}")
    first = event_hash(parse_event(event))
    second = event_hash(parse_event(dict(reversed(list(event.items())))))
    assert first == second


@given(st.integers(min_value=0, max_value=1_000_000))
def test_included_field_changes_event_hash(source_seq: int) -> None:
    first = event_hash(parse_event(_receipt(source_seq, "12.000")))
    second = event_hash(parse_event(_receipt(source_seq, "13.000")))
    assert first != second


def test_audit_hash_is_length_prefixed() -> None:
    previous = b"\x01" * 32
    assert audit_entry_hash(previous, b"payload") == audit_entry_hash(previous, b"payload")
    assert audit_entry_hash(previous, b"payload") != audit_entry_hash(previous, b"other")


@given(st.lists(st.dictionaries(key, scalar, max_size=3), max_size=4))
def test_action_log_hash_ignores_wall_clock(records: list[dict[str, object]]) -> None:
    for record in records:
        record["ingested_at"] = "2026-01-05T08:00:00Z"
        record["created_at"] = "2026-01-05T08:00:00Z"
    changed = [{**record, "created_at": "2030-01-01T00:00:00Z"} for record in records]
    assert action_log_hash(records) == action_log_hash(changed)

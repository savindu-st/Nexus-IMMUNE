from __future__ import annotations

import pytest

from immune.adapters.in_memory.repositories import InMemoryStateRepository
from immune.application.ports import StateSnapshot

pytestmark = pytest.mark.unit


def test_snapshot_offsets_are_monotonic_and_restorable() -> None:
    repository = InMemoryStateRepository()
    first = StateSnapshot(
        aggregate_type="stock_balance",
        aggregate_key="run|gtin|loc|lot|available",
        version=1,
        last_event_offset=10,
        state_bytes=b'{"on_hand":"1.000"}',
        state_hash=b"\xaa" * 32,
    )
    repository.save_snapshot(first)
    assert repository.load_snapshot("stock_balance", first.aggregate_key) == first
    second = StateSnapshot(
        aggregate_type="stock_balance",
        aggregate_key=first.aggregate_key,
        version=2,
        last_event_offset=20,
        state_bytes=b'{"on_hand":"2.000"}',
        state_hash=b"\xbb" * 32,
    )
    repository.save_snapshot(second)
    restored = repository.load_snapshot("stock_balance", first.aggregate_key)
    assert restored is not None
    assert restored.last_event_offset == 20

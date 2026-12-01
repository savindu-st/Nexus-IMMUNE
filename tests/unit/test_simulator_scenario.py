from __future__ import annotations

from dataclasses import replace

import pytest

from immune.adapters.simulator.scenario import ScenarioSpec, generate

pytestmark = pytest.mark.unit


def _short() -> ScenarioSpec:
    return replace(ScenarioSpec.from_path(), horizon_hours=2)


def test_simulator_emits_deterministic_ids_and_monotonic_sequences() -> None:
    spec = _short()
    first = generate(spec)
    second = generate(spec)
    assert [event.event_id for event in first.events] == [event.event_id for event in second.events]
    sequences: dict[str, int] = {}
    for event in first.events:
        previous = sequences.get(event.source_id)
        if previous is not None:
            assert event.source_seq == previous + 1
        sequences[event.source_id] = event.source_seq
    assert {"tick", "source_heartbeat", "receipt", "putaway"} <= {
        str(event.type) for event in first.events
    }


def test_phantom_receipt_is_observed_but_absent_from_physical_truth() -> None:
    spec = _short()
    stream = generate(spec)
    physical = {
        (row["gtin"], row["location_id"], row["lot_id"]): row["qty"]
        for row in stream.physical_snapshot()
        if row["qty"] != "0.000"
    }
    assert ("01234567890123", "DOCK-1", "LOT-8842") not in physical
    assert physical[("09876543210987", "BIN-B-02", "LOT-9001")] == "6.000"

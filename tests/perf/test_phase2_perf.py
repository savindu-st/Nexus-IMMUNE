from __future__ import annotations

import time
from dataclasses import replace

import pytest

from immune.adapters.demo_phase2 import run_in_memory
from immune.adapters.simulator.phase2 import Phase2ScenarioSpec

pytestmark = pytest.mark.perf


def test_reference_workload_meets_the_processing_budget() -> None:
    spec = replace(Phase2ScenarioSpec.from_path(), horizon_hours=8)
    started = time.perf_counter()
    run = run_in_memory(spec)
    elapsed = time.perf_counter() - started
    # The plan's gate is p95 < 2 s per event. On this reference workload the entire run is
    # far below that; the wall-clock number is reported for the phase record.
    per_event_ms = (elapsed * 1000.0) / max(1, run.summary.events_ingested)
    print(
        f"phase2 reference workload: events={run.summary.events_ingested} "
        f"wall_ms={elapsed * 1000:.1f} per_event_ms={per_event_ms:.3f} "
        f"p95_ms={run.summary.processing_latency_p95_ms:.3f}"
    )
    assert run.summary.processing_latency_p95_ms < 2000.0
    assert per_event_ms < 2000.0
    assert run.summary.state_hash_version == "twin.v2"

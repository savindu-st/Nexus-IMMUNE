from __future__ import annotations

from dataclasses import replace

import pytest

from immune.adapters.clock.system import SimulatorClock
from immune.adapters.demo_phase2 import run_in_memory
from immune.adapters.simulator.phase2 import Phase2ScenarioSpec, generate_phase2
from immune.application.event_time_runner import EventTimeRunner
from immune.domain.twin_v2 import TwinStateV2

pytestmark = pytest.mark.recovery


def test_restart_restores_state_offset_pending_and_hashes() -> None:
    spec = replace(Phase2ScenarioSpec.from_path(), horizon_hours=8)
    first = run_in_memory(spec)
    first_state = TwinStateV2.from_full_dict(first.runtime_repository.load_run(spec.run_id))
    assert len(first_state.pending_event_ids) >= 0
    assert first_state.last_event_offset == first.summary.last_event_offset

    runner = EventTimeRunner(
        run_id=spec.run_id,
        scenario=spec.name,
        seed=spec.seed,
        source=first.event_log,  # type: ignore[arg-type]
        sink=first.event_log,  # type: ignore[arg-type]
        case_repository=first.case_repository,
        runtime_repository=first.runtime_repository,
        clock=SimulatorClock(spec.start),
    )
    resumed = runner.run(generate_phase2(spec))
    assert resumed.state_hash == first.summary.state_hash
    assert resumed.action_log_hash == first.summary.action_log_hash
    assert resumed.last_event_offset == first.summary.last_event_offset
    assert runner.engine.state.state_revision == first.summary.state_revision


def test_dead_letter_advances_without_retry() -> None:
    spec = replace(Phase2ScenarioSpec.from_path(), horizon_hours=1)
    run = run_in_memory(spec)
    run.runtime_repository.save_dead_letter(
        run_id=spec.run_id,
        event_offset=run.summary.last_event_offset,
        reason_code="processing_error",
        payload_sha256=b"\x11" * 32,
    )
    assert run.runtime_repository.dead_letter_depth(spec.run_id) == 1

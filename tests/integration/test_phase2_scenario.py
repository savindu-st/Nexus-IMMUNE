from __future__ import annotations

from dataclasses import replace

import pytest

from immune.adapters.demo_phase2 import run_in_memory
from immune.adapters.simulator.phase2 import Phase2ScenarioSpec, generate_phase2
from immune.application.event_time_runner import EventTimeRunner
from immune.domain.time import format_utc
from immune.domain.twin_v2 import ObligationStatus, StockKey

pytestmark = pytest.mark.unit


def _spec() -> Phase2ScenarioSpec:
    return replace(Phase2ScenarioSpec.from_path(), horizon_hours=8)


def test_phase2_scenario_exercises_disorder_correction_and_source_gap() -> None:
    spec = _spec()
    run = run_in_memory(spec)
    summary = run.summary

    assert summary.state_hash_version == "twin.v2"
    assert summary.tick_index > 0
    assert summary.corrections >= 2
    assert summary.promoted_cases == 2
    assert summary.open_gaps == 0
    assert summary.events_ingested == summary.last_event_offset
    assert run.engine.replay_canonical_hash() == summary.state_hash

    reasons = {correction.reason for correction in run.engine.corrections}
    assert "supersedes" in reasons
    assert "late" in reasons

    normal = StockKey(spec.run_id, "09876543210987", "BIN-C-01", "LOT-9001")
    assert run.state.balances[normal].on_hand == 6
    phantom = StockKey(spec.run_id, "01234567890123", "DOCK-1", "LOT-8842")
    assert run.state.balances[phantom].on_hand == 12
    assert (
        run.engine.available_at(
            spec.start.replace(minute=25),
            gtin="09876543210987",
            location_id="BIN-B-03",
            lot_id="LOT-9001",
        )
        == 6
    )

    cases = run.case_repository.list_cases(spec.run_id)
    assert len(cases) == 2
    assert all(not case.provisional_basis for case in cases)
    assert all(case.canonical_state_revision is not None for case in cases)
    evidence = [card for case in cases for card in run.case_repository.list_evidence(case.case_id)]
    assert len(evidence) >= 4
    assert sum(1 for card in evidence if card.state_basis == "canonical") >= 2
    assert all(card.state_hash_version == "twin.v2" for card in evidence)

    gaps = list(run.state.gaps.values())
    assert len(gaps) == 1
    assert gaps[0].closed_at is not None
    assert gaps[0].source_id == "wms.receiving"

    versions = [
        window.feature_version
        for window in run.state.feature_windows.values()
        if window.entity_key == "09876543210987|DOCK-1"
        and format_utc(window.window_start) == "2026-02-02T08:00:00Z"
    ]
    assert max(versions) > 1


def test_phase2_replay_is_deterministic_and_recovery_is_idempotent() -> None:
    spec = _spec()
    stream = generate_phase2(spec)
    first = run_in_memory(spec)
    second = run_in_memory(spec)
    assert first.summary.state_hash == second.summary.state_hash
    assert first.summary.action_log_hash == second.summary.action_log_hash

    # Use the same simulator clock semantics for a restart.
    from immune.adapters.clock.system import SimulatorClock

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
    resumed = runner.run(stream)
    assert resumed.state_hash == first.summary.state_hash
    assert resumed.action_log_hash == first.summary.action_log_hash
    assert resumed.last_event_offset == first.summary.last_event_offset


def test_arrival_permutation_converges_to_the_same_canonical_state() -> None:
    spec = _spec()
    stream = generate_phase2(spec)
    events = list(stream.events)
    normal_index = next(
        index
        for index, timed in enumerate(events)
        if timed.event.type.value == "receipt"
        and getattr(timed.event, "gtin", None) == "09876543210987"
    )
    phantom_index = next(
        index
        for index, timed in enumerate(events)
        if timed.event.type.value == "receipt"
        and getattr(timed.event, "gtin", None) == "01234567890123"
    )
    events[normal_index] = replace(
        events[normal_index], arrival_at=events[phantom_index].arrival_at
    )
    events[phantom_index] = replace(
        events[phantom_index], arrival_at=stream.events[normal_index].arrival_at
    )
    permuted = replace(stream, events=tuple(sorted(events, key=lambda row: row.arrival_at)))

    from immune.adapters.clock.system import SimulatorClock
    from immune.adapters.in_memory.event_log import InMemoryEventLog
    from immune.adapters.in_memory.repositories import (
        InMemoryCaseRepository,
        InMemoryTwinRuntimeRepository,
    )
    from immune.application.phase2_policy import load_policy

    policy, sources = load_policy()
    clock = SimulatorClock(spec.start)
    log = InMemoryEventLog(clock)
    cases = InMemoryCaseRepository()
    runtime = InMemoryTwinRuntimeRepository()
    runner = EventTimeRunner(
        run_id=spec.run_id,
        scenario=spec.name,
        seed=spec.seed,
        source=log,
        sink=log,
        case_repository=cases,
        runtime_repository=runtime,
        clock=clock,
        policy=policy,
        source_registry=sources,
    )
    shifted = runner.run(permuted)
    baseline = run_in_memory(spec)
    assert shifted.state_hash == baseline.summary.state_hash
    assert runner.engine.replay_canonical_hash() == shifted.state_hash


def test_no_phantom_alarm_while_source_is_in_data_gap() -> None:
    spec = _spec()
    run = run_in_memory(spec)
    # The second phantom receipt is due during the outage. Its case must be finalized after
    # the source resumes, not raised while the source is DATA_GAP.
    cases = run.case_repository.list_cases(spec.run_id)
    assert len(cases) == 2
    for case in cases:
        assert case.status == "OPEN"
        assert case.finalized_at is not None
    obligations = [
        obligation
        for obligation in run.state.obligations.values()
        if obligation.kind.value == "putaway"
    ]
    assert any(obligation.status is ObligationStatus.OPEN for obligation in obligations)
    assert all(not (case.provisional_basis and case.status == "OPEN") for case in cases)

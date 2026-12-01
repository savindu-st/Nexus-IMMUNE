from __future__ import annotations

from dataclasses import replace

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.demo import divergence_rows, run_in_memory
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import (
    InMemoryCaseRepository,
    InMemoryStateRepository,
)
from immune.adapters.simulator.scenario import ScenarioSpec, generate
from immune.application.scenario import ScenarioRunner, action_log_digest

pytestmark = pytest.mark.unit


def _short_spec() -> ScenarioSpec:
    return replace(ScenarioSpec.from_path(), horizon_hours=4)


def test_phantom_receipt_scenario_runs_end_to_end() -> None:
    spec = _short_spec()
    run = run_in_memory(spec)

    assert run.summary.cases_opened == 1
    assert run.summary.evidence_cards == 1
    assert run.summary.shadow_actions == 1
    assert run.summary.events_ingested > 0
    assert run.summary.last_event_offset == run.summary.events_ingested

    cases = run.case_repository.list_cases(spec.run_id)
    assert len(cases) == 1
    case = cases[0]
    assert case.provisional_basis is True
    assert case.primary_archetype == "phantom_receipt"
    evidence = run.case_repository.list_evidence(case.case_id)
    assert len(evidence) == 1
    assert evidence[0].reason_code.value == "phantom_receipt"
    assert evidence[0].state_hash == evidence[0].state_hash.lower()
    assert evidence[0].qty == 12

    rows = divergence_rows(spec, run.state, run.stream)
    phantom = next(row for row in rows if row["kind"] == "phantom_receipt")
    normal = next(row for row in rows if row["kind"] == "normal_putaway")
    assert phantom["observed_qty"] == "12.000"
    assert phantom["physical_qty"] == "0.000"
    assert phantom["divergent"] is True
    assert normal["divergent"] is False


def test_two_runs_produce_the_same_action_log_hash() -> None:
    spec = _short_spec()
    first = run_in_memory(spec)
    second = run_in_memory(spec)
    assert first.summary.action_log_hash == second.summary.action_log_hash
    assert first.summary.state_hash == second.summary.state_hash


def test_restart_resumes_from_snapshot_and_cursor() -> None:
    spec = _short_spec()
    stream = generate(spec)
    clock = FixedClock(spec.start)
    event_log = InMemoryEventLog(clock)
    state_repository = InMemoryStateRepository()
    case_repository = InMemoryCaseRepository()

    def runner() -> ScenarioRunner:
        return ScenarioRunner(
            run_id=spec.run_id,
            scenario=spec.name,
            seed=spec.seed,
            source=event_log,
            sink=event_log,
            state_repository=state_repository,
            case_repository=case_repository,
            clock=clock,
        )

    first = runner()
    first.ingest(stream.events)
    processed = 0
    for _ in range(20):
        outcomes = runner().process_pending(batch_size=40, max_batches=1)
        if not outcomes:
            break
        processed += len(outcomes)

    final = runner()
    assert final.restore_projection().state.last_event_offset == event_log.head(spec.run_id)
    assert state_repository.load_cursor("phase1-worker", spec.run_id) == event_log.head(spec.run_id)
    snapshot = state_repository.load_snapshot("twin_state", spec.run_id)
    assert snapshot is not None
    assert snapshot.last_event_offset == event_log.head(spec.run_id)

    one_shot = run_in_memory(spec)
    assert processed == event_log.head(spec.run_id)
    assert action_log_digest(case_repository, spec.run_id) == one_shot.summary.action_log_hash


def test_snapshot_ahead_of_cursor_is_not_reapplied() -> None:
    spec = _short_spec()
    stream = generate(spec)
    clock = FixedClock(spec.start)
    event_log = InMemoryEventLog(clock)
    case_repository = InMemoryCaseRepository()
    source_state = InMemoryStateRepository()
    runner = ScenarioRunner(
        run_id=spec.run_id,
        scenario=spec.name,
        seed=spec.seed,
        source=event_log,
        sink=event_log,
        state_repository=source_state,
        case_repository=case_repository,
        clock=clock,
    )
    runner.ingest(stream.events)
    runner.process_pending()

    # Simulate a crash after the snapshot commit but before the cursor commit: the new
    # store has the snapshot and a cursor of 0.
    recovered = InMemoryStateRepository()
    snapshot = source_state.load_snapshot("twin_state", spec.run_id)
    assert snapshot is not None
    recovered.save_snapshot(snapshot)
    assert recovered.load_cursor("phase1-worker", spec.run_id) == 0

    resumed = ScenarioRunner(
        run_id=spec.run_id,
        scenario=spec.name,
        seed=spec.seed,
        source=event_log,
        sink=event_log,
        state_repository=recovered,
        case_repository=case_repository,
        clock=clock,
    )
    assert resumed.process_pending() == ()
    assert resumed.restore_projection().state.last_event_offset == event_log.head(spec.run_id)
    assert (
        action_log_digest(case_repository, spec.run_id)
        == runner.summary(
            events_ingested=event_log.head(spec.run_id), events_duplicate=0, outcomes=()
        ).action_log_hash
    )

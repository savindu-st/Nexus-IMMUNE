from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.demo_runtime import JsonScenarioStateStore, RunRewriter
from immune.application.scenario_player import (
    InMemoryScenarioStateStore,
    PlayerStatus,
    ScenarioControlService,
    ScenarioEvent,
    ScenarioPlayer,
)
from immune.domain.events import parse_event

pytestmark = pytest.mark.demo


def _events(count: int = 5) -> list[ScenarioEvent]:
    rows = []
    for index in range(count):
        payload = {
            "event_id": str(uuid4()),
            "run_id": "demo-run",
            "type": "tick",
            "event_class": "clock",
            "occurred_at": "2026-05-04T00:00:00Z",
            "source_id": "clock",
            "source_seq": index,
            "schema_version": 1,
            "supersedes_event_id": None,
        }
        rows.append(
            ScenarioEvent(
                event=parse_event(payload),
                arrival_at=datetime(2026, 5, 4, tzinfo=UTC),
                simulated_offset_seconds=float(index * 10),
            )
        )
    return rows


class _Submitter:
    def __init__(self) -> None:
        self.events = []

    def submit(self, event) -> bool:
        self.events.append(event)
        return True


class _Source:
    def __init__(self, events: list[ScenarioEvent]) -> None:
        self._events = events

    def events(self, scenario_id: str):
        return tuple(self._events)


def test_player_releases_in_simulated_order_and_completes() -> None:
    clock = FixedClock()
    store = InMemoryScenarioStateStore()
    control = ScenarioControlService(store=store, clock=clock)
    control.start("demo", run_id="demo-run", speed=1.0)
    submitter = _Submitter()
    player = ScenarioPlayer(
        store=store,
        submitter=submitter,
        clock=clock,
        events_source=_Source(_events(5)),
        max_batch=10,
    )
    state = player.advance("demo", wall_seconds=25)
    assert state.offset == 3
    assert [event.source_seq for event in submitter.events] == [0, 1, 2]
    clock.advance(timedelta(seconds=30))
    state = player.advance("demo")
    assert state.status is PlayerStatus.COMPLETED
    assert state.offset == 5


def test_pause_preserves_elapsed_and_resume_continues() -> None:
    clock = FixedClock()
    store = InMemoryScenarioStateStore()
    control = ScenarioControlService(store=store, clock=clock)
    control.start("demo", run_id="demo-run", speed=1.0)
    submitter = _Submitter()
    player = ScenarioPlayer(
        store=store,
        submitter=submitter,
        clock=clock,
        events_source=_Source(_events(5)),
        max_batch=10,
    )
    player.advance("demo", wall_seconds=10)
    paused = control.pause("demo")
    assert paused.status is PlayerStatus.PAUSED
    assert paused.offset == 2
    assert player.advance("demo", wall_seconds=100).offset == 2
    resumed = control.resume("demo")
    assert resumed.status is PlayerStatus.RUNNING
    assert player.advance("demo", wall_seconds=20).offset == 4


def test_reset_starts_a_new_run_without_touching_events() -> None:
    clock = FixedClock()
    store = InMemoryScenarioStateStore()
    control = ScenarioControlService(store=store, clock=clock)
    state = control.start("demo", run_id="demo-run", speed=1.0)
    assert state.offset == 0
    reset = control.reset("demo", run_id="demo-run-r2", speed=2.0)
    assert reset.run_id == "demo-run-r2"
    assert reset.offset == 0
    assert reset.speed == 2.0


def test_file_state_store_is_atomic_and_lists(tmp_path: Path) -> None:
    clock = FixedClock()
    store = JsonScenarioStateStore(tmp_path)
    control = ScenarioControlService(store=store, clock=clock)
    control.start("demo", run_id="demo-run", speed=1.0)
    loaded = store.load("demo")
    assert loaded is not None and loaded.run_id == "demo-run"
    assert [state.scenario_id for state in store.list_states()] == ["demo"]
    raw = json.loads((tmp_path / "scenarios" / "demo.json").read_text())
    assert raw["status"] == "running"


def test_run_rewriter_is_deterministic() -> None:
    rewriter = RunRewriter()
    event = _events(1)[0].event
    first = rewriter(event, "new-run")
    second = RunRewriter()(event, "new-run")
    assert first.run_id == second.run_id == "new-run"
    assert first.event_id == second.event_id
    assert first.event_id != event.event_id

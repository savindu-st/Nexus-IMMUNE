"""Deterministic demo scenario player (Phase 8, ADR-0036).

The player is a pure application service: it receives an ordered list of canonical events with
their simulated arrival times and submits them through an injected ``EventSubmitter``. The
wall-clock speed only decides when an event is released; it never enters an event, a hash or
the action log. ``elapsed_seconds`` is the simulated time already released and is persisted so
a restart resumes after ``last_offset``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol

from immune.application.ports import AuditRepository, Clock, EventSubmitter
from immune.domain.events import EventPayload
from immune.domain.triage import AuditEventType
from immune.observability.metrics import SCENARIO_OFFSET, SCENARIO_STATUS


class PlayerStatus(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ScenarioEvent:
    event: EventPayload
    arrival_at: datetime
    simulated_offset_seconds: float

    def __post_init__(self) -> None:
        if self.simulated_offset_seconds < 0:
            raise ValueError("simulated offset must be non-negative")


@dataclass(frozen=True, slots=True)
class ScenarioState:
    scenario_id: str
    run_id: str
    status: PlayerStatus
    offset: int
    speed: float
    elapsed_seconds: float
    started_at: datetime | None
    updated_at: datetime
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "run_id": self.run_id,
            "status": self.status.value,
            "offset": self.offset,
            "speed": self.speed,
            "elapsed_seconds": round(self.elapsed_seconds, 6),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "updated_at": self.updated_at.isoformat(),
            "last_error": self.last_error,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ScenarioState:
        return cls(
            scenario_id=str(raw["scenario_id"]),
            run_id=str(raw["run_id"]),
            status=PlayerStatus(str(raw["status"])),
            offset=int(raw.get("offset", 0)),
            speed=float(raw.get("speed", 1.0)),
            elapsed_seconds=float(raw.get("elapsed_seconds", 0.0)),
            started_at=(
                datetime.fromisoformat(str(raw["started_at"])) if raw.get("started_at") else None
            ),
            updated_at=datetime.fromisoformat(str(raw["updated_at"])),
            last_error=str(raw["last_error"]) if raw.get("last_error") else None,
        )


class ScenarioStateStore(Protocol):
    def load(self, scenario_id: str) -> ScenarioState | None: ...

    def save(self, state: ScenarioState) -> None: ...

    def list_states(self) -> Sequence[ScenarioState]: ...


class InMemoryScenarioStateStore:
    """Test/demo helper; production uses the JSON file store."""

    def __init__(self) -> None:
        self._states: dict[str, ScenarioState] = {}

    def load(self, scenario_id: str) -> ScenarioState | None:
        return self._states.get(scenario_id)

    def save(self, state: ScenarioState) -> None:
        self._states[state.scenario_id] = state

    def list_states(self) -> Sequence[ScenarioState]:
        return tuple(self._states[key] for key in sorted(self._states))


class ScenarioEventsSource(Protocol):
    """Return the ordered events for a scenario and the base run id."""

    def events(self, scenario_id: str) -> Sequence[ScenarioEvent]: ...


def _audit(
    repository: AuditRepository | None,
    *,
    state: ScenarioState,
    event_type: AuditEventType,
    actor_role: str,
    at: datetime,
) -> None:
    if repository is None:
        return
    repository.append(
        run_id=state.run_id,
        event_type=event_type.value,
        actor_role=actor_role,
        payload={
            "scenario_id": state.scenario_id,
            "offset": state.offset,
            "speed": f"{state.speed:.6f}",
            "status": state.status.value,
        },
        occurred_at=at,
    )


class ScenarioControlService:
    """Start/pause/resume/reset with a persisted state file and an audit entry per mutation."""

    def __init__(
        self,
        *,
        store: ScenarioStateStore,
        clock: Clock,
        audit_repository: AuditRepository | None = None,
        default_speed: float = 1008.0,
    ) -> None:
        self._store = store
        self._clock = clock
        self._audit = audit_repository
        self._default_speed = default_speed

    def get(self, scenario_id: str) -> ScenarioState | None:
        return self._store.load(scenario_id)

    def list(self) -> Sequence[ScenarioState]:
        return self._store.list_states()

    def _write(self, state: ScenarioState, event_type: AuditEventType, role: str) -> ScenarioState:
        self._store.save(state)
        _audit(
            self._audit,
            state=state,
            event_type=event_type,
            actor_role=role,
            at=state.updated_at,
        )
        SCENARIO_OFFSET.set(float(state.offset))
        SCENARIO_STATUS.labels(state.status.value).set(1)
        return state

    def start(
        self,
        scenario_id: str,
        *,
        run_id: str,
        speed: float | None = None,
        actor_role: str = "admin",
    ) -> ScenarioState:
        if speed is not None and speed <= 0:
            raise ValueError("speed must be positive")
        now = self._clock.now()
        state = ScenarioState(
            scenario_id=scenario_id,
            run_id=run_id,
            status=PlayerStatus.RUNNING,
            offset=0,
            speed=speed if speed is not None else self._default_speed,
            elapsed_seconds=0.0,
            started_at=now,
            updated_at=now,
        )
        return self._write(state, AuditEventType.DEMO_SCENARIO_STARTED, actor_role)

    def pause(self, scenario_id: str, *, actor_role: str = "admin") -> ScenarioState:
        state = self._require(scenario_id)
        if state.status is PlayerStatus.PAUSED:
            return state
        if state.status is not PlayerStatus.RUNNING:
            raise ValueError("only a running scenario can be paused")
        paused = replace(state, status=PlayerStatus.PAUSED, updated_at=self._clock.now())
        return self._write(paused, AuditEventType.DEMO_SCENARIO_PAUSED, actor_role)

    def resume(self, scenario_id: str, *, actor_role: str = "admin") -> ScenarioState:
        state = self._require(scenario_id)
        if state.status is PlayerStatus.RUNNING:
            return state
        if state.status is PlayerStatus.COMPLETED:
            raise ValueError("a completed scenario must be reset to run again")
        if state.status is PlayerStatus.FAILED:
            raise ValueError("a failed scenario must be reset")
        resumed = replace(state, status=PlayerStatus.RUNNING, updated_at=self._clock.now())
        return self._write(resumed, AuditEventType.DEMO_SCENARIO_RESUMED, actor_role)

    def reset(
        self,
        scenario_id: str,
        *,
        run_id: str,
        speed: float | None = None,
        actor_role: str = "admin",
    ) -> ScenarioState:
        state = self._require(scenario_id)
        now = self._clock.now()
        reset = ScenarioState(
            scenario_id=scenario_id,
            run_id=run_id,
            status=PlayerStatus.RUNNING,
            offset=0,
            speed=speed if speed is not None else state.speed,
            elapsed_seconds=0.0,
            started_at=now,
            updated_at=now,
        )
        return self._write(reset, AuditEventType.DEMO_SCENARIO_RESET, actor_role)

    def _require(self, scenario_id: str) -> ScenarioState:
        state = self._store.load(scenario_id)
        if state is None:
            raise LookupError(f"scenario {scenario_id!r} has no run state")
        return state


class ScenarioPlayer:
    """Release events in simulated-time order and persist the next offset."""

    def __init__(
        self,
        *,
        store: ScenarioStateStore,
        submitter: EventSubmitter,
        clock: Clock,
        events_source: ScenarioEventsSource,
        audit_repository: AuditRepository | None = None,
        max_batch: int = 400,
        run_rewriter: Any | None = None,
    ) -> None:
        self._store = store
        self._submitter = submitter
        self._clock = clock
        self._source = events_source
        self._audit = audit_repository
        self._max_batch = max_batch
        self._run_rewriter = run_rewriter
        self._events_cache: dict[str, tuple[ScenarioEvent, ...]] = {}

    def _events(self, scenario_id: str) -> tuple[ScenarioEvent, ...]:
        cached = self._events_cache.get(scenario_id)
        if cached is None:
            cached = tuple(self._source.events(scenario_id))
            self._events_cache[scenario_id] = cached
        return cached

    def advance(self, scenario_id: str, *, wall_seconds: float | None = None) -> ScenarioState:
        state = self._store.load(scenario_id)
        if state is None:
            raise LookupError(f"scenario {scenario_id!r} has no run state")
        if state.status is not PlayerStatus.RUNNING:
            return state
        now = self._clock.now()
        elapsed = state.elapsed_seconds
        if wall_seconds is None and state.started_at is not None:
            wall_seconds = max(0.0, (now - state.updated_at).total_seconds())
        elapsed += max(0.0, wall_seconds or 0.0) * state.speed
        events = self._events(scenario_id)
        offset = state.offset
        submitted = 0
        error: str | None = None
        while offset < len(events) and submitted < self._max_batch:
            item = events[offset]
            if item.simulated_offset_seconds > elapsed:
                break
            event = item.event
            if self._run_rewriter is not None:
                event = self._run_rewriter(event, state.run_id)
            try:
                self._submitter.submit(event)
            except Exception as exc:  # the state records a safe code, never the payload
                error = type(exc).__name__
                break
            offset += 1
            submitted += 1
        status: PlayerStatus = state.status
        if error is not None:
            status = PlayerStatus.FAILED
        elif offset >= len(events):
            status = PlayerStatus.COMPLETED
            elapsed = max(elapsed, events[-1].simulated_offset_seconds if events else 0.0)
        updated = replace(
            state,
            status=status,
            offset=offset,
            elapsed_seconds=elapsed,
            updated_at=now,
            last_error=error,
        )
        # A pause/reset from the control API wins over this progress write.
        latest = self._store.load(scenario_id)
        if latest is not None and (
            latest.status is not PlayerStatus.RUNNING or latest.run_id != state.run_id
        ):
            return latest
        self._store.save(updated)
        SCENARIO_OFFSET.set(float(updated.offset))
        SCENARIO_STATUS.labels(updated.status.value).set(1)
        if status is PlayerStatus.COMPLETED:
            _audit(
                self._audit,
                state=updated,
                event_type=AuditEventType.DEMO_SCENARIO_COMPLETED,
                actor_role="simulator",
                at=now,
            )
        elif status is PlayerStatus.FAILED:
            _audit(
                self._audit,
                state=updated,
                event_type=AuditEventType.DEMO_SCENARIO_FAILED,
                actor_role="simulator",
                at=now,
            )
        return updated


__all__ = [
    "InMemoryScenarioStateStore",
    "PlayerStatus",
    "ScenarioControlService",
    "ScenarioEvent",
    "ScenarioEventsSource",
    "ScenarioPlayer",
    "ScenarioState",
    "ScenarioStateStore",
]

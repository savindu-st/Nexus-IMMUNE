"""Headless Phase 7 projection rebuild from the event log (REC5).

The rebuild replays the persisted event records through the event-time engine in canonical
order, rebuilds feature windows and compares the resulting state hash with the state hash
persisted by the original run. It never mutates the original run and never swaps a live
projection.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Engine

from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.db.twin import PostgresTwinRuntimeRepository
from immune.application.canonical import state_hash
from immune.application.event_time import EventTimeEngine
from immune.application.phase2_policy import load_policy
from immune.application.ports import EventRecord
from immune.domain.twin_v2 import TwinStateV2


@dataclass(frozen=True, slots=True)
class RebuildResult:
    run_id: str
    events: int
    expected_state_hash: str
    actual_state_hash: str
    equal: bool
    feature_windows: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "events": self.events,
            "expected_state_hash": self.expected_state_hash,
            "actual_state_hash": self.actual_state_hash,
            "equal": self.equal,
            "feature_windows": self.feature_windows,
        }


@dataclass(frozen=True, slots=True)
class EventReplayResult:
    """Outcome of replaying a dead-lettered event through a fresh engine."""

    run_id: str
    event_offset: int
    events_replayed: int
    payload_matched: bool
    state_hash: str
    state_revision: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "event_offset": self.event_offset,
            "events_replayed": self.events_replayed,
            "payload_matched": self.payload_matched,
            "state_hash": self.state_hash,
            "state_revision": self.state_revision,
        }


def replay_event_through_engine(
    engine: Engine,
    run_id: str,
    event_offset: int,
    expected_payload_sha256: bytes,
) -> EventReplayResult:
    """Replay the log up to one dead-letter offset and reprocess that event.

    The replay starts from an empty engine so it exercises the same canonical path as a
    rebuild and is read-only. A hash mismatch is returned as ``payload_matched=False`` and
    no event is replayed, so a changed payload can never be resolved as recovered.
    """
    if len(expected_payload_sha256) != 32:
        raise ValueError("expected_payload_sha256 must be 32 bytes")
    store = PostgresEventStore(engine)
    records: list[EventRecord] = []
    target = None
    for record in store.read_events(run_id, after_offset=0, limit=10_000_000):
        records.append(record)
        if record.offset == event_offset:
            target = record
            break
    if target is None:
        raise LookupError(f"event offset {event_offset} does not exist in {run_id}")
    if target.canonical_hash != expected_payload_sha256:
        return EventReplayResult(
            run_id=run_id,
            event_offset=event_offset,
            events_replayed=0,
            payload_matched=False,
            state_hash="",
            state_revision=0,
        )
    policy, sources = load_policy()
    replay = EventTimeEngine(run_id, policy=policy, source_registry=sources)
    for record in records:
        replay.process(record)
    return EventReplayResult(
        run_id=run_id,
        event_offset=event_offset,
        events_replayed=len(records),
        payload_matched=True,
        state_hash=state_hash(replay.state.canonical_dict()).hex(),
        state_revision=replay.state.state_revision,
    )


def rebuild_projection(engine: Engine, run_id: str) -> RebuildResult:
    store = PostgresEventStore(engine)
    records = list(store.read_events(run_id, after_offset=0, limit=10_000_000))
    if not records:
        raise ValueError(f"no events to rebuild for {run_id}")
    persisted = PostgresTwinRuntimeRepository(engine).load_run(run_id)
    if persisted is None:
        raise ValueError(f"no persisted projection for {run_id}")
    persisted_state = TwinStateV2.from_full_dict(dict(persisted))
    expected = state_hash(persisted_state.canonical_dict()).hex()
    policy, sources = load_policy()
    engine_replay = EventTimeEngine(run_id, policy=policy, source_registry=sources)
    for record in records:
        engine_replay.process(record)
    windows = engine_replay.build_feature_windows()
    actual = state_hash(engine_replay.state.canonical_dict()).hex()
    return RebuildResult(
        run_id=run_id,
        events=len(records),
        expected_state_hash=expected,
        actual_state_hash=actual,
        equal=expected == actual,
        feature_windows=len(windows),
    )


__all__ = [
    "EventReplayResult",
    "RebuildResult",
    "rebuild_projection",
    "replay_event_through_engine",
]

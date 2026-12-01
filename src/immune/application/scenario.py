"""Scenario execution, snapshot/cursor recovery and canonical action-log hashing.

This module is adapter-neutral: the simulator supplies producer events, the ingestion
service validates and appends them, and the runner folds them into the twin. Running the
same scenario twice must produce the same canonical action-log hash; a restart must resume
from the last committed snapshot plus cursor without changing that hash.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace

from immune.application.canonical import action_log_hash, canonical_json, state_hash
from immune.application.cases import CaseService
from immune.application.ingest import EventIngestionService
from immune.application.ports import (
    AppendResult,
    CaseRepository,
    Clock,
    EventSink,
    EventSource,
    RunMetrics,
    StateRepository,
    StateSnapshot,
)
from immune.application.processor import ProcessOutcome, TwinProcessor
from immune.domain.events import EventPayload
from immune.domain.twin import TwinPolicy, TwinProjection, TwinState

TWIN_STATE = "twin_state"
DEFAULT_CONSUMER_ID = "phase1-worker"


@dataclass(frozen=True, slots=True)
class RunSummary:
    run_id: str
    scenario: str
    seed: int
    events_ingested: int
    events_duplicate: int
    events_processed: int
    events_skipped: int
    cases_opened: int
    evidence_cards: int
    shadow_actions: int
    action_log_hash: str
    state_hash: str
    state_revision: int
    last_event_offset: int
    processing_latency_p95_ms: float


def _p95(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(0.95 * (len(ordered) - 1))))
    return round(ordered[index], 3)


def build_action_log(repository: CaseRepository, run_id: str) -> list[dict[str, object]]:
    """Canonical, finalized-order action log for the Phase 1 slice.

    Phase 1 has one writer and a fixed arrival order, so provisional records are included
    (the determinism note allows this for fixed-arrival replays). The hash excludes
    wall-clock fields through ``action_log_hash``.
    """
    records: list[dict[str, object]] = []
    for case in repository.list_cases(run_id, limit=100_000):
        records.append(dict(case.canonical_dict()))
        for evidence in repository.list_evidence(case.case_id, limit=10_000):
            records.append(evidence.canonical_dict())
        for shadow in repository.list_shadow_actions(case.case_id):
            records.append(shadow.canonical_dict())
    return records


def action_log_digest(repository: CaseRepository, run_id: str) -> str:
    return action_log_hash(build_action_log(repository, run_id)).hex()


class ScenarioRunner:
    """Runs one seeded scenario and owns the snapshot/cursor loop."""

    def __init__(
        self,
        *,
        run_id: str,
        scenario: str,
        seed: int,
        source: EventSource,
        sink: EventSink,
        state_repository: StateRepository,
        case_repository: CaseRepository,
        clock: Clock,
        policy: TwinPolicy | None = None,
        consumer_id: str = DEFAULT_CONSUMER_ID,
    ) -> None:
        self._run_id = run_id
        self._scenario = scenario
        self._seed = seed
        self._source = source
        self._state_repository = state_repository
        self._case_repository = case_repository
        self._clock = clock
        self._policy = policy or TwinPolicy()
        self._consumer_id = consumer_id
        self._ingestion = EventIngestionService(source, sink)

    @property
    def ingestion(self) -> EventIngestionService:
        return self._ingestion

    def ingest(
        self,
        events: Iterable[EventPayload],
        *,
        before_ingest: Callable[[EventPayload], None] | None = None,
    ) -> tuple[int, int]:
        accepted = 0
        duplicate = 0
        for event in events:
            if before_ingest is not None:
                before_ingest(event)
            result: AppendResult = self._ingestion.ingest(event)
            if result.duplicate:
                duplicate += 1
            else:
                accepted += 1
        return accepted, duplicate

    def restore_projection(self) -> TwinProjection:
        snapshot = self._state_repository.load_snapshot(TWIN_STATE, self._run_id)
        if snapshot is not None:
            loaded = TwinState.from_canonical_dict(json.loads(snapshot.state_bytes))
            state = replace(loaded, last_event_offset=snapshot.last_event_offset)
        else:
            state = TwinState(run_id=self._run_id)
        # A snapshot is committed before the cursor. If the process died in between, the
        # snapshot is ahead; if the cursor is ahead, replay from the snapshot to catch up.
        return TwinProjection(self._run_id, policy=self._policy, state=state)

    def process_pending(
        self, *, batch_size: int = 1000, max_batches: int | None = None
    ) -> tuple[ProcessOutcome, ...]:
        projection = self.restore_projection()
        processor = TwinProcessor(
            projection,
            CaseService(self._case_repository, self._clock, policy=self._policy),
            self._clock,
        )
        outcomes: list[ProcessOutcome] = []
        batches = 0
        while True:
            records = tuple(
                self._source.read_events(
                    self._run_id,
                    after_offset=processor.projection.state.last_event_offset,
                    limit=batch_size,
                )
            )
            if not records:
                break
            batch = processor.process_batch(records)
            outcomes.extend(batch)
            self._commit(processor.projection.state, list(batch))
            batches += 1
            if max_batches is not None and batches >= max_batches:
                break
        return tuple(outcomes)

    def run(
        self,
        events: Sequence[EventPayload],
        *,
        before_ingest: Callable[[EventPayload], None] | None = None,
    ) -> RunSummary:
        accepted, duplicate = self.ingest(events, before_ingest=before_ingest)
        outcomes = self.process_pending()
        return self.summary(
            events_ingested=accepted + duplicate,
            events_duplicate=duplicate,
            outcomes=outcomes,
        )

    def summary(
        self,
        *,
        events_ingested: int,
        events_duplicate: int,
        outcomes: Sequence[ProcessOutcome],
    ) -> RunSummary:
        projection = self.restore_projection()
        state = projection.state
        cases = self._case_repository.list_cases(self._run_id, limit=100_000)
        evidence_count = sum(
            len(self._case_repository.list_evidence(case.case_id, limit=10_000)) for case in cases
        )
        shadow_count = sum(
            len(self._case_repository.list_shadow_actions(case.case_id)) for case in cases
        )
        digest = action_log_hash(build_action_log(self._case_repository, self._run_id)).hex()
        return RunSummary(
            run_id=self._run_id,
            scenario=self._scenario,
            seed=self._seed,
            events_ingested=events_ingested,
            events_duplicate=events_duplicate,
            events_processed=state.state_revision,
            events_skipped=sum(1 for outcome in outcomes if not outcome.applied),
            cases_opened=len(cases),
            evidence_cards=evidence_count,
            shadow_actions=shadow_count,
            action_log_hash=digest,
            state_hash=state_hash(state.canonical_dict()).hex(),
            state_revision=state.state_revision,
            last_event_offset=state.last_event_offset,
            processing_latency_p95_ms=_p95([outcome.latency_ms for outcome in outcomes]),
        )

    def _commit(self, state: TwinState, outcomes: Sequence[ProcessOutcome]) -> None:
        payload = canonical_json(state.canonical_dict())
        self._state_repository.commit_batch(
            StateSnapshot(
                aggregate_type=TWIN_STATE,
                aggregate_key=self._run_id,
                version=state.state_revision,
                last_event_offset=state.last_event_offset,
                state_bytes=payload,
                state_hash=state_hash(state.canonical_dict()),
            ),
            consumer_id=self._consumer_id,
            run_id=self._run_id,
            last_offset=state.last_event_offset,
        )
        cases = self._case_repository.list_cases(self._run_id, limit=100_000)
        self._state_repository.save_run_metrics(
            RunMetrics(
                run_id=self._run_id,
                events_processed=state.state_revision,
                processing_latency_p95_ms=_p95([outcome.latency_ms for outcome in outcomes]),
                cases_open=sum(1 for case in cases if case.status == "OPEN"),
                cases_closed=sum(1 for case in cases if case.status.startswith("CLOSED")),
            )
        )

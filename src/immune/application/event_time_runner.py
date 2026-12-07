"""Phase 2 event-time scenario runner and recovery surface."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median
from time import perf_counter
from typing import Any

from immune.application.action_log import (
    finalized_action_log_digest,
)
from immune.application.canonical import state_hash
from immune.application.cases_v2 import Phase2CaseService
from immune.application.clock import ClockService
from immune.application.event_time import EventTimeEngine
from immune.application.ingest import EventIngestionService
from immune.application.phase2_policy import load_policy
from immune.application.ports import (
    CaseRepository,
    Clock,
    EventSink,
    EventSource,
    RunMetrics,
    TwinRuntimeRepository,
)
from immune.domain.time import format_utc
from immune.domain.twin_v2 import SourcePolicy, TwinPolicyV2, TwinStateV2

DEFAULT_PHASE2_CONSUMER = "phase2-worker"


@dataclass(frozen=True, slots=True)
class EventTimeRunSummary:
    run_id: str
    scenario: str
    seed: int
    events_ingested: int
    events_duplicate: int
    events_processed: int
    events_live_updated: int
    cases_opened: int
    evidence_cards: int
    shadow_actions: int
    corrections: int
    open_gaps: int
    promoted_cases: int
    superseded_cases: int
    action_log_hash: str
    state_hash: str
    state_hash_version: str
    state_revision: int
    live_revision: int
    tick_index: int
    global_watermark: str | None
    last_event_offset: int
    processing_latency_p95_ms: float
    finalization_lag_p50_ms: float
    finalization_lag_p95_ms: float


def _p95(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(0.95 * (len(ordered) - 1))))
    return round(ordered[index], 3)


class EventTimeRunner:
    def __init__(
        self,
        *,
        run_id: str,
        scenario: str,
        seed: int,
        source: EventSource,
        sink: EventSink,
        case_repository: CaseRepository,
        runtime_repository: TwinRuntimeRepository,
        clock: Clock,
        policy: TwinPolicyV2 | None = None,
        source_registry: dict[str, SourcePolicy] | None = None,
        consumer_id: str = DEFAULT_PHASE2_CONSUMER,
        commit_interval_ticks: int = 60,
        canonical_order: bool = False,
        triage_service: Any | None = None,
    ) -> None:
        if commit_interval_ticks < 0:
            raise ValueError("commit_interval_ticks must be non-negative")
        self._run_id = run_id
        self._scenario = scenario
        self._seed = seed
        self._source = source
        self._sink = sink
        self._case_repository = case_repository
        self._runtime = runtime_repository
        self._clock = clock
        if policy is None or source_registry is None:
            default_policy, default_sources = load_policy()
            policy = policy or default_policy
            source_registry = source_registry or default_sources
        self._policy = policy
        self._registry = source_registry
        self._consumer_id = consumer_id
        self._commit_interval_ticks = commit_interval_ticks
        self._triage_service = triage_service
        self._ingestion = EventIngestionService(source, sink)
        self._cases = Phase2CaseService(case_repository, clock, policy=policy)
        self._engine = EventTimeEngine(
            run_id,
            policy=policy,
            source_registry=source_registry,
            case_service=self._cases,
            canonical_order=canonical_order,
        )
        self._processed_offset = 0
        self._restored = False
        self._window_bucket = -1
        self._latencies_ms: list[float] = []
        self._last_metrics: RunMetrics | None = None

    @property
    def engine(self) -> EventTimeEngine:
        return self._engine

    def restore(self) -> None:
        if self._restored:
            return
        records = list(self._source.read_events(self._run_id, after_offset=0, limit=1_000_000))
        state_mapping = self._runtime.load_run(self._run_id)
        if state_mapping is not None:
            state = TwinStateV2.from_full_dict(dict(state_mapping))
            self._engine.restore(state)
            self._processed_offset = state.last_event_offset
            historical = [record for record in records if record.offset <= self._processed_offset]
            self._engine.preload(historical)
            self._engine.restore_pending(historical)
        else:
            self._processed_offset = 0
        self._restored = True

    def run(self, stream: Any) -> EventTimeRunSummary:
        self.restore()
        clock_service = ClockService(
            run_id=self._run_id,
            sink=self._sink,
            start=stream.spec.start,
            interval=timedelta(minutes=stream.spec.tick_minutes),
            last_index=self._engine.state.tick_index,
        )
        accepted = 0
        duplicate = 0
        for timed in stream.events:
            self._advance_simulator(timed.arrival_at)
            tick_results = clock_service.emit_until(timed.arrival_at)
            accepted += sum(1 for result in tick_results if not result.duplicate)
            duplicate += sum(1 for result in tick_results if result.duplicate)
            if tick_results:
                self._maybe_plan()
            result = self._ingestion.ingest(timed.event)
            if result.duplicate:
                duplicate += 1
            else:
                accepted += 1
            self._process_new_records()
        horizon = stream.spec.start + timedelta(hours=stream.spec.horizon_hours)
        self._advance_simulator(horizon)
        tick_results = clock_service.emit_until(horizon)
        accepted += sum(1 for result in tick_results if not result.duplicate)
        duplicate += sum(1 for result in tick_results if result.duplicate)
        self._process_new_records()
        if tick_results:
            self._maybe_plan()
        self._engine.build_feature_windows()
        self._refresh_case_windows()
        self._commit()
        return self.summary(events_ingested=accepted + duplicate, events_duplicate=duplicate)

    def _maybe_plan(self) -> None:
        if self._triage_service is None:
            return
        watermark = self._engine.state.global_watermark
        if watermark is None:
            return
        self._triage_service.plan_shift(
            self._run_id,
            at=self._clock.now(),
            watermark=watermark,
        )

    def _advance_simulator(self, at: datetime) -> None:
        advancer = getattr(self._clock, "advance_to", None)
        if advancer is not None:
            advancer(at)

    def _refresh_case_windows(self) -> None:
        at = self._engine.state.global_watermark
        if at is None:
            return
        for case in self._cases.list_cases(self._run_id):
            if case.status == "SUPERSEDED" or case.finalized_at is None:
                continue
            self._cases.refresh_windows(case, self._engine.state, at=at)

    def _process_new_records(self) -> None:
        while True:
            records = self._source.read_events(
                self._run_id, after_offset=self._processed_offset, limit=10_000
            )
            if not records:
                break
            for record in records:
                started = perf_counter()
                try:
                    self._engine.process(record)
                except Exception:
                    self._runtime.save_dead_letter(
                        run_id=self._run_id,
                        event_offset=record.offset,
                        reason_code="processing_error",
                        payload_sha256=record.canonical_hash,
                    )
                self._latencies_ms.append((perf_counter() - started) * 1000.0)
                self._processed_offset = max(self._processed_offset, record.offset)
            bucket = 0
            if self._commit_interval_ticks > 0:
                bucket = self._engine.state.tick_index // self._commit_interval_ticks
            if self._commit_interval_ticks > 0 and bucket > self._window_bucket:
                self._engine.build_feature_windows()
                self._window_bucket = bucket
                self._commit()
            if len(records) < 10_000:
                break

    def _commit(self) -> None:
        state = self._engine.state
        full = state.full_dict()
        state_hash_value = state_hash(state.canonical_dict())
        now = self._clock.now()
        cases = self._case_repository.list_cases(self._run_id, limit=100_000)
        open_cases = sum(
            1
            for case in cases
            if case.status in {"OPEN", "TRIAGED", "AWAITING_APPROVAL", "ACTIONED"}
        )
        closed_cases = sum(1 for case in cases if case.status.startswith("CLOSED"))
        lag_values = list(self._engine.finalization_lags_ms)
        watermark_age = (
            max(0.0, (now - state.global_watermark).total_seconds())
            if state.global_watermark is not None
            else 0.0
        )
        metrics = RunMetrics(
            run_id=self._run_id,
            events_processed=state.state_revision,
            processing_latency_p95_ms=_p95(self._latencies_ms),
            cases_open=open_cases,
            cases_closed=closed_cases,
            events_live_updated=state.live_revision,
            finalization_lag_p50_ms=round(median(lag_values), 3) if lag_values else 0.0,
            finalization_lag_p95_ms=_p95(lag_values),
            watermark_age_seconds=round(watermark_age, 3),
            correction_count=len(self._engine.corrections),
            replay_length=max(
                (correction.replay_length for correction in self._engine.corrections), default=0
            ),
            snapshot_age_seconds=0.0,
            notify_fallbacks=0,
            open_gaps=sum(1 for gap in state.gaps.values() if gap.closed_at is None),
            dead_letter_depth=self._runtime.dead_letter_depth(self._run_id),
            state_revision=state.state_revision,
            state_hash_version=state.state_hash_version,
        )
        self._runtime.save_run(
            run_id=self._run_id,
            consumer_id=self._consumer_id,
            last_offset=self._processed_offset,
            state=full,
            state_hash=state_hash_value,
            canonical_key=state.last_canonical_key,
            watermarks={
                "global": format_utc(state.global_watermark) if state.global_watermark else None,
                "tick_index": state.tick_index,
            },
            corrections=self._engine.corrections,
            feature_windows=list(state.feature_windows.values()),
            metrics=metrics,
        )
        self._last_metrics = metrics

    def summary(self, *, events_ingested: int, events_duplicate: int) -> EventTimeRunSummary:
        state = self._engine.state
        cases = self._case_repository.list_cases(self._run_id, limit=100_000)
        evidence_count = sum(
            len(self._case_repository.list_evidence(case.case_id, limit=10_000)) for case in cases
        )
        shadow_count = sum(
            len(self._case_repository.list_shadow_actions(case.case_id)) for case in cases
        )
        action_hash = finalized_action_log_digest(self._case_repository, self._run_id)
        return EventTimeRunSummary(
            run_id=self._run_id,
            scenario=self._scenario,
            seed=self._seed,
            events_ingested=events_ingested,
            events_duplicate=events_duplicate,
            events_processed=state.state_revision,
            events_live_updated=state.live_revision,
            cases_opened=len(cases),
            evidence_cards=evidence_count,
            shadow_actions=shadow_count,
            corrections=len(self._engine.corrections),
            open_gaps=sum(1 for gap in state.gaps.values() if gap.closed_at is None),
            promoted_cases=sum(
                1 for case in cases if not case.provisional_basis and case.status != "SUPERSEDED"
            ),
            superseded_cases=sum(1 for case in cases if case.status == "SUPERSEDED"),
            action_log_hash=action_hash,
            state_hash=state_hash(state.canonical_dict()).hex(),
            state_hash_version=state.state_hash_version,
            state_revision=state.state_revision,
            live_revision=state.live_revision,
            tick_index=state.tick_index,
            global_watermark=(
                format_utc(state.global_watermark) if state.global_watermark else None
            ),
            last_event_offset=self._processed_offset,
            processing_latency_p95_ms=(
                self._last_metrics.processing_latency_p95_ms
                if self._last_metrics is not None
                else _p95(self._latencies_ms)
            ),
            finalization_lag_p50_ms=(
                self._last_metrics.finalization_lag_p50_ms
                if self._last_metrics is not None
                else 0.0
            ),
            finalization_lag_p95_ms=(
                self._last_metrics.finalization_lag_p95_ms
                if self._last_metrics is not None
                else 0.0
            ),
        )


__all__ = ["EventTimeRunSummary", "EventTimeRunner"]

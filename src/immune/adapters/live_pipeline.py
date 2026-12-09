"""Live PostgreSQL worker pipeline for the turnkey demo (Phase 8, DEMO5).

The worker is intentionally thin: it restores the twin state from the read model, applies new
event-log records through the same ``EventTimeEngine`` used by evaluation, persists one state
snapshot, runs the innate detection family over the canonical event history and lets the
triage service plan the last completed shift. It never uses truth, never writes control
events and never changes the frozen event contract.

Innate detector results carry a rule score but no fitted probability. The demo runtime maps
the rule score to a probability in ``[0, 1]`` so the evidence card is complete. The Phase 7
calibrated evaluation remains the signed statistical evidence; this mapping is demo plumbing,
not a detector or calibration change.
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Any

from sqlalchemy import Engine

from immune.adapters.clock.system import SystemClock
from immune.adapters.db.detection import PostgresDetectionAlarmRepository
from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.db.repositories import PostgresCaseRepository
from immune.adapters.db.triage import PostgresAuditRepository, PostgresTriageRepository
from immune.adapters.db.twin import PostgresTwinRuntimeRepository
from immune.adapters.wms.task_context import JsonTaskContext
from immune.application.canonical import state_hash
from immune.application.case_lifecycle import CaseLifecycleService
from immune.application.detection import DetectionAlarmService
from immune.application.event_time import EventTimeEngine
from immune.application.phase2_policy import load_policy
from immune.application.ports import RunMetrics
from immune.application.triage import TriageService
from immune.application.triage_config import (
    load_control_policy,
    load_cost_policy,
    load_triage_policy,
    load_valuation_policy,
)
from immune.detectors.innate import detect_innate
from immune.domain.detection import DetectorResult
from immune.domain.twin_v2 import TwinStateV2
from immune.observability.metrics import (
    CONSUMER_LAG_SECONDS,
    DEAD_LETTER_DEPTH,
    FINALIZATION_LAG_P95_MS,
    OPEN_GAPS,
    PIPELINE_EVENTS_PROCESSED,
    PIPELINE_LATENCY_P95,
    TRIAGE_PLANS,
    WATERMARK_AGE_SECONDS,
)

CONSUMER_ID = "phase8-live-worker"
COMMIT_TICKS = 120


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(0.95 * (len(ordered) - 1))))
    return round(ordered[index], 3)


def _calibrate(results: tuple[DetectorResult, ...]) -> tuple[DetectorResult, ...]:
    calibrated = []
    for result in results:
        probability = min(1.0, max(0.0, float(result.score)))
        calibrated.append(result)
        if result.calibrated_probability is None:
            from decimal import Decimal

            calibrated[-1] = replace(
                result, calibrated_probability=Decimal(str(round(probability, 6)))
            )
    return tuple(calibrated)


class LivePipeline:
    def __init__(
        self,
        *,
        engine: Engine,
        run_id: str,
        task_context_path: str | None = None,
    ) -> None:
        self.engine = engine
        self.run_id = run_id
        policy, sources = load_policy()
        self._policy = policy
        self._sources = sources
        self._store = PostgresEventStore(engine)
        self._store.ensure_run(run_id, mode=os.getenv("IMMUNE_ENV", "demo"))
        self._cases = PostgresCaseRepository(engine)
        self._runtime = PostgresTwinRuntimeRepository(engine)
        self._alarms = PostgresDetectionAlarmRepository(engine)
        self._triage_repo = PostgresTriageRepository(engine)
        self._audit = PostgresAuditRepository(engine)
        self._clock = SystemClock()
        self._engine = EventTimeEngine(run_id, policy=policy, source_registry=sources)
        self._processed_offset = 0
        self._restored = False
        self._case_lifecycle = CaseLifecycleService(
            case_repository=self._cases,
            triage_repository=self._triage_repo,
            policy=load_triage_policy(),
            clock=self._clock,
        )
        self._detection = DetectionAlarmService(
            self._alarms,
            self._cases,
            self._clock,
            case_lifecycle=self._case_lifecycle,
        )
        self._task_context = (
            JsonTaskContext.from_path(Path(task_context_path)) if task_context_path else None
        )
        self._triage = TriageService(
            case_repository=self._cases,
            triage_repository=self._triage_repo,
            audit_repository=self._audit,
            event_sink=self._store,
            clock=self._clock,
            triage_policy=load_triage_policy(),
            cost_policy=load_cost_policy(),
            control_policy=load_control_policy(),
            valuation_policy=load_valuation_policy(),
        )
        self._last_metrics: RunMetrics | None = None

    @property
    def engine_state(self) -> TwinStateV2:
        return self._engine.state

    def _restore(self) -> None:
        if self._restored:
            return
        records = list(self._store.read_events(self.run_id, after_offset=0, limit=1_000_000))
        mapping = self._runtime.load_run(self.run_id)
        if mapping is not None:
            self._engine.restore(TwinStateV2.from_full_dict(dict(mapping)))
            self._processed_offset = int(self._engine.state.last_event_offset)
            historical = [record for record in records if record.offset <= self._processed_offset]
            self._engine.preload(historical)
            self._engine.restore_pending(historical)
        self._restored = True

    def poll(self) -> dict[str, Any]:
        """Process new records, persist state and run detection/triage."""
        self._restore()
        started = perf_counter()
        new_records = 0
        latencies: list[float] = []
        while True:
            records = self._store.read_events(
                self.run_id, after_offset=self._processed_offset, limit=5_000
            )
            if not records:
                break
            for record in records:
                tick = perf_counter()
                try:
                    self._engine.process(record)
                except Exception:
                    self._runtime.save_dead_letter(
                        run_id=self.run_id,
                        event_offset=record.offset,
                        reason_code="processing_error",
                        payload_sha256=record.canonical_hash,
                    )
                latencies.append((perf_counter() - tick) * 1000.0)
                self._processed_offset = max(self._processed_offset, record.offset)
                new_records += 1
            if len(records) < 5_000:
                break
        if new_records:
            self._engine.build_feature_windows()
        self._persist(latencies, new_records)
        detection_count = self._detect() if new_records else 0
        plan = None
        if new_records:
            plan = self._maybe_plan()
        elapsed = perf_counter() - started
        return {
            "run_id": self.run_id,
            "new_records": new_records,
            "last_offset": self._processed_offset,
            "detection_alarms": detection_count,
            "plan_id": str(plan.plan_id) if plan is not None else None,
            "elapsed_seconds": round(elapsed, 3),
        }

    def _persist(self, latencies: list[float], new_records: int) -> None:
        state = self._engine.state
        now = self._clock.now()
        cases = self._cases.list_cases(self.run_id, limit=100_000)
        metrics = RunMetrics(
            run_id=self.run_id,
            events_processed=state.state_revision,
            processing_latency_p95_ms=_p95(latencies),
            cases_open=sum(
                1 for case in cases if case.status in {"OPEN", "TRIAGED", "AWAITING_APPROVAL"}
            ),
            cases_closed=sum(1 for case in cases if case.status.startswith("CLOSED")),
            events_live_updated=state.live_revision,
            finalization_lag_p95_ms=_p95(latencies),
            watermark_age_seconds=(
                max(0.0, (now - state.global_watermark).total_seconds())
                if state.global_watermark is not None
                else 0.0
            ),
            correction_count=len(self._engine.corrections),
            replay_length=max(
                (correction.replay_length for correction in self._engine.corrections), default=0
            ),
            open_gaps=sum(1 for gap in state.gaps.values() if gap.closed_at is None),
            dead_letter_depth=self._runtime.dead_letter_depth(self.run_id),
            state_revision=state.state_revision,
            state_hash_version=state.state_hash_version,
        )
        self._runtime.save_run(
            run_id=self.run_id,
            consumer_id=CONSUMER_ID,
            last_offset=self._processed_offset,
            state=state.full_dict(),
            state_hash=state_hash(state.canonical_dict()),
            canonical_key=state.last_canonical_key,
            watermarks={
                "global": state.global_watermark.isoformat() if state.global_watermark else None,
                "tick_index": state.tick_index,
            },
            corrections=self._engine.corrections,
            feature_windows=list(state.feature_windows.values()),
            metrics=metrics,
        )
        self._last_metrics = metrics
        if new_records:
            PIPELINE_EVENTS_PROCESSED.inc(new_records)
        PIPELINE_LATENCY_P95.set(metrics.processing_latency_p95_ms)
        WATERMARK_AGE_SECONDS.labels(self.run_id).set(metrics.watermark_age_seconds)
        FINALIZATION_LAG_P95_MS.labels(self.run_id).set(metrics.finalization_lag_p95_ms)
        OPEN_GAPS.labels(self.run_id).set(float(metrics.open_gaps))
        DEAD_LETTER_DEPTH.labels(self.run_id).set(float(metrics.dead_letter_depth))
        if state.global_watermark is not None:
            age = max(0.0, (now - state.global_watermark).total_seconds())
            CONSUMER_LAG_SECONDS.labels("phase8-live-worker").set(age)

    def _detect(self) -> int:
        events = tuple(
            record.event
            for record in self._store.read_events(self.run_id, after_offset=0, limit=1_000_000)
        )
        state = self._engine.state
        results = detect_innate(
            state=state,
            events=events,
            state_hash=state_hash(state.canonical_dict()).hex(),
            task_context=self._task_context,
            known_locations=tuple(sorted(state.locations.keys())),
            evaluation_at=state.global_watermark,
        )
        count = 0
        for result in _calibrate(results):
            alarm = self._detection.record(
                run_id=self.run_id,
                result=result,
                raised_at=result.evidence_window_end,
            )
            if alarm is not None:
                count += 1
        return count

    def _maybe_plan(self) -> Any | None:
        watermark = self._engine.state.global_watermark
        if watermark is None:
            return None
        try:
            plan = self._triage.plan_shift(self.run_id, at=watermark, watermark=watermark)
        except ValueError:
            return None
        if plan is not None:
            TRIAGE_PLANS.labels("emitted" if plan.revision == 1 else "revised").inc()
        return plan


def run_live_worker(
    *,
    database_url: str,
    run_ids: list[str],
    stop_event: Any,
    interval_seconds: float = 2.0,
    once: bool = False,
    logger: Any | None = None,
) -> None:
    engine = create_database_engine(database_url)
    pipelines = [
        LivePipeline(
            engine=engine,
            run_id=run_id,
            task_context_path=os.getenv("IMMUNE_TASK_CONTEXT_FILE"),
        )
        for run_id in run_ids
    ]
    try:
        while not stop_event.is_set():
            for pipeline in pipelines:
                try:
                    summary = pipeline.poll()
                    if logger is not None:
                        logger.info("live_pipeline_poll", extra=summary)
                except Exception:
                    if logger is not None:
                        logger.exception(
                            "live_pipeline_poll_failed",
                            extra={"run_id": pipeline.run_id},
                        )
            if once:
                break
            stop_event.wait(interval_seconds)
    finally:
        engine.dispose()


__all__ = ["LivePipeline", "run_live_worker"]

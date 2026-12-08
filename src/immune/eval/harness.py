"""Headless evaluation harness (Phase 3, HARN1/HARN6).

Runs the Phase 2 event-time engine over a cached dataset with in-memory adapters by
default. The PostgreSQL path exists for adapter equivalence and truth-store tests; it never
touches the live API and never writes production metrics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from immune.adapters.clock.system import SimulatorClock
from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.db.repositories import PostgresCaseRepository
from immune.adapters.db.twin import PostgresTwinRuntimeRepository
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import (
    InMemoryCaseRepository,
    InMemoryTwinRuntimeRepository,
)
from immune.application.event_time_runner import EventTimeRunner, EventTimeRunSummary
from immune.application.phase2_policy import load_policy
from immune.application.ports import CaseRepository, TwinRuntimeRepository
from immune.domain.evaluation import BudgetPolicy, EvaluationCase, TolerancePolicy
from immune.domain.events import EventPayload
from immune.domain.twin_v2 import TwinStateV2
from immune.eval.baseline import EqualBudgetComparison, equal_budget
from immune.eval.cases import extract_cases
from immune.eval.dataset import DatasetBundle
from immune.eval.metrics import (
    EvaluationMetrics,
    cluster_intervals,
    compute_evaluation_metrics,
)
from immune.eval.splits import (
    HoldoutSealedError,
    assert_evaluable,
    detection_holdout_opened,
    log_access,
)


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    dataset: DatasetBundle
    summary: EventTimeRunSummary
    cases: tuple[EvaluationCase, ...]
    metrics: EvaluationMetrics
    baseline: EqualBudgetComparison
    cluster: dict[str, dict[str, float]]
    feature_windows: tuple[Any, ...]
    storage: str
    state: TwinStateV2
    events: tuple[EventPayload, ...]


def _guard(
    dataset: DatasetBundle,
    *,
    allow_holdout: bool = False,
    holdout_protocol_hash: str | None = None,
) -> None:
    if allow_holdout and dataset.scenario.split == "detection_holdout":
        if not detection_holdout_opened(dataset.directory, protocol_hash=holdout_protocol_hash):
            log_access(
                dataset.directory,
                action="evaluation_refused",
                actor_role="eval_runner",
                split=dataset.scenario.split,
            )
            raise HoldoutSealedError(
                "the detection holdout unseal record is missing or does not match"
            )
        return
    try:
        assert_evaluable(dataset.scenario.split)
    except HoldoutSealedError:
        log_access(
            dataset.directory,
            action="evaluation_refused",
            actor_role="eval_runner",
            split=dataset.scenario.split,
        )
        raise


def _build_runner(
    dataset: DatasetBundle,
    case_repository: CaseRepository,
    runtime_repository: TwinRuntimeRepository,
    *,
    source: Any,
    sink: Any,
    clock: SimulatorClock,
) -> EventTimeRunner:
    policy, sources = load_policy()
    return EventTimeRunner(
        run_id=dataset.scenario.run_id,
        scenario=dataset.scenario.name,
        seed=dataset.scenario.seed,
        source=source,
        sink=sink,
        case_repository=case_repository,
        runtime_repository=runtime_repository,
        clock=clock,
        policy=policy,
        source_registry=sources,
        commit_interval_ticks=0,
        canonical_order=True,
    )


def run_in_memory(
    dataset: DatasetBundle,
    *,
    tolerances: TolerancePolicy,
    budget: BudgetPolicy,
    bootstrap_seed: int = 7,
    bootstrap_resamples: int = 1000,
    allow_holdout: bool = False,
    holdout_protocol_hash: str | None = None,
) -> EvaluationResult:
    _guard(dataset, allow_holdout=allow_holdout, holdout_protocol_hash=holdout_protocol_hash)
    clock = SimulatorClock(dataset.scenario.start)
    event_log = InMemoryEventLog(clock)
    cases = InMemoryCaseRepository()
    runtime = InMemoryTwinRuntimeRepository()
    runner = _build_runner(
        dataset,
        cases,
        runtime,
        source=event_log,
        sink=event_log,
        clock=clock,
    )
    summary = runner.run(dataset.stream)
    result = _analyze(
        dataset,
        summary,
        cases,
        tolerances=tolerances,
        budget=budget,
        bootstrap_seed=bootstrap_seed,
        bootstrap_resamples=bootstrap_resamples,
        feature_windows=tuple(runner.engine.state.feature_windows.values()),
        storage="memory",
        state=runner.engine.state,
        events=tuple(record.event for record in runner.engine.records),
    )
    return result


def run_postgres(
    dataset: DatasetBundle,
    *,
    database_url: str,
    tolerances: TolerancePolicy,
    budget: BudgetPolicy,
    bootstrap_seed: int = 7,
    bootstrap_resamples: int = 1000,
    allow_holdout: bool = False,
    holdout_protocol_hash: str | None = None,
) -> EvaluationResult:
    _guard(dataset, allow_holdout=allow_holdout, holdout_protocol_hash=holdout_protocol_hash)
    clock = SimulatorClock(dataset.scenario.start)
    engine = create_database_engine(database_url)
    event_log = PostgresEventStore(engine)
    event_log.ensure_run(dataset.scenario.run_id, mode="eval")
    cases = PostgresCaseRepository(engine)
    runtime = PostgresTwinRuntimeRepository(engine)
    runner = _build_runner(
        dataset,
        cases,
        runtime,
        source=event_log,
        sink=event_log,
        clock=clock,
    )
    summary = runner.run(dataset.stream)
    return _analyze(
        dataset,
        summary,
        cases,
        tolerances=tolerances,
        budget=budget,
        bootstrap_seed=bootstrap_seed,
        bootstrap_resamples=bootstrap_resamples,
        feature_windows=tuple(runner.engine.state.feature_windows.values()),
        storage="postgres",
        state=runner.engine.state,
        events=tuple(record.event for record in runner.engine.records),
    )


def _analyze(
    dataset: DatasetBundle,
    summary: EventTimeRunSummary,
    case_repository: CaseRepository,
    *,
    tolerances: TolerancePolicy,
    budget: BudgetPolicy,
    bootstrap_seed: int,
    bootstrap_resamples: int,
    feature_windows: tuple[Any, ...],
    storage: str,
    state: TwinStateV2,
    events: tuple[EventPayload, ...],
) -> EvaluationResult:
    cases = extract_cases(case_repository, dataset.scenario.run_id, dataset.zones)
    metrics = compute_evaluation_metrics(
        cases=cases,
        episodes=dataset.episodes,
        tolerances=tolerances,
        zones=dataset.zones,
        bootstrap_seed=bootstrap_seed,
        bootstrap_resamples=bootstrap_resamples,
    )
    baseline = equal_budget(
        scenario=dataset.scenario,
        episodes=dataset.episodes,
        cases=cases,
        matches=metrics.all_truth.table,
        budget=budget,
        seed=dataset.scenario.seed,
    )
    cluster = cluster_intervals(
        metrics,
        cases=cases,
        episodes=dataset.episodes,
        tolerances=tolerances,
        zones=dataset.zones,
        seed=bootstrap_seed,
        resamples=bootstrap_resamples,
    )
    return EvaluationResult(
        dataset=dataset,
        summary=summary,
        cases=cases,
        metrics=metrics,
        baseline=baseline,
        cluster=cluster,
        feature_windows=feature_windows,
        storage=storage,
        state=state,
        events=events,
    )


def compare_hashes(memory: EvaluationResult, postgres: EvaluationResult) -> dict[str, Any]:
    return {
        "memory_action_log": memory.summary.action_log_hash,
        "postgres_action_log": postgres.summary.action_log_hash,
        "memory_state": memory.summary.state_hash,
        "postgres_state": postgres.summary.state_hash,
        "action_log_equal": memory.summary.action_log_hash == postgres.summary.action_log_hash,
        "state_equal": memory.summary.state_hash == postgres.summary.state_hash,
        "metrics_equal": memory.metrics.to_dict() == postgres.metrics.to_dict(),
    }


__all__ = [
    "EvaluationResult",
    "compare_hashes",
    "run_in_memory",
    "run_postgres",
]

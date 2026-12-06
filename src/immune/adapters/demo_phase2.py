"""One-command Phase 2 demo: event-time twin, correction, source gap and promotion."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path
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
from immune.adapters.simulator.phase2 import (
    DEFAULT_PHASE2_SCENARIO,
    Phase2ScenarioSpec,
    Phase2Stream,
    generate_phase2,
)
from immune.application.event_time import EventTimeEngine
from immune.application.event_time_runner import EventTimeRunner, EventTimeRunSummary
from immune.application.phase2_policy import load_policy
from immune.application.ports import CaseRepository, TwinRuntimeRepository
from immune.domain.twin_v2 import TwinStateV2


@dataclass
class Phase2DemoRun:
    summary: EventTimeRunSummary
    stream: Phase2Stream
    state: TwinStateV2
    engine: EventTimeEngine
    event_log: object
    runtime_repository: TwinRuntimeRepository
    case_repository: CaseRepository


def run_in_memory(spec: Phase2ScenarioSpec) -> Phase2DemoRun:
    policy, sources = load_policy()
    clock = SimulatorClock(spec.start)
    event_log = InMemoryEventLog(clock)
    cases = InMemoryCaseRepository()
    runtime = InMemoryTwinRuntimeRepository()
    runner = EventTimeRunner(
        run_id=spec.run_id,
        scenario=spec.name,
        seed=spec.seed,
        source=event_log,
        sink=event_log,
        case_repository=cases,
        runtime_repository=runtime,
        clock=clock,
        policy=policy,
        source_registry=sources,
    )
    stream = generate_phase2(spec)
    summary = runner.run(stream)
    return Phase2DemoRun(
        summary=summary,
        stream=stream,
        state=runner.engine.state,
        engine=runner.engine,
        event_log=event_log,
        runtime_repository=runtime,
        case_repository=cases,
    )


def run_postgres(spec: Phase2ScenarioSpec, database_url: str) -> Phase2DemoRun:
    policy, sources = load_policy()
    clock = SimulatorClock(spec.start)
    engine = create_database_engine(database_url)
    event_log = PostgresEventStore(engine)
    event_log.ensure_run(spec.run_id, mode="demo")
    cases = PostgresCaseRepository(engine)
    runtime = PostgresTwinRuntimeRepository(engine)
    runner = EventTimeRunner(
        run_id=spec.run_id,
        scenario=spec.name,
        seed=spec.seed,
        source=event_log,
        sink=event_log,
        case_repository=cases,
        runtime_repository=runtime,
        clock=clock,
        policy=policy,
        source_registry=sources,
    )
    stream = generate_phase2(spec)
    summary = runner.run(stream)
    return Phase2DemoRun(
        summary=summary,
        stream=stream,
        state=runner.engine.state,
        engine=runner.engine,
        event_log=event_log,
        runtime_repository=runtime,
        case_repository=cases,
    )


def report(run: Phase2DemoRun) -> dict[str, Any]:
    state = run.state
    return {
        "summary": asdict(run.summary),
        "balances": [
            balance.canonical_dict()
            for balance in sorted(state.balances.values(), key=lambda row: row.key.as_string())
        ],
        "sources": [
            source.canonical_dict()
            for source in sorted(state.sources.values(), key=lambda row: row.source_id)
        ],
        "gaps": [
            gap.canonical_dict()
            for gap in sorted(state.gaps.values(), key=lambda row: str(row.gap_id))
        ],
        "corrections": [
            {
                **dict(correction.canonical_dict()),
            }
            for correction in run.runtime_repository.list_corrections(run.summary.run_id)
        ],
        "feature_windows": [
            window.canonical_dict()
            for window in run.runtime_repository.list_feature_windows(run.summary.run_id)
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the IMMUNE Phase 2 event-time scenario")
    parser.add_argument("--scenario", type=Path, default=DEFAULT_PHASE2_SCENARIO)
    parser.add_argument("--database-url", default=os.getenv("IMMUNE_DATABASE_URL") or None)
    parser.add_argument("--json", action="store_true", help="emit one JSON document")
    args = parser.parse_args(argv)
    base = Phase2ScenarioSpec.from_path(args.scenario)
    spec = base
    if args.database_url:
        # A demo rerun against the same database must use a fresh run id.
        suffix = os.getenv("IMMUNE_RUN_SUFFIX")
        if suffix:
            spec = replace(base, run_id=f"{base.run_id}-{suffix}")
    run = run_postgres(spec, args.database_url) if args.database_url else run_in_memory(spec)
    payload = report(run)
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        summary = payload["summary"]
        print(
            f"{summary['scenario']} run {summary['run_id']}: "
            f"{summary['events_ingested']} events, {summary['cases_opened']} case(s), "
            f"{summary['promoted_cases']} promoted, "
            f"{summary['corrections']} correction(s), {summary['open_gaps']} open gap(s)"
        )
        print(f"state_hash={summary['state_hash']}")
        print(f"action_log_hash={summary['action_log_hash']}")
        for correction in payload["corrections"]:
            print(
                f"  correction {correction['reason']}: "
                f"{correction['old_state_hash'][:12]}… -> {correction['new_state_hash'][:12]}…"
            )
        for gap in payload["gaps"]:
            status = "closed" if gap["closed_at"] else "open"
            print(f"  source gap {gap['source_id']} ({status}) at {gap['opened_at']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

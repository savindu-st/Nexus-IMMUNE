"""One-command Phase 1 demo: simulator -> gateway -> twin -> case/evidence -> shadow.

The default profile is in-memory and deterministic. Pass ``--database-url`` to run the same
scenario through PostgreSQL; the canonical action-log hash must match the in-memory run.
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from immune.adapters.clock.system import SimulatorClock, SystemClock
from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.event_store import PostgresEventStore
from immune.adapters.db.repositories import PostgresCaseRepository, PostgresStateRepository
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import (
    InMemoryCaseRepository,
    InMemoryStateRepository,
)
from immune.adapters.simulator.scenario import (
    DEFAULT_SCENARIO,
    ScenarioSpec,
    SimulatedStream,
    generate,
)
from immune.application.scenario import RunSummary, ScenarioRunner
from immune.domain.twin import StockKey, TwinPolicy, TwinState
from immune.observability.metrics import (
    CASES_OPENED,
    PIPELINE_EVENTS_PROCESSED,
    PIPELINE_LATENCY_P95,
    SHADOW_ACTIONS,
)

QUANTUM = Decimal("0.001")


@dataclass
class DemoRun:
    summary: RunSummary
    stream: SimulatedStream
    state: TwinState
    event_log: object
    state_repository: object
    case_repository: object


def _record_metrics(summary: RunSummary) -> None:
    PIPELINE_EVENTS_PROCESSED.inc(summary.events_processed)
    PIPELINE_LATENCY_P95.set(summary.processing_latency_p95_ms)
    CASES_OPENED.inc(summary.cases_opened)
    SHADOW_ACTIONS.inc(summary.shadow_actions)


def policy_from_spec(spec: ScenarioSpec) -> TwinPolicy:
    return TwinPolicy(
        putaway_due=timedelta(minutes=spec.putaway_due_minutes),
        quantity_tolerance_ratio=spec.quantity_tolerance_ratio,
        quantity_tolerance_units=spec.quantity_tolerance_units,
        source_max_idle=timedelta(minutes=spec.source_max_idle_minutes),
        policy_version=spec.policy_version,
    )


def run_in_memory(spec: ScenarioSpec) -> DemoRun:
    clock = SimulatorClock(spec.start)
    event_log = InMemoryEventLog(clock)
    state_repository = InMemoryStateRepository()
    case_repository = InMemoryCaseRepository()
    runner = ScenarioRunner(
        run_id=spec.run_id,
        scenario=spec.name,
        seed=spec.seed,
        source=event_log,
        sink=event_log,
        state_repository=state_repository,
        case_repository=case_repository,
        clock=clock,
        policy=policy_from_spec(spec),
    )
    stream = generate(spec)
    summary = runner.run(stream.events)
    _record_metrics(summary)
    return DemoRun(
        summary=summary,
        stream=stream,
        state=runner.restore_projection().state,
        event_log=event_log,
        state_repository=state_repository,
        case_repository=case_repository,
    )


def run_postgres(spec: ScenarioSpec, database_url: str) -> DemoRun:
    engine = create_database_engine(database_url)
    clock = SystemClock()
    event_log = PostgresEventStore(engine)
    state_repository = PostgresStateRepository(engine)
    case_repository = PostgresCaseRepository(engine)
    runner = ScenarioRunner(
        run_id=spec.run_id,
        scenario=spec.name,
        seed=spec.seed,
        source=event_log,
        sink=event_log,
        state_repository=state_repository,
        case_repository=case_repository,
        clock=clock,
        policy=policy_from_spec(spec),
    )
    stream = generate(spec)
    summary = runner.run(stream.events)
    _record_metrics(summary)
    return DemoRun(
        summary=summary,
        stream=stream,
        state=runner.restore_projection().state,
        event_log=event_log,
        state_repository=state_repository,
        case_repository=case_repository,
    )


def divergence_rows(
    spec: ScenarioSpec, state: TwinState, stream: SimulatedStream
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in spec.items:
        observed = state.balances.get(StockKey(spec.run_id, item.gtin, item.dock, item.lot_id))
        observed_qty = observed.on_hand if observed else Decimal("0.000")
        physical_qty = stream.physical.balances.get(
            (item.gtin, item.dock, item.lot_id), Decimal("0.000")
        )
        rows.append(
            {
                "kind": item.kind,
                "gtin": item.gtin,
                "lot_id": item.lot_id,
                "location_id": item.dock,
                "observed_qty": f"{observed_qty.quantize(QUANTUM):.3f}",
                "physical_qty": f"{physical_qty.quantize(QUANTUM):.3f}",
                "divergent": observed_qty != physical_qty,
            }
        )
    rows.sort(key=lambda row: (row["gtin"], row["location_id"]))
    return rows


def report(run: DemoRun) -> dict[str, Any]:
    return {
        "summary": asdict(run.summary),
        "divergence": divergence_rows(run.stream.spec, run.state, run.stream),
        "physical": list(run.stream.physical_snapshot()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the IMMUNE Phase 1 vertical slice")
    parser.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO)
    parser.add_argument("--database-url", default=os.getenv("IMMUNE_DATABASE_URL") or None)
    parser.add_argument("--json", action="store_true", help="emit one JSON document")
    args = parser.parse_args(argv)
    spec = ScenarioSpec.from_path(args.scenario)
    run = run_postgres(spec, args.database_url) if args.database_url else run_in_memory(spec)
    payload = report(run)
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        summary = payload["summary"]
        print(
            f"{summary['scenario']} run {summary['run_id']}: "
            f"{summary['events_ingested']} events, {summary['cases_opened']} case(s), "
            f"{summary['evidence_cards']} evidence card(s), "
            f"{summary['shadow_actions']} shadow action(s)"
        )
        print(f"action_log_hash={summary['action_log_hash']}")
        for row in payload["divergence"]:
            marker = "DIVERGENT" if row["divergent"] else "ok"
            print(
                f"  {marker}: {row['kind']} {row['gtin']} at {row['location_id']} "
                f"observed={row['observed_qty']} physical={row['physical_qty']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

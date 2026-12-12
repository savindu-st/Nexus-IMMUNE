"""Committed performance profiling recipe for the evaluation harness (C1).

Runs the deterministic in-memory workload at one or more horizons, records wall time,
event/tick counts, peak traced memory, the top cumulative functions and the scaling ratio
between runs. It never touches PostgreSQL, the API or truth beyond the dataset already on
disk. Results contain no payloads or identifiers.

Examples::

    uv run python scripts/profile_eval.py --days 7 --days 14
    uv run python scripts/profile_eval.py \
        --scenario configs/scenarios/eval_reference_120d.yaml --out artifacts/profiles/c1.json
"""

from __future__ import annotations

import argparse
import cProfile
import itertools
import json
import pstats
import resource
import time
import tracemalloc
from dataclasses import replace
from pathlib import Path
from typing import Any

from immune.eval.config import (
    load_budget,
    load_noise,
    load_scenario,
    load_splits,
    load_tolerances,
)
from immune.eval.dataset import DatasetBundle, generate_dataset
from immune.eval.harness import EvaluationResult, run_in_memory


def _top_functions(profile: cProfile.Profile, limit: int) -> list[dict[str, Any]]:
    stats = pstats.Stats(profile)
    rows: list[dict[str, Any]] = []
    ordered = sorted(stats.stats.items(), key=lambda item: item[1][3], reverse=True)
    for key, values in ordered[:limit]:
        cc, nc, tt, ct, _callers = values
        rows.append(
            {
                "function": f"{key[2]}:{key[0]}:{key[1]}",
                "calls": int(nc),
                "primitive_calls": int(cc),
                "total_seconds": round(float(tt), 6),
                "cumulative_seconds": round(float(ct), 6),
            }
        )
    return rows


def _measure(
    *,
    label: str,
    dataset: DatasetBundle,
    generation_seconds: float,
    top: int,
) -> dict[str, Any]:
    tolerances = load_tolerances()
    budget = load_budget()
    profiler = cProfile.Profile()
    tracemalloc.start()
    started = time.perf_counter()
    profiler.enable()
    result: EvaluationResult = run_in_memory(dataset, tolerances=tolerances, budget=budget)
    profiler.disable()
    finished = time.perf_counter()
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    events = dataset.manifest.event_count + dataset.manifest.tick_count
    return {
        "label": label,
        "days": dataset.scenario.days,
        "tick_minutes": dataset.scenario.tick_minutes,
        "sku_count": dataset.scenario.demand.sku_count,
        "dataset_id": dataset.dataset_id,
        "events": dataset.manifest.event_count,
        "ticks": dataset.manifest.tick_count,
        "generation_seconds": round(generation_seconds, 3),
        "evaluation_seconds": round(finished - started, 3),
        "milliseconds_per_event_including_ticks": round(
            (finished - started) * 1000.0 / max(1, events), 6
        ),
        "peak_traced_bytes": peak,
        "max_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "action_log_hash": result.summary.action_log_hash,
        "state_hash": result.summary.state_hash,
        "cases": len(result.cases),
        "injection_only": result.metrics.injection_only.metrics.to_dict(),
        "top_functions": _top_functions(profiler, top),
    }


def _run_size(
    *,
    label: str,
    scenario_path: Path,
    days: int | None,
    sku_count: int | None,
    tick_minutes: int | None,
    out_root: Path,
    top: int,
) -> dict[str, Any]:
    scenario = load_scenario(scenario_path)
    if days is not None:
        scenario = replace(scenario, days=days)
    if tick_minutes is not None:
        scenario = replace(scenario, tick_minutes=tick_minutes)
    if sku_count is not None:
        scenario = replace(
            scenario,
            demand=replace(scenario.demand, sku_count=sku_count),
        )
    started = time.perf_counter()
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(),
        tolerances=load_tolerances(),
        budget=load_budget(),
        splits=load_splits(),
        out_root=out_root / "datasets",
        code_version_value="profile",
        cache=False,
    )
    generation_seconds = time.perf_counter() - started
    return _measure(
        label=label,
        dataset=dataset,
        generation_seconds=generation_seconds,
        top=top,
    )


def profile(
    *,
    days: tuple[int, ...],
    scenario: Path,
    sku_count: int,
    tick_minutes: int,
    out_root: Path,
    top: int,
) -> dict[str, Any]:
    runs = [
        _run_size(
            label=f"{day}-day-{sku_count}-sku",
            scenario_path=scenario,
            days=day,
            sku_count=sku_count,
            tick_minutes=tick_minutes,
            out_root=out_root,
            top=top,
        )
        for day in days
    ]
    scaling: list[dict[str, Any]] = []
    for previous, current in itertools.pairwise(runs):
        day_ratio = current["days"] / max(1, previous["days"])
        time_ratio = current["evaluation_seconds"] / max(1e-9, previous["evaluation_seconds"])
        scaling.append(
            {
                "from": previous["label"],
                "to": current["label"],
                "day_ratio": round(day_ratio, 3),
                "evaluation_time_ratio": round(time_ratio, 3),
                "ratio_per_day_ratio": round(time_ratio / max(1e-9, day_ratio), 3),
            }
        )
    return {
        "schema": "immune.profile.v1",
        "runs": runs,
        "scaling": scaling,
        "notes": "In-memory harness only; PostgreSQL throughput is profiled separately.",
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="IMMUNE evaluation profile")
    parser.add_argument(
        "--scenario",
        type=Path,
        default=Path("configs/scenarios/eval_calibration_powered.yaml"),
    )
    parser.add_argument("--days", type=int, action="append", default=None)
    parser.add_argument("--sku-count", type=int, default=100)
    parser.add_argument("--tick-minutes", type=int, default=1)
    parser.add_argument("--out-root", type=Path, default=Path("artifacts/profiles/work"))
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--top", type=int, default=20)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    report = profile(
        days=tuple(args.days or (7, 14)),
        scenario=args.scenario,
        sku_count=args.sku_count,
        tick_minutes=args.tick_minutes,
        out_root=args.out_root,
        top=args.top,
    )
    payload = json.dumps(report, indent=2, sort_keys=True)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

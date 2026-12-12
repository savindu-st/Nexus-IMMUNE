#!/usr/bin/env python3
"""D5 count-efficiency re-run on calibration seeds.

Runs the faithful triage curve (D1-D3) on several calibration seeds, compares the triage
arm with the ABC-only control at the same minute budget, and reports the paired bootstrap
interval, spend, oracle gap and the production-policy decision. A negative result is
published unchanged. The production policy is never mutated by this script.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from immune.application.triage_config import load_cost_policy, load_valuation_policy
from immune.eval.config import load_budget, load_noise, load_scenario, load_splits, load_tolerances
from immune.eval.dataset import generate_dataset
from immune.eval.detection import evaluate_detection
from immune.eval.stats import bootstrap_mean_interval
from immune.eval.triage import triage_curve, write_curve


def _parse_seeds(raw: str) -> tuple[int, ...]:
    values = tuple(int(value.strip()) for value in raw.split(",") if value.strip())
    if not values:
        raise ValueError("at least one seed is required")
    return values


def run(
    *,
    seeds: tuple[int, ...],
    scenario_path: Path,
    out_root: Path,
    resamples: int,
    bootstrap_seed: int,
) -> dict[str, Any]:
    tolerances = load_tolerances()
    budget = load_budget()
    valuation = load_valuation_policy()
    costs = load_cost_policy()
    base = load_scenario(scenario_path)
    training_scenario = load_scenario(Path("configs/scenarios/eval_legitimate.yaml"))
    rows: list[dict[str, Any]] = []
    gains: list[float] = []
    for seed in seeds:
        scenario = replace(
            base,
            seed=seed,
            run_id=f"improvement-d5-{seed}",
        )
        dataset = generate_dataset(
            scenario=scenario,
            noise=load_noise(Path("configs/noise/profile-a.v1.yaml")),
            tolerances=tolerances,
            budget=budget,
            splits=load_splits(),
            out_root=out_root / "datasets",
            code_version_value="improvement-d5",
            cache=False,
        )
        training = generate_dataset(
            scenario=training_scenario,
            noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
            tolerances=tolerances,
            budget=budget,
            splits=load_splits(),
            out_root=out_root / "datasets",
            code_version_value="improvement-d5",
            cache=False,
        )
        evaluation = evaluate_detection(
            dataset,
            training_dataset=training,
            tolerances=tolerances,
            budget=budget,
            seed=seed,
        )
        curve = triage_curve(
            scenario=dataset.scenario,
            episodes=dataset.episodes,
            cases=evaluation.cases,
            budget=budget,
            valuation=valuation,
            costs=costs,
            budget_minutes=evaluation.phase3.baseline.budget_minutes,
            seed=seed,
            fractions=("1.00",),
            tolerances=tolerances,
            zones=dataset.zones,
        )
        point = curve.points[0]
        arms = {arm.arm: arm for arm in point.arms}
        triage = arms["triage"]
        abc = arms["abc_only"]
        gain = (
            (triage.value_found_cents - abc.value_found_cents) / abc.value_found_cents
            if abc.value_found_cents
            else 0.0
        )
        gains.append(gain)
        rows.append(
            {
                "seed": seed,
                "dataset_id": dataset.dataset_id,
                "budget_minutes": point.budget_minutes,
                "triage_value_cents": triage.value_found_cents,
                "abc_value_cents": abc.value_found_cents,
                "relative_value_gain": round(gain, 6),
                "triage_spent_minutes": triage.spent_minutes,
                "triage_unspent_minutes": triage.unspent_minutes,
                "abc_spent_minutes": abc.spent_minutes,
                "abc_unspent_minutes": abc.unspent_minutes,
                "triage_episodes": triage.episodes_found,
                "abc_episodes": abc.episodes_found,
                "oracle_gap_cents": point.oracle_gap_cents,
                "hybrid_value_cents": (
                    arms["abc_hybrid"].value_found_cents if "abc_hybrid" in arms else None
                ),
                "hybrid_from_abc_cents": (
                    arms["abc_hybrid"].value_from_abc_cents if "abc_hybrid" in arms else None
                ),
                "precision": evaluation.metrics.injection_only.metrics.precision,
                "recall": evaluation.metrics.injection_only.metrics.recall,
                "unresolved_cases": evaluation.metrics.injection_only.metrics.unresolved_cases,
                "curve": str(write_curve(curve, out_root / "d5" / f"seed-{seed}")["json"]),
            }
        )
    interval = bootstrap_mean_interval(gains, seed=bootstrap_seed, resamples=resamples)
    mean = sum(gains) / len(gains)
    passes = mean >= 0.10 and interval.low > 0.0
    return {
        "version": "improvement-d5.v1",
        "scenario": str(scenario_path),
        "seeds": list(seeds),
        "rows": rows,
        "relative_value_gain": round(mean, 6),
        "ci_low": round(interval.low, 6),
        "ci_high": round(interval.high, 6),
        "paired_bootstrap": {
            "method": "bootstrap_mean_interval",
            "seed": bootstrap_seed,
            "resamples": resamples,
        },
        "passes_pre_registered_gate": passes,
        "negative_finding": not passes,
        "production_decision": ("governance_review_required" if passes else "keep_current_policy"),
        "production_policy_changed": False,
        "notes": (
            "The gate is the pre-registered >+10% relative value gain vs ABC-only at equal "
            "minutes, with the paired 95% interval lower bound > 0 (decision 7). The oracle "
            "gap separates ranking from coverage/calibration. No production policy is changed "
            "by this script."
        ),
    }


def _markdown(report: dict[str, Any]) -> str:
    lines = [
        "# D5 count-efficiency re-run",
        "",
        f"- Scenario: `{report['scenario']}`",
        f"- Seeds: {report['seeds']}",
        f"- Relative value gain: **{report['relative_value_gain']:.6f}** "
        f"(95% {report['ci_low']:.6f} to {report['ci_high']:.6f})",
        f"- Pre-registered gate: **{'pass' if report['passes_pre_registered_gate'] else 'fail'}**",
        f"- Production decision: **{report['production_decision']}**",
        "",
        "| Seed | Budget min | Triage cents | ABC cents | Gain | Spent/Unspent | Oracle gap | "
        "Hybrid cents (ABC share) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in report["rows"]:
        lines.append(
            f"| {row['seed']} | {row['budget_minutes']} | {row['triage_value_cents']} "
            f"| {row['abc_value_cents']} | {row['relative_value_gain']:.6f} "
            f"| {row['triage_spent_minutes']}/{row['triage_unspent_minutes']} "
            f"| {row['oracle_gap_cents']} "
            f"| {row['hybrid_value_cents']} ({row['hybrid_from_abc_cents']}) |"
        )
    lines.extend(
        [
            "",
            "The production policy is unchanged. A pass requires a separate governance review "
            "and a versioned policy/config update with regression tests; a fail is published "
            "unchanged.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="D5 count-efficiency re-run")
    parser.add_argument("--seeds", default="42,43,101")
    parser.add_argument("--scenario", type=Path, default=Path("configs/scenarios/eval_demo.yaml"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/reports/improvements/D5"))
    parser.add_argument("--resamples", type=int, default=2000)
    parser.add_argument("--bootstrap-seed", type=int, default=7)
    args = parser.parse_args(argv)
    report = run(
        seeds=_parse_seeds(args.seeds),
        scenario_path=args.scenario,
        out_root=args.out,
        resamples=args.resamples,
        bootstrap_seed=args.bootstrap_seed,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "result.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (args.out / "report.md").write_text(_markdown(report) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

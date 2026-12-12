#!/usr/bin/env python3
"""E1 powered false-alarm study on the legitimate scenario.

Runs the injection-free legitimate scenario across seeds and noise profiles, counts
unmatched cases as false alarms, reports a Wilson interval and a family/duplicate breakdown.
No tuning is performed here.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

from immune.eval.config import load_budget, load_noise, load_scenario, load_splits, load_tolerances
from immune.eval.dataset import generate_dataset
from immune.eval.detection import evaluate_detection
from immune.eval.stats import wilson_interval


def run(*, seeds: tuple[int, ...], profiles: tuple[str, ...], out_root: Path) -> dict[str, Any]:
    tolerances = load_tolerances()
    budget = load_budget()
    scenario = load_scenario(Path("configs/scenarios/eval_legitimate.yaml"))
    training = load_scenario(Path("configs/scenarios/eval_legitimate.yaml"))
    rows: list[dict[str, Any]] = []
    total_cases = 0
    total_events = 0
    family_counts: Counter[str] = Counter()
    key_counts: Counter[str] = Counter()
    for seed in seeds:
        for profile in profiles:
            current = replace(
                scenario,
                seed=seed,
                run_id=f"improvement-e1-{seed}-{profile.replace('.', '-')}",
                noise_profile=profile,
            )
            dataset = generate_dataset(
                scenario=current,
                noise=load_noise(Path(f"configs/noise/{profile}.yaml")),
                tolerances=tolerances,
                budget=budget,
                splits=load_splits(),
                out_root=out_root / "datasets",
                code_version_value="improvement-e1",
                cache=False,
            )
            training_dataset = generate_dataset(
                scenario=training,
                noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
                tolerances=tolerances,
                budget=budget,
                splits=load_splits(),
                out_root=out_root / "datasets",
                code_version_value="improvement-e1",
                cache=False,
            )
            evaluation = evaluate_detection(
                dataset,
                training_dataset=training_dataset,
                tolerances=tolerances,
                budget=budget,
                seed=seed,
            )
            matched = evaluation.metrics.all_truth.table.matched_case_ids
            false_cases = [case for case in evaluation.cases if case.case_id not in matched]
            by_family = Counter(case.archetype_family for case in false_cases)
            keys = Counter(
                f"{case.gtin}|{case.location_key}|{case.archetype_family}" for case in false_cases
            )
            total_cases += len(false_cases)
            total_events += dataset.manifest.event_count
            family_counts.update(by_family)
            key_counts.update(keys)
            rows.append(
                {
                    "seed": seed,
                    "noise_profile": profile,
                    "dataset_id": dataset.dataset_id,
                    "events": dataset.manifest.event_count,
                    "ticks": dataset.manifest.tick_count,
                    "cases": len(evaluation.cases),
                    "false_alarm_cases": len(false_cases),
                    "false_alarm_rate_per_1000_events": round(
                        1000.0 * len(false_cases) / max(1, dataset.manifest.event_count), 6
                    ),
                    "by_family": dict(sorted(by_family.items())),
                    "duplicate_keys": [
                        {"case_key": key, "count": count}
                        for key, count in sorted(
                            keys.items(), key=lambda item: (-item[1], item[0])
                        )[:10]
                        if count > 1
                    ],
                }
            )
    interval = wilson_interval(total_cases, max(1, total_events))
    unique_keys = len(key_counts)
    return {
        "version": "improvement-e1.v1",
        "seeds": list(seeds),
        "noise_profiles": list(profiles),
        "runs": rows,
        "false_alarm_cases": total_cases,
        "events": total_events,
        "false_alarm_rate_per_1000_events": round(1000.0 * total_cases / max(1, total_events), 6),
        "rate_interval_low": round(1000.0 * interval.low, 6),
        "rate_interval_high": round(1000.0 * interval.high, 6),
        "by_family": dict(sorted(family_counts.items())),
        "unique_case_keys": unique_keys,
        "duplicate_case_keys": [
            {"case_key": key, "count": count}
            for key, count in sorted(key_counts.items(), key=lambda item: (-item[1], item[0]))[:20]
            if count > 1
        ],
        "three_cases_duplicate_of_one": total_cases > 1 and unique_keys == 1,
        "result": "finding" if total_cases else "pass",
        "notes": (
            "Injection-free legitimate scenario; every unmatched case is a false alarm. "
            "No tuning is performed. The rate is per 1,000 events with a Wilson interval."
        ),
    }


def _markdown(report: dict[str, Any]) -> str:
    lines = [
        "# E1 powered false-alarm study",
        "",
        f"- Seeds: {report['seeds']}",
        f"- Noise profiles: {report['noise_profiles']}",
        f"- False alarms: **{report['false_alarm_cases']}** / {report['events']} events",
        f"- Rate: **{report['false_alarm_rate_per_1000_events']:.6f}** per 1,000 events "
        f"(95% {report['rate_interval_low']:.6f} to {report['rate_interval_high']:.6f})",
        f"- Unique case keys: {report['unique_case_keys']}",
        f"- All three cases duplicate of one: {report['three_cases_duplicate_of_one']}",
        "",
        "| Seed | Profile | Cases | False alarms | Rate/1000 | Families |",
        "|---|---|---:|---:|---:|---|",
    ]
    for row in report["runs"]:
        lines.append(
            f"| {row['seed']} | {row['noise_profile']} | {row['cases']} "
            f"| {row['false_alarm_cases']} | {row['false_alarm_rate_per_1000_events']:.6f} "
            f"| {row['by_family']} |"
        )
    lines.extend(
        [
            "",
            "The study is descriptive; it does not tune a threshold. A zero count is a pass for "
            "this scenario, not proof of production specificity.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E1 powered false-alarm study")
    parser.add_argument("--seeds", default="42,43,101")
    parser.add_argument("--profiles", default="profile-a.v1,profile-b.v1")
    parser.add_argument("--out", type=Path, default=Path("artifacts/reports/improvements/E1"))
    args = parser.parse_args(argv)
    seeds = tuple(int(value.strip()) for value in args.seeds.split(",") if value.strip())
    profiles = tuple(value.strip() for value in args.profiles.split(",") if value.strip())
    report = run(seeds=seeds, profiles=profiles, out_root=args.out)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "result.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (args.out / "report.md").write_text(_markdown(report) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

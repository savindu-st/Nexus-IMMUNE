#!/usr/bin/env python3
"""Aggregate the equal-budget triage curves for the Phase 7 count-efficiency gate."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from immune.eval.stats import bootstrap_mean_interval


def _curve_paths(root: Path) -> list[Path]:
    return sorted(root.glob("artifacts/triage-seed-*/reports/triage/*/curve.json"))


def _at_budget(curve: dict[str, Any], fraction: str) -> dict[str, Any] | None:
    for point in curve.get("points", []):
        if str(point.get("budget_fraction")) == fraction:
            return point
    return None


def build_report(root: Path, *, budget_fraction: str = "1.00", seed: int = 7) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for path in _curve_paths(root):
        curve = json.loads(path.read_text(encoding="utf-8"))
        point = _at_budget(curve, budget_fraction)
        if point is None:
            continue
        arms = {str(arm["arm"]): arm for arm in point["arms"]}
        triage = int(arms["triage"]["value_found_cents"])
        abc_arm = arms.get("abc_only", arms["abc"])
        abc = int(abc_arm["value_found_cents"])
        gain = (triage - abc) / abc if abc else 0.0
        seed_part = path.parents[3].name if len(path.parents) >= 4 else path.stem
        rows.append(
            {
                "source": seed_part,
                "dataset_id": curve.get("dataset_id"),
                "budget_fraction": budget_fraction,
                "budget_minutes": point.get("budget_minutes"),
                "triage_value_cents": triage,
                "abc_value_cents": abc,
                "relative_value_gain": round(gain, 6),
                "triage_spent_minutes": arms["triage"].get("spent_minutes"),
                "abc_spent_minutes": abc_arm.get("spent_minutes"),
                "oracle_gap_cents": point.get("oracle_gap_cents"),
                "hybrid_value_cents": (
                    arms["abc_hybrid"]["value_found_cents"] if "abc_hybrid" in arms else None
                ),
            }
        )
    values = [row["relative_value_gain"] for row in rows]
    interval = bootstrap_mean_interval(values, seed=seed, resamples=2000) if values else None
    mean = sum(values) / len(values) if values else 0.0
    return {
        "version": "phase7-count-efficiency.v1",
        "budget_fraction": budget_fraction,
        "rows": rows,
        "relative_value_gain": round(mean, 6),
        "ci_low": round(interval.low, 6) if interval else 0.0,
        "ci_high": round(interval.high, 6) if interval else 0.0,
        "passes": bool(mean >= 0.10 and interval is not None and interval.low > 0.0),
        "negative_finding": bool(mean < 0.10 or (interval is not None and interval.low <= 0.0)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 7 count-efficiency evidence")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--budget-fraction", default="1.00")
    parser.add_argument(
        "--out", type=Path, default=Path("artifacts/evidence/count_efficiency.json")
    )
    args = parser.parse_args(argv)
    report = build_report(args.root, budget_fraction=args.budget_fraction)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

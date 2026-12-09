#!/usr/bin/env python3
"""Assemble the final Phase 7 gate file from the campaign and evidence sidecars."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    start = text.find("{")
    if start < 0:
        return None
    try:
        return json.loads(text[start:])
    except json.JSONDecodeError:
        return None


def _gate(
    name: str,
    status: str,
    *,
    point: float | None = None,
    low: float | None = None,
    high: float | None = None,
    threshold: float | None = None,
    reason: str = "",
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "point": point,
        "low": low,
        "high": high,
        "threshold": threshold,
        "reason": reason,
        "detail": detail or {},
    }


def assemble(root: Path) -> dict[str, Any]:
    evidence = root / "artifacts/evidence"
    holdout = _load(evidence / "holdout-final/pooled.json")
    if holdout is None:
        raise SystemExit("missing holdout-final/pooled.json")
    existing = {gate["name"]: gate for gate in holdout.get("gates", [])}
    gates: dict[str, dict[str, Any]] = {}

    def put(gate: dict[str, Any]) -> None:
        gates[gate["name"]] = gate

    for _name, gate in existing.items():
        put(dict(gate))

    ablation = _load(evidence / "ablation.json")
    if ablation and ablation.get("ablation"):
        put(
            _gate(
                "ablations",
                "pass",
                reason="holm_adjusted_ablation_reported",
                detail={"arms": sorted(ablation["ablation"].get("arms", {}))},
            )
        )

    count = _load(evidence / "count_efficiency.json")
    if count:
        status = "pass" if count.get("passes") else "fail"
        put(
            _gate(
                "count_efficiency",
                status,
                point=float(count.get("relative_value_gain", 0.0)),
                low=float(count.get("ci_low", 0.0)),
                high=float(count.get("ci_high", 0.0)),
                threshold=0.10,
                reason=(
                    "value_gain_meets_threshold"
                    if status == "pass"
                    else "value_gain_below_threshold"
                ),
                detail={
                    "budget_fraction": count.get("budget_fraction"),
                    "rows": count.get("rows", []),
                },
            )
        )

    learning = _load(evidence / "learning.json")
    if learning:
        put(
            _gate(
                "learning_scale",
                "finding",
                reason="calibration_only_exploratory",
                detail={
                    "exploratory": bool(learning.get("exploratory")),
                    "learning_holdout_opened": bool(learning.get("learning_holdout_opened")),
                    "arms": [arm.get("name") for arm in learning.get("arms", [])],
                },
            )
        )

    archive = _load(evidence / "archive.json")
    restore = _load(evidence / "restore-fresh.json")
    rebuild = _load(evidence / "rebuild.json")
    drills = _load(evidence / "recovery-drills.json")
    drill_names = (
        "dlq_engine_reprocess",
        "bound_exceeded",
        "kill_between_snapshot_and_cursor",
    )
    drills_pass = bool(drills) and all(
        (drills.get(name) or {}).get("status") == "pass" for name in drill_names
    )
    if archive and restore and rebuild:
        put(
            _gate(
                "archive_recovery",
                "pass" if drills_pass else "finding",
                reason="recovery_drills_pass" if drills_pass else "recovery_evidence_partial",
                detail={
                    "archive_sha256": archive.get("sha256"),
                    "restore_inserted": restore.get("inserted"),
                    "rebuild_equal": rebuild.get("equal"),
                    "drills": {
                        name: (drills or {}).get(name, {"status": "not_run"})
                        for name in drill_names
                    },
                    "open_items": (
                        []
                        if drills_pass
                        else [
                            name
                            for name in drill_names
                            if (drills or {}).get(name, {}).get("status") != "pass"
                        ]
                    ),
                },
            )
        )

    chaos = _load(root / "artifacts/reports/phase7/chaos.json")
    if chaos:
        status = str(chaos.get("status", "not_run"))
        put(
            _gate(
                "stress_chaos",
                "not_run" if status == "not_run" else "finding",
                reason=str(chaos.get("reason", "chaos_partial")),
                detail={"drills": chaos.get("drills", {})},
            )
        )
    else:
        put(_gate("stress_chaos", "not_run", reason="chaos_evidence_missing"))

    performance = _load(root / "artifacts/evidence/performance.json")
    if performance:
        seconds = float(performance.get("evaluation_seconds", 0.0))
        status = "pass" if seconds <= 600 else "finding"
        put(
            _gate(
                "performance",
                status,
                point=seconds,
                threshold=600.0,
                reason="within_budget" if status == "pass" else "measured_finding_above_budget",
                detail={
                    "events": performance.get("events"),
                    "ticks": performance.get("ticks"),
                    "memory_mb": performance.get("memory_mb"),
                },
            )
        )

    replay = _load(evidence / "replay.json")
    if replay and replay.get("replay_equal"):
        put(
            _gate(
                "reproducibility",
                "pass",
                reason="two_replays_equal",
                detail={"replay_equal": True},
            )
        )

    ordered = [
        "primary_precision",
        "recall",
        "detection_latency",
        "design_effect",
        "calibration_brier",
        "count_efficiency",
        "distribution_shift",
        "negative_controls",
        "ablations",
        "learning_scale",
        "stress_chaos",
        "archive_recovery",
        "performance",
        "reproducibility",
        "safety",
        "truth_isolation",
    ]
    result = {
        "version": "phase7-final-gates.v1",
        "holdout_read": bool(holdout.get("holdout_read")),
        "primary": holdout.get("primary"),
        "shift": holdout.get("shift"),
        "gates": [gates[name] for name in ordered if name in gates],
    }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Assemble final Phase 7 gates")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--out", type=Path, default=Path("artifacts/evidence/gates-final.json"))
    args = parser.parse_args(argv)
    result = assemble(args.root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({gate["name"]: gate["status"] for gate in result["gates"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

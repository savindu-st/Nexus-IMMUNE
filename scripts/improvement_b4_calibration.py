#!/usr/bin/env python3
"""B4 calibration precision iteration (maximum two variants).

Runs the demonstration calibration cell with four arms: baseline, duplicate-family
suppression (B1), full task context (B3), and both. Reports strict precision, recall,
unresolved cases, duplicate cases, per-family counts and substitution recall. This is a
calibration-only iteration; B5 still requires a new pre-registered holdout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from immune.adapters.wms.task_context import JsonTaskContext
from immune.application.canonical import canonical_json
from immune.application.triage_config import load_case_identity_policy
from immune.eval.config import load_budget, load_noise, load_scenario, load_splits, load_tolerances
from immune.eval.dataset import generate_dataset
from immune.eval.detection import evaluate_detection
from immune.eval.diagnostics import UnmatchedBucket, classify_cases

ARMS = (
    ("baseline", False, False),
    ("dedup", True, False),
    ("task_context", False, True),
    ("dedup_task_context", True, True),
)


def _context_from_state(state: Any) -> JsonTaskContext | None:
    tasks = getattr(state, "tasks", {})
    mapping: dict[tuple[str, str], str] = {}
    for task_key, reference in tasks.items():
        gtin = getattr(reference, "gtin", None)
        if gtin:
            mapping[(state.run_id, str(task_key))] = str(gtin)
    return JsonTaskContext(mapping) if mapping else None


def _policy_hash(policy: Any) -> str:
    return hashlib.sha256(canonical_json(policy.canonical_dict())).hexdigest()


def _arm_row(name: str, evaluation: Any, *, task_context: bool) -> dict[str, Any]:
    metrics = evaluation.metrics.injection_only.metrics
    diagnostics = classify_cases(
        cases=evaluation.cases,
        episodes=tuple(
            episode for episode in evaluation.dataset.episodes if episode.injection_id is not None
        ),
        tolerances=load_tolerances(),
        zones=evaluation.dataset.zones,
    )
    duplicates = sum(
        1 for row in diagnostics if row.bucket == UnmatchedBucket.DUPLICATE_ON_MATCHED_EPISODE.value
    )
    by_family: dict[str, int] = {}
    for row in diagnostics:
        by_family[row.family] = by_family.get(row.family, 0) + 1
    substitution = evaluation.metrics.by_archetype.get("sku_substitution")
    return {
        "arm": name,
        "task_context": task_context,
        "case_identity_enabled": bool(
            evaluation.case_identity_policy and evaluation.case_identity_policy.enabled
        ),
        "precision": round(metrics.precision, 6),
        "precision_excluding_unresolved": round(metrics.precision_excluding_unresolved, 6),
        "precision_if_unresolved_tp": round(metrics.precision_if_unresolved_tp, 6),
        "recall": round(metrics.recall, 6),
        "unresolved_cases": metrics.unresolved_cases,
        "unresolved_rate": round(metrics.unresolved_rate, 6),
        "true_positives": metrics.true_positives,
        "false_positives": metrics.false_positives,
        "false_negatives": metrics.false_negatives,
        "cases": len(evaluation.cases),
        "duplicate_cases": duplicates,
        "cases_by_family": dict(sorted(by_family.items())),
        "substitution_recall": round(substitution.recall, 6) if substitution else None,
        "case_identity_policy_hash": (
            _policy_hash(evaluation.case_identity_policy)
            if evaluation.case_identity_policy is not None
            else None
        ),
    }


def run(*, scenario_path: Path, out_root: Path) -> dict[str, Any]:
    tolerances = load_tolerances()
    budget = load_budget()
    splits = load_splits()
    scenario = load_scenario(scenario_path)
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(Path("configs/noise/profile-a.v1.yaml")),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=out_root / "datasets",
        code_version_value="improvement-b4",
        cache=False,
    )
    training = generate_dataset(
        scenario=load_scenario(Path("configs/scenarios/eval_legitimate.yaml")),
        noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=out_root / "datasets",
        code_version_value="improvement-b4",
        cache=False,
    )
    identity_off = replace(load_case_identity_policy(), enabled=False)
    identity_on = replace(load_case_identity_policy(), enabled=True)
    baseline = evaluate_detection(
        dataset,
        training_dataset=training,
        tolerances=tolerances,
        budget=budget,
        seed=17,
        case_identity_policy=identity_off,
    )
    context = _context_from_state(baseline.phase3.state)
    rows: list[dict[str, Any]] = []
    for name, dedup, use_context in ARMS:
        evaluation = evaluate_detection(
            dataset,
            training_dataset=training,
            tolerances=tolerances,
            budget=budget,
            seed=17,
            task_context=context if use_context else None,
            case_identity_policy=identity_on if dedup else identity_off,
        )
        rows.append(_arm_row(name, evaluation, task_context=use_context))
    by_arm = {row["arm"]: row for row in rows}
    baseline_row = by_arm["baseline"]
    best = max(
        rows,
        key=lambda row: (
            row["precision"],
            row["recall"],
            -row["unresolved_rate"],
            row["arm"],
        ),
    )
    return {
        "version": "improvement-b4.v1",
        "scenario": str(scenario_path),
        "dataset_id": dataset.dataset_id,
        "task_context_entries": len(context.tasks) if context is not None else 0,
        "arms": rows,
        "iterations": 1,
        "max_iterations": 2,
        "selected": best["arm"],
        "precision_delta": round(best["precision"] - baseline_row["precision"], 6),
        "recall_delta": round(best["recall"] - baseline_row["recall"], 6),
        "duplicate_delta": best["duplicate_cases"] - baseline_row["duplicate_cases"],
        "passes_calibration_precision": best["precision"] >= 0.80,
        "recall_not_lost": best["recall"] >= baseline_row["recall"],
        "substitution_recall": {
            "baseline": baseline_row["substitution_recall"],
            "task_context": by_arm["task_context"]["substitution_recall"],
            "dedup_task_context": by_arm["dedup_task_context"]["substitution_recall"],
        },
        "decision": (
            "support_b5"
            if best["precision"] >= 0.80
            and best["recall"] >= baseline_row["recall"]
            and (
                best["precision"] > baseline_row["precision"]
                or best["duplicate_cases"] < baseline_row["duplicate_cases"]
            )
            else "publish_negative_or_finding"
        ),
        "notes": (
            "Calibration only; no holdout was read. The demonstration cell is underpowered and "
            "the B5 holdout is blocked on A1/A5 classification and the signed access record."
        ),
    }


def _markdown(report: dict[str, Any]) -> str:
    lines = [
        "# B4 calibration precision iteration",
        "",
        f"- Scenario: `{report['scenario']}`",
        f"- Dataset: `{report['dataset_id']}`",
        f"- Iteration: {report['iterations']} of max {report['max_iterations']}",
        f"- Selected arm: **{report['selected']}**",
        f"- Decision: **{report['decision']}**",
        "",
        "| Arm | Precision | Recall | Unresolved | Duplicates | Substitution recall |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in report["arms"]:
        lines.append(
            f"| {row['arm']} | {row['precision']:.6f} | {row['recall']:.6f} "
            f"| {row['unresolved_cases']} | {row['duplicate_cases']} "
            f"| {row['substitution_recall']} |"
        )
    lines.extend(
        [
            "",
            "This is calibration evidence only. B5 requires a new pre-registered holdout; the "
            "opened Phase 7 holdout was not read.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="B4 calibration precision iteration")
    parser.add_argument("--scenario", type=Path, default=Path("configs/scenarios/eval_demo.yaml"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/reports/improvements/B4"))
    args = parser.parse_args(argv)
    report = run(scenario_path=args.scenario, out_root=args.out)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "result.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (args.out / "report.md").write_text(_markdown(report) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

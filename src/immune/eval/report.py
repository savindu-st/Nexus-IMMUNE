"""JSON and Markdown evaluation reports (Phase 3, HARN5).

``metrics.json`` is the machine-readable contract; ``report.md`` is generated from it and is
never hand-edited. Reports contain no raw payloads, operator identifiers or free text.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from immune.application.canonical import canonical_json, sha256_hex
from immune.domain.evaluation import BudgetPolicy, TolerancePolicy
from immune.eval.config import load_splits, split_hash
from immune.eval.controls import build_controls
from immune.eval.harness import EvaluationResult
from immune.eval.manifest import ReportManifest
from immune.eval.parquet import Column, write_parquet

REPORT_JSON = "metrics.json"
REPORT_MANIFEST = "manifest.json"
REPORT_MATCHES = "matches.parquet"
REPORT_MARKDOWN = "report.md"

_MATCH_COLUMNS: tuple[Column, ...] = (
    ("case_id", "VARCHAR"),
    ("episode_id", "VARCHAR"),
    ("detection_at", "VARCHAR"),
    ("episode_started_at", "VARCHAR"),
    ("latency_ms", "BIGINT"),
    ("archetype", "VARCHAR"),
    ("location_key", "VARCHAR"),
    ("scope", "VARCHAR"),
)


def build_report(
    result: EvaluationResult,
    *,
    tolerances: TolerancePolicy,
    budget: BudgetPolicy,
) -> dict[str, Any]:
    dataset = result.dataset
    controls = build_controls(
        cases=result.cases,
        episodes=dataset.episodes,
        tolerances=tolerances,
        zones=dataset.zones,
        scenario=dataset.scenario,
        seed=dataset.scenario.seed,
    )
    return {
        "dataset_id": dataset.dataset_id,
        "run_id": dataset.run_id,
        "split": dataset.scenario.split,
        "seed": dataset.scenario.seed,
        "manifest_hash": dataset.manifest.manifest_hash(),
        "truth_hash": dataset.manifest.truth_hash,
        "dataset_manifest_hash": dataset.manifest.manifest_hash(),
        "event_count": dataset.manifest.event_count,
        "tick_count": dataset.manifest.tick_count,
        "injection_count": dataset.manifest.injection_count,
        "episode_count": dataset.manifest.episode_count,
        "injection_only": result.metrics.injection_only.metrics.to_dict(),
        "all_truth": result.metrics.all_truth.metrics.to_dict(),
        "by_archetype": {
            key: value.to_dict() for key, value in sorted(result.metrics.by_archetype.items())
        },
        "provisional": {
            "provisional": result.metrics.provisional_cases,
            "promoted": result.metrics.promoted_cases,
            "superseded": result.metrics.superseded_cases,
        },
        "baseline": result.baseline.to_dict(),
        "intervals": {
            "method": "wilson+cluster_bootstrap",
            "seed": result.metrics.bootstrap_seed,
            "resamples": result.metrics.bootstrap_resamples,
            "cluster": result.cluster,
        },
        "negative_controls": controls,
        "fidelity": {
            "noise_profile": dataset.manifest.noise_profile,
            "noise_profile_version": dataset.manifest.noise_profile_version,
            "calibration_source": dataset.noise.calibration_source,
            "calibration_version": dataset.noise.calibration_version,
            "tolerance_version": tolerances.version,
            "budget_version": budget.version,
            "split_hash": split_hash(load_splits()),
        },
        "summary": {
            "action_log_hash": result.summary.action_log_hash,
            "state_hash": result.summary.state_hash,
            "state_hash_version": result.summary.state_hash_version,
            "cases_opened": result.summary.cases_opened,
            "corrections": result.summary.corrections,
            "open_gaps": result.summary.open_gaps,
            "storage": result.storage,
        },
    }


def _markdown(report: dict[str, Any]) -> str:
    injection = report["injection_only"]
    all_truth = report["all_truth"]
    baseline = report["baseline"]
    lines = [
        "# IMMUNE Phase 3 Evaluation Report",
        "",
        f"- Dataset: `{report['dataset_id']}`",
        f"- Run: `{report['run_id']}`",
        f"- Split: `{report['split']}` (seed {report['seed']})",
        f"- Dataset manifest: `{report['manifest_hash']}`",
        f"- Truth hash: `{report['truth_hash']}`",
        f"- Events: {report['event_count']}; ticks: {report['tick_count']}; "
        f"injections: {report['injection_count']}; episodes: {report['episode_count']}",
        "",
        "## Primary metrics",
        "",
        "| Scope | Precision | Precision (resolved) | Recall | Latency p50 | Latency p95 | "
        "TP | FP | FN | Unresolved |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, row in (("Injection-only", injection), ("All truth", all_truth)):
        lines.append(
            f"| {name} | {row['precision']:.3f} "
            f"| {row['precision_excluding_unresolved']:.3f} "
            f"| {row['recall']:.3f} | {row['latency_p50_ms']} ms "
            f"| {row['latency_p95_ms']} ms | {row['true_positives']} "
            f"| {row['false_positives']} | {row['false_negatives']} "
            f"| {row['unresolved_cases']} |"
        )
    lines.extend(
        [
            "",
            "## By archetype",
            "",
            "| Archetype | Episodes | Matched | Cases | Matched cases | Recall | Precision |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for name, row in report["by_archetype"].items():
        lines.append(
            f"| {name} | {row['episodes']} | {row['matched_episodes']} | {row['cases']} "
            f"| {row['matched_cases']} | {row['recall']:.3f} | {row['precision']:.3f} |"
        )
    lines.extend(
        [
            "",
            "## Equal-budget comparison",
            "",
            f"Budget: {baseline['budget_minutes']} minutes / {baseline['budget_cents']} cents.",
            "",
            "| Arm | Counts | Minutes | Cost (cents) | Value found (cents) | Episodes found |",
            "|---|---|---|---|---|---|",
        ]
    )
    for arm in ("immune", "abc", "random"):
        row = baseline[arm]
        lines.append(
            f"| {arm} | {row['counts_performed']} | {row['count_minutes']} "
            f"| {row['cost_cents']} | {row['value_found_cents']} "
            f"| {row['episodes_found']} |"
        )
    lines.extend(
        [
            "",
            "## Uncertainty",
            "",
            f"Wilson intervals for proportions; cluster bootstrap seed "
            f"{report['intervals']['seed']} with "
            f"{report['intervals']['resamples']} resamples. Intervals cover sampling "
            "variation inside the simulator, not simulator misspecification.",
            "",
            "## Negative controls",
            "",
            "| Control | Precision | Recall | Matched |",
            "|---|---|---|---|",
        ]
    )
    for control in report["negative_controls"]:
        lines.append(
            f"| {control['control']} | {control['precision']:.3f} "
            f"| {control['recall']:.3f} | {control['matched']} |"
        )
    lines.extend(
        [
            "",
            "## Provenance",
            "",
            f"- Action-log hash: `{report['summary']['action_log_hash']}`",
            f"- State hash: `{report['summary']['state_hash']}` "
            f"(`{report['summary']['state_hash_version']}`)",
            f"- Fidelity source: `{report['fidelity']['calibration_source']}` "
            f"({report['fidelity']['calibration_version']})",
            f"- Tolerance policy: `{report['fidelity']['tolerance_version']}`",
            "",
            "The machine-readable contract is [`metrics.json`](metrics.json). Generated from "
            "the same JSON; do not hand-edit.",
            "",
        ]
    )
    return "\n".join(lines)


def _match_rows(result: EvaluationResult) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for scope, table in (
        ("injection_only", result.metrics.injection_only.table),
        ("all_truth", result.metrics.all_truth.table),
    ):
        for match in table.matches:
            rows.append(
                {
                    "case_id": str(match.case_id),
                    "episode_id": str(match.episode_id),
                    "detection_at": match.detection_at.isoformat().replace("+00:00", "Z"),
                    "episode_started_at": match.episode_started_at.isoformat().replace(
                        "+00:00", "Z"
                    ),
                    "latency_ms": match.latency_ms,
                    "archetype": match.archetype,
                    "location_key": match.location_key,
                    "scope": scope,
                }
            )
    rows.sort(key=lambda row: (row["scope"], row["detection_at"], row["case_id"]))
    return rows


def write_report(
    result: EvaluationResult,
    *,
    out_dir: Path,
    tolerances: TolerancePolicy,
    budget: BudgetPolicy,
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    report = build_report(result, tolerances=tolerances, budget=budget)
    metrics_bytes = canonical_json(report)
    metrics_hash = sha256_hex(metrics_bytes)
    (out_dir / REPORT_JSON).write_bytes(metrics_bytes + b"\n")
    rows = _match_rows(result)
    write_parquet(out_dir / REPORT_MATCHES, _MATCH_COLUMNS, rows)
    manifest = ReportManifest(
        run_id=result.dataset.run_id,
        dataset_id=result.dataset.dataset_id,
        dataset_manifest_hash=result.dataset.manifest.manifest_hash(),
        dataset_truth_hash=result.dataset.manifest.truth_hash,
        split=result.dataset.scenario.split,
        seed=result.dataset.scenario.seed,
        code_version=result.dataset.manifest.code_version,
        dependency_lock_hash=result.dataset.manifest.dependency_lock_hash,
        config_hash=result.dataset.manifest.config_hash,
        noise_profile_hash=result.dataset.manifest.noise_profile_hash,
        tolerance_version=tolerances.version,
        metrics_hash=metrics_hash,
    )
    (out_dir / REPORT_MANIFEST).write_text(
        manifest.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / REPORT_MARKDOWN).write_text(_markdown(report) + "\n", encoding="utf-8")
    return {
        "metrics": out_dir / REPORT_JSON,
        "manifest": out_dir / REPORT_MANIFEST,
        "matches": out_dir / REPORT_MATCHES,
        "markdown": out_dir / REPORT_MARKDOWN,
    }


def load_report_metrics(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def report_manifest(path: Path) -> ReportManifest:
    return ReportManifest.model_validate_json(path.read_text(encoding="utf-8"))


def as_dataclass_dict(value: Any) -> dict[str, Any]:
    return asdict(value)


__all__ = [
    "REPORT_JSON",
    "REPORT_MANIFEST",
    "REPORT_MARKDOWN",
    "REPORT_MATCHES",
    "build_report",
    "load_report_metrics",
    "report_manifest",
    "write_report",
]

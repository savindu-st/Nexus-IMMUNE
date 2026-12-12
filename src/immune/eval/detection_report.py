"""Phase 4 detection reports (D4.7, OBS3, CAL4).

The machine-readable files are ``metrics.json``, ``calibration.json``, ``tournament.json``,
``manifest.json`` and ``alarms.parquet``. ``report.md`` is generated from them and never
hand-edited. Reports contain no raw payloads, operator identities, free text or raw truth
rows. Labels appear only as aggregate counts and calibration provenance.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from immune.application.canonical import canonical_json, sha256_hex
from immune.application.detection_config import (
    baseline_config_hash,
    calibration_config_hash,
    families_config_hash,
    tournament_config_hash,
)
from immune.application.triage_config import load_cost_policy, load_valuation_policy
from immune.domain.detection import feature_schema_hash
from immune.eval.case_calibration import case_calibration_report
from immune.eval.config import load_budget
from immune.eval.detection import DetectionEvaluation
from immune.eval.parquet import Column, write_parquet

REPORT_DIR = "detection"
METRICS_JSON = "metrics.json"
CALIBRATION_JSON = "calibration.json"
TOURNAMENT_JSON = "tournament.json"
MANIFEST_JSON = "manifest.json"
REPORT_MARKDOWN = "report.md"
ALARMS_PARQUET = "alarms.parquet"

_ALARM_COLUMNS: tuple[Column, ...] = (
    ("alarm_id", "VARCHAR"),
    ("family", "VARCHAR"),
    ("archetype_family", "VARCHAR"),
    ("gtin", "VARCHAR"),
    ("location_key", "VARCHAR"),
    ("zone_key", "VARCHAR"),
    ("score", "VARCHAR"),
    ("threshold", "VARCHAR"),
    ("calibrated_probability", "VARCHAR"),
    ("artifact_id", "VARCHAR"),
    ("feature_schema_version", "VARCHAR"),
    ("state_revision", "BIGINT"),
    ("raised_at", "VARCHAR"),
    ("provisional", "BOOLEAN"),
    ("opens_case", "BOOLEAN"),
    ("label", "BIGINT"),
)


def build_metrics(evaluation: DetectionEvaluation) -> dict[str, Any]:
    injection = evaluation.metrics.injection_only.metrics.to_dict()
    by_archetype = {
        key: value.to_dict() for key, value in sorted(evaluation.metrics.by_archetype.items())
    }
    labels = evaluation.labels
    valuation = load_valuation_policy()
    costs = load_cost_policy()
    budget = load_budget()
    case_calibration = case_calibration_report(
        evaluation.calibrated_results,
        labels,
        bins=evaluation.calibration_config.bins,
        value_at_risk_cents=lambda gtin, family: valuation.value_at_risk_cents(
            gtin=gtin,
            family=family,
            qty=None,
        ),
        minutes=budget.count_minutes,
        false_alarm_cents=costs.false_alarm_cents,
        labour_cost_cents_per_minute=budget.labour_cost_cents_per_minute,
    )
    return {
        "dataset_id": evaluation.dataset.dataset_id,
        "run_id": evaluation.dataset.run_id,
        "split": evaluation.dataset.scenario.split,
        "seed": evaluation.dataset.scenario.seed,
        "manifest_hash": evaluation.dataset.manifest.manifest_hash(),
        "truth_hash": evaluation.dataset.manifest.truth_hash,
        "feature_schema_hash": feature_schema_hash(),
        "baseline_artifact_id": evaluation.baseline.artifact_id,
        "innate_artifact_id": evaluation.innate_manifest.artifact_id,
        "config_hashes": {
            "baseline": baseline_config_hash(evaluation.baseline_config),
            "families": families_config_hash(evaluation.families_config),
            "calibration": calibration_config_hash(evaluation.calibration_config),
            "tournament": tournament_config_hash(evaluation.tournament_config),
        },
        "detection": evaluation.detection.to_dict(),
        "injection_only": injection,
        "all_truth": evaluation.metrics.all_truth.metrics.to_dict(),
        "by_archetype": by_archetype,
        "label_counts": {
            "positive": sum(1 for value in labels.values() if value),
            "negative": sum(1 for value in labels.values() if not value),
        },
        "case_identity": {
            "enabled": bool(
                evaluation.case_identity_policy and evaluation.case_identity_policy.enabled
            ),
            "policy_hash": (
                sha256_hex(canonical_json(evaluation.case_identity_policy.canonical_dict()))
                if evaluation.case_identity_policy is not None
                else None
            ),
            "policy": (
                evaluation.case_identity_policy.canonical_dict()
                if evaluation.case_identity_policy is not None
                else None
            ),
        },
        "calibration_gate": evaluation.calibration.get("gate", {}),
        "case_calibration": case_calibration,
        "evidence": {
            "complete": evaluation.evidence_complete,
            "total": evaluation.evidence_total,
            "complete_ratio": round(
                evaluation.evidence_complete / max(1, evaluation.evidence_total), 6
            ),
        },
        "tournament": {
            "selected_arm": evaluation.tournament["selected_arm"],
            "disabled_families": evaluation.tournament["disabled_families"],
            "underpowered": evaluation.tournament["underpowered"],
        },
        "holdout_read": False,
    }


def _alarm_rows(evaluation: DetectionEvaluation) -> list[dict[str, Any]]:
    labels = evaluation.labels
    rows: list[dict[str, Any]] = []
    for index, result in enumerate(evaluation.calibrated_results):
        rows.append(
            {
                "alarm_id": str(result.result_hash()),
                "family": result.family.value,
                "archetype_family": result.archetype_family,
                "gtin": result.gtin,
                "location_key": result.location_key,
                "zone_key": result.zone_key or "",
                "score": f"{result.score:.6f}",
                "threshold": f"{result.threshold:.6f}",
                "calibrated_probability": (
                    f"{result.calibrated_probability:.6f}"
                    if result.calibrated_probability is not None
                    else ""
                ),
                "artifact_id": result.artifact_id,
                "feature_schema_version": result.feature_schema_version,
                "state_revision": result.state_revision,
                "raised_at": result.evidence_window_end.isoformat().replace("+00:00", "Z"),
                "provisional": True,
                "opens_case": result.reason_code.value != "data_gap",
                "label": int(labels.get(index, 0)),
            }
        )
    return rows


def _markdown(evaluation: DetectionEvaluation, metrics: Mapping[str, Any]) -> str:
    injection = metrics["injection_only"]
    calibration = evaluation.calibration
    arms = metrics["tournament"]
    lines = [
        "# IMMUNE Phase 4 Detection Report",
        "",
        f"- Dataset: `{metrics['dataset_id']}`",
        f"- Run: `{metrics['run_id']}`",
        f"- Split: `{metrics['split']}` (seed {metrics['seed']})",
        f"- Dataset manifest: `{metrics['manifest_hash']}`",
        f"- Truth hash: `{metrics['truth_hash']}`",
        f"- Feature schema: `{metrics['feature_schema_hash']}`",
        f"- Baseline artifact: `{metrics['baseline_artifact_id']}`",
        "",
        "## Detection metrics (injection-only)",
        "",
        "| Precision | Recall | Latency p50 | Latency p95 | TP | FP | FN | Unresolved |",
        "|---|---|---|---|---|---|---|---|",
        (
            f"| {injection['precision']:.3f} | {injection['recall']:.3f} "
            f"| {injection['latency_p50_ms']} ms | {injection['latency_p95_ms']} ms "
            f"| {injection['true_positives']} | {injection['false_positives']} "
            f"| {injection['false_negatives']} | {injection['unresolved_cases']} |"
        ),
        "",
        "## Tournaments arm summary",
        "",
        "| Arm | Precision | Recall | Alarms | Brier | Selected |",
        "|---|---|---|---|---|---|",
    ]
    for arm in evaluation.tournament["arms"]:
        lines.append(
            f"| {arm['name']} | {arm['precision']:.3f} | {arm['recall']:.3f} "
            f"| {arm['alarms']} | {arm['brier']:.3f} "
            f"| {'yes' if arm['name'] == arms['selected_arm'] else ''} |"
        )
    lines.extend(
        [
            "",
            "## Calibration",
            "",
            "| Family | Positives | Negatives | Brier | ECE |",
            "|---|---|---|---|---|",
        ]
    )
    for family, row in calibration["families"].items():
        lines.append(
            f"| {family} | {row['positives']} | {row['negatives']} "
            f"| {row['brier']:.3f} | {row['ece']:.3f} |"
        )
    case_calibration = metrics["case_calibration"]
    lines.extend(
        [
            "",
            "## Case-level calibration",
            "",
            f"- Method: `{case_calibration['method']}` (max alarm probability per case)",
            f"- Cases: {case_calibration['overall']['cases']} "
            f"({case_calibration['overall']['positives']} positive)",
            f"- Brier: {case_calibration['overall']['brier']:.6f}",
            f"- ECE: {case_calibration['overall']['ece']:.6f}",
            f"- Best decision-curve threshold: "
            f"{case_calibration['decision_curve']['best_threshold']} "
            f"({case_calibration['decision_curve']['best_expected_net_cents']:.2f} cents)",
            "",
            "| Threshold | Selected | Expected TP | Expected FP | Net cents/case |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for point in case_calibration["decision_curve"]["points"]:
        lines.append(
            f"| {point['threshold']} | {point['selected_cases']} "
            f"| {point['expected_true_positives']:.3f} "
            f"| {point['expected_false_positives']:.3f} "
            f"| {point['expected_net_cents_per_case']:.3f} |"
        )
    lines.extend(
        [
            "",
            "## Evidence and disposition",
            "",
            f"- Complete evidence cards: {metrics['evidence']['complete']} / "
            f"{metrics['evidence']['total']} "
            f"({metrics['evidence']['complete_ratio']:.3f})",
            f"- Calibration Brier gate: "
            f"{'pass' if metrics['calibration_gate'].get('passes') else 'FAIL'} "
            f"(calibrated {metrics['calibration_gate'].get('calibrated_brier')} vs "
            f"uncalibrated {metrics['calibration_gate'].get('uncalibrated_brier')})",
            f"- Disabled families: {', '.join(arms['disabled_families']) or 'none'}",
            f"- Underpowered: {str(arms['underpowered']).lower()}",
            "- Detection holdout read: **no**",
            "",
            "## Negative controls",
            "",
        ]
    )
    for control in evaluation.tournament["negative_controls"]:
        lines.append(f"- `{control['control']}`: {json.dumps(control, sort_keys=True)}")
    lines.extend(
        [
            "",
            "The machine-readable contracts are [`metrics.json`](metrics.json), "
            "[`calibration.json`](calibration.json) and [`tournament.json`](tournament.json).",
            "Do not hand-edit generated files.",
            "",
        ]
    )
    return "\n".join(lines)


def write_detection_report(evaluation: DetectionEvaluation, *, out_root: Path) -> dict[str, Path]:
    directory = out_root / "reports" / REPORT_DIR / evaluation.dataset.run_id
    directory.mkdir(parents=True, exist_ok=True)
    metrics = build_metrics(evaluation)
    metrics_bytes = canonical_json(metrics)
    calibration_bytes = canonical_json(evaluation.calibration)
    tournament_bytes = canonical_json(evaluation.tournament)
    (directory / METRICS_JSON).write_bytes(metrics_bytes + b"\n")
    (directory / CALIBRATION_JSON).write_bytes(calibration_bytes + b"\n")
    (directory / TOURNAMENT_JSON).write_bytes(tournament_bytes + b"\n")
    write_parquet(directory / ALARMS_PARQUET, _ALARM_COLUMNS, _alarm_rows(evaluation))
    manifest = {
        "run_id": evaluation.dataset.run_id,
        "dataset_id": evaluation.dataset.dataset_id,
        "dataset_manifest_hash": evaluation.dataset.manifest.manifest_hash(),
        "dataset_truth_hash": evaluation.dataset.manifest.truth_hash,
        "split": evaluation.dataset.scenario.split,
        "feature_schema_hash": feature_schema_hash(),
        "baseline_artifact_id": evaluation.baseline.artifact_id,
        "innate_artifact_id": evaluation.innate_manifest.artifact_id,
        "metrics_hash": sha256_hex(metrics_bytes),
        "calibration_hash": sha256_hex(calibration_bytes),
        "tournament_hash": sha256_hex(tournament_bytes),
        "config_hashes": {
            "baseline": baseline_config_hash(evaluation.baseline_config),
            "families": families_config_hash(evaluation.families_config),
            "calibration": calibration_config_hash(evaluation.calibration_config),
            "tournament": tournament_config_hash(evaluation.tournament_config),
        },
        "preregistration_hash": evaluation.tournament["preregistration_hash"],
        "code_version": evaluation.dataset.manifest.code_version,
        "dependency_lock_hash": evaluation.dataset.manifest.dependency_lock_hash,
        "holdout_read": False,
        "files": [
            METRICS_JSON,
            CALIBRATION_JSON,
            TOURNAMENT_JSON,
            ALARMS_PARQUET,
            REPORT_MARKDOWN,
        ],
    }
    (directory / MANIFEST_JSON).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (directory / REPORT_MARKDOWN).write_text(
        _markdown(evaluation, metrics) + "\n", encoding="utf-8"
    )
    return {
        "metrics": directory / METRICS_JSON,
        "calibration": directory / CALIBRATION_JSON,
        "tournament": directory / TOURNAMENT_JSON,
        "manifest": directory / MANIFEST_JSON,
        "alarms": directory / ALARMS_PARQUET,
        "markdown": directory / REPORT_MARKDOWN,
    }


__all__ = [
    "ALARMS_PARQUET",
    "CALIBRATION_JSON",
    "MANIFEST_JSON",
    "METRICS_JSON",
    "REPORT_MARKDOWN",
    "TOURNAMENT_JSON",
    "build_metrics",
    "write_detection_report",
]

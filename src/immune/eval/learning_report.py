"""Phase 6 learning reports: JSON, Markdown and manifest."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from immune.application.canonical import canonical_json, sha256_hex
from immune.eval.learning import LearningEvaluation

REPORT_JSON = "learning.json"
REPORT_MARKDOWN = "learning.md"
REPORT_MANIFEST = "manifest.json"


def label_diagnostics(evaluation: LearningEvaluation) -> dict[str, Any]:
    """E5 label-quality diagnosis; no detector or policy change."""
    labels = evaluation.labels
    confirmed = sum(1 for label in labels if label.outcome.value == "confirmed")
    rejected = len(labels) - confirmed
    ids = [label.case_id for label in labels]
    duplicates = len(ids) - len(set(ids))
    delays = [label.delay_minutes for label in labels]
    total_cases = evaluation.censoring["open_cases"] + evaluation.censoring["labelled"]
    return {
        "labels": len(labels),
        "confirmed": confirmed,
        "rejected": rejected,
        "class_balance": round(confirmed / len(labels), 6) if labels else 0.0,
        "censored_open_cases": evaluation.censoring["censored"],
        "censoring_rate": round(
            evaluation.censoring["censored"] / total_cases if total_cases else 0.0, 6
        ),
        "duplicate_label_ids": duplicates,
        "delay_minutes": {
            "min": min(delays) if delays else 0,
            "max": max(delays) if delays else 0,
            "mean": round(sum(delays) / len(delays), 6) if delays else 0.0,
        },
        "label_timing_source": "detection_time_plus_configured_delay",
        "arms_degenerate": evaluation.arms_degenerate,
        "result_valid": evaluation.result_valid,
        "hypotheses": (
            [
                "Arms are identical by construction; no learning lift can be claimed.",
                "The demo cell is underpowered for a label-quality conclusion.",
            ]
            if evaluation.arms_degenerate
            else ["Arms differ; inspect per-arm labels and censoring before any claim."]
        ),
        "note": "No truth or future information is used to generate the labels.",
    }


def build_learning_report(evaluation: LearningEvaluation) -> dict[str, Any]:
    body = evaluation.to_dict()
    body["manifest"] = {
        "protocol_hash": evaluation.protocol.protocol_hash(),
        "learning_policy_hash": evaluation.learning_policy.config_hash,
        "detection_holdout": "sealed",
        "detection_holdout_read": evaluation.detection_holdout_read,
        "holdout_opened": evaluation.holdout_opened,
        "bootstrap_seed": evaluation.protocol.bootstrap_seed,
        "bootstrap_resamples": evaluation.protocol.bootstrap_resamples,
    }
    body["label_diagnostics"] = label_diagnostics(evaluation)
    body["report_hash"] = sha256_hex(canonical_json(body))
    return body


def _markdown(report: dict[str, Any]) -> str:
    lines = [
        "# IMMUNE Phase 6 Learning Report",
        "",
        f"- Dataset: `{report['dataset_id']}`",
        f"- Run: `{report['run_id']}`",
        f"- Split: `{report['split']}`",
        f"- Protocol hash: `{report['manifest']['protocol_hash']}`",
        f"- Learning policy: `{report['learning_policy_version']}` "
        f"(`{report['learning_policy_hash']}`)",
        f"- Detection holdout read: {report['manifest']['detection_holdout_read']}",
        f"- Learning holdout opened: {report['manifest']['holdout_opened']}",
        f"- Non-degenerate arms: {not report['non_degeneracy']['degenerate']} "
        f"(result valid: {report['non_degeneracy']['valid']})",
        "",
        "## Labels",
        "",
        f"- Labels: {report['label_counts']['total']} "
        f"(confirmed {report['label_counts']['confirmed']}, "
        f"rejected {report['label_counts']['rejected']})",
        f"- Censored open cases: {report['censoring']['censored']}",
        f"- Label window: delay {report['protocol']['label_delay_minutes']} minutes, "
        f"missing rate {report['protocol']['missing_label_rate']}",
        "",
        "## Arms",
        "",
        "| Arm | Precision | Recall | Labels | Fitness | Cost fitness | Brier |",
        "|---|---|---|---|---|---|---|",
    ]
    for arm in report["arms"]:
        lines.append(
            f"| {arm['name']} | {arm['precision']} | {arm['recall']} | {arm['labels']} | "
            f"{arm['fitness']} | {arm['cost_fitness']} | {arm['brier']} |"
        )
    lines.extend(
        [
            "",
            "Phase 6 does not retrain detectors. The learning-on and frozen arms therefore "
            "share detection precision and recall by construction; promotion of threshold "
            "candidates affects a later replay, not this report. If the arms are identical, "
            "the result is explicitly marked degenerate and invalid, not reported as a lift.",
            "",
            "## Negative control",
            "",
            f"- Method: {report['negative_control']['method']}",
            f"- Fitness: {report['negative_control']['fitness']}",
            f"- Note: {report['negative_control'].get('note', '')}",
            "",
            "## Random audits and IPW",
            "",
            f"- Frame source: {report['audits']['frame_source']}",
            f"- Frame: {report['audits']['frame_size']} "
            f"(detected-case comparison: {report['audits']['detected_frame_size']})",
            f"- Planned samples: {report['audits']['planned']}",
            f"- Budget samples: {report['audits']['budget_samples']}",
            f"- IPW recall: {report['audits']['ipw']['recall']} "
            f"[{report['audits']['ipw']['recall_lower']}-"
            f"{report['audits']['ipw']['recall_upper']}]",
            f"- Labelled: {report['audits']['ipw']['labelled']}; "
            f"censored: {report['audits']['ipw']['censored']}",
            f"- Effective sample size: {report['audits']['ipw']['effective_sample_size']}",
            "",
            "## Limitations",
            "",
            "- The demo audit frame is derived from detected case geography, so it is not a",
            "  production sampling frame; the estimator itself is tested on a known population.",
            "- The learning holdout stays sealed unless explicitly opened under the committed",
            "  protocol; the detection holdout remains sealed for Phase 7.",
            "- Promotions are threshold candidates only; no detector family was retrained.",
            "",
        ]
    )
    return "\n".join(lines)


def write_learning_report(evaluation: LearningEvaluation, *, out_root: Path) -> dict[str, Path]:
    directory = out_root / "reports" / "learning" / evaluation.run_id
    directory.mkdir(parents=True, exist_ok=True)
    report = build_learning_report(evaluation)
    json_path = directory / REPORT_JSON
    markdown_path = directory / REPORT_MARKDOWN
    manifest_path = directory / REPORT_MANIFEST
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(_markdown(report), encoding="utf-8")
    manifest_path.write_text(
        json.dumps(report["manifest"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {
        "json": json_path,
        "markdown": markdown_path,
        "manifest": manifest_path,
    }


__all__ = [
    "REPORT_JSON",
    "REPORT_MANIFEST",
    "REPORT_MARKDOWN",
    "build_learning_report",
    "write_learning_report",
]

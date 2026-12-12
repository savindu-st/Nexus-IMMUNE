"""Pooled Phase 7 statistics, gates and report writers (STAT1-STAT8).

An ``ArmEvaluation`` is one cell's case-level result. Pooling sums the counts, keeps the
episode/case values needed for the two-level cluster bootstrap, and reports the observed
design effect against the planning value. Gates are explicit: a missing check is
``not_run``, never ``pass``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any

from immune.application.canonical import canonical_json
from immune.eval.stats import (
    Interval,
    design_effect,
    holm_bonferroni,
    two_level_cluster_bootstrap_interval,
    wilson_interval,
)

POOLED_JSON = "pooled.json"
POOLED_MARKDOWN = "pooled.md"
GATES_JSON = "gates.json"
CAMPAIGN_MANIFEST_JSON = "campaign_manifest.json"


def _p(values: Sequence[int], fraction: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(float(value), 6)


@dataclass(frozen=True, slots=True)
class ArmEvaluation:
    section: str
    run_id: str
    seed: int
    arm: str
    true_positives: int
    false_positives: int
    false_negatives: int
    unresolved_cases: int
    superseded_cases: int
    data_gap_cases: int
    total_cases: int
    total_episodes: int
    alarms: int
    cases: int
    brier: float
    ece: float
    brier_samples: int
    latency_ms: tuple[int, ...]
    precision_values: tuple[float, ...]
    precision_clusters: tuple[str, ...]
    recall_values: tuple[float, ...]
    recall_clusters: tuple[str, ...]
    archetypes: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    evidence_complete: int = 0
    evidence_total: int = 0
    variant: str | None = None

    @property
    def precision(self) -> float:
        denominator = self.true_positives + self.false_positives + self.unresolved_cases
        return self.true_positives / denominator if denominator else 0.0

    @property
    def precision_excluding_unresolved(self) -> float:
        denominator = self.true_positives + self.false_positives
        return self.true_positives / denominator if denominator else 0.0

    @property
    def recall(self) -> float:
        return self.true_positives / self.total_episodes if self.total_episodes else 0.0

    @property
    def precision_if_unresolved_tp(self) -> float:
        denominator = self.true_positives + self.false_positives + self.unresolved_cases
        return (self.true_positives + self.unresolved_cases) / denominator if denominator else 0.0

    @property
    def unresolved_rate(self) -> float:
        denominator = self.true_positives + self.false_positives + self.unresolved_cases
        return self.unresolved_cases / denominator if denominator else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "section": self.section,
            "run_id": self.run_id,
            "seed": self.seed,
            "arm": self.arm,
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            "unresolved_cases": self.unresolved_cases,
            "superseded_cases": self.superseded_cases,
            "data_gap_cases": self.data_gap_cases,
            "total_cases": self.total_cases,
            "total_episodes": self.total_episodes,
            "alarms": self.alarms,
            "cases": self.cases,
            "precision": _rounded(self.precision),
            "precision_excluding_unresolved": _rounded(self.precision_excluding_unresolved),
            "precision_if_unresolved_fp": _rounded(self.precision),
            "precision_if_unresolved_tp": _rounded(self.precision_if_unresolved_tp),
            "unresolved_rate": _rounded(self.unresolved_rate),
            "recall": _rounded(self.recall),
            "brier": _rounded(self.brier),
            "ece": _rounded(self.ece),
            "latency_p50_ms": _p(self.latency_ms, 0.5),
            "latency_p95_ms": _p(self.latency_ms, 0.95),
            "evidence": {
                "complete": self.evidence_complete,
                "total": self.evidence_total,
            },
            "archetypes": {key: dict(value) for key, value in sorted(self.archetypes.items())},
            "variant": self.variant,
        }


@dataclass(frozen=True, slots=True)
class PooledMetrics:
    scope: str
    total_cases: int
    total_episodes: int
    true_positives: int
    false_positives: int
    false_negatives: int
    unresolved_cases: int
    superseded_cases: int
    data_gap_cases: int
    precision: float
    precision_excluding_unresolved: float
    recall: float
    precision_wilson: Interval
    recall_wilson: Interval
    precision_cluster: Interval
    recall_cluster: Interval
    precision_design_effect: float
    recall_design_effect: float
    precision_effective_sample: float
    recall_effective_sample: float
    planning_design_effect: float
    latency_p50_ms: int
    latency_p95_ms: int
    brier: float
    ece: float
    per_run: tuple[Mapping[str, Any], ...]
    per_archetype: Mapping[str, Mapping[str, Any]]
    evidence_complete: int
    evidence_total: int
    cell_count: int

    @property
    def underpowered(self) -> bool:
        return (
            self.precision_design_effect > self.planning_design_effect
            or self.recall_design_effect > self.planning_design_effect
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "total_cases": self.total_cases,
            "total_episodes": self.total_episodes,
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            "unresolved_cases": self.unresolved_cases,
            "superseded_cases": self.superseded_cases,
            "data_gap_cases": self.data_gap_cases,
            "precision": _rounded(self.precision),
            "precision_excluding_unresolved": _rounded(self.precision_excluding_unresolved),
            "precision_if_unresolved_fp": _rounded(self.precision),
            "precision_if_unresolved_tp": _rounded(
                (self.true_positives + self.unresolved_cases)
                / max(
                    1,
                    self.true_positives + self.false_positives + self.unresolved_cases,
                )
            ),
            "unresolved_rate": _rounded(
                self.unresolved_cases
                / max(
                    1,
                    self.true_positives + self.false_positives + self.unresolved_cases,
                )
            ),
            "recall": _rounded(self.recall),
            "precision_wilson": {
                "low": _rounded(self.precision_wilson.low),
                "high": _rounded(self.precision_wilson.high),
                "method": self.precision_wilson.method,
            },
            "recall_wilson": {
                "low": _rounded(self.recall_wilson.low),
                "high": _rounded(self.recall_wilson.high),
                "method": self.recall_wilson.method,
            },
            "precision_interval": {
                "low": _rounded(self.precision_cluster.low),
                "high": _rounded(self.precision_cluster.high),
                "method": self.precision_cluster.method,
            },
            "recall_interval": {
                "low": _rounded(self.recall_cluster.low),
                "high": _rounded(self.recall_cluster.high),
                "method": self.recall_cluster.method,
            },
            "precision_design_effect": _rounded(self.precision_design_effect),
            "recall_design_effect": _rounded(self.recall_design_effect),
            "precision_effective_sample": _rounded(self.precision_effective_sample),
            "recall_effective_sample": _rounded(self.recall_effective_sample),
            "planning_design_effect": _rounded(self.planning_design_effect),
            "underpowered": self.underpowered,
            "latency_p50_ms": self.latency_p50_ms,
            "latency_p95_ms": self.latency_p95_ms,
            "brier": _rounded(self.brier),
            "ece": _rounded(self.ece),
            "per_run": [dict(row) for row in self.per_run],
            "per_archetype": {
                key: dict(value) for key, value in sorted(self.per_archetype.items())
            },
            "evidence": {
                "complete": self.evidence_complete,
                "total": self.evidence_total,
            },
            "cell_count": self.cell_count,
        }


def pool_arms(
    evaluations: Sequence[ArmEvaluation],
    *,
    scope: str = "injection_only",
    planning_design_effect: float = 1.5,
    bootstrap_resamples: int = 2000,
    bootstrap_seed: int = 7,
) -> PooledMetrics:
    if not evaluations:
        empty = Interval(0.0, 1.0)
        return PooledMetrics(
            scope=scope,
            total_cases=0,
            total_episodes=0,
            true_positives=0,
            false_positives=0,
            false_negatives=0,
            unresolved_cases=0,
            superseded_cases=0,
            data_gap_cases=0,
            precision=0.0,
            precision_excluding_unresolved=0.0,
            recall=0.0,
            precision_wilson=empty,
            recall_wilson=empty,
            precision_cluster=empty,
            recall_cluster=empty,
            precision_design_effect=1.0,
            recall_design_effect=1.0,
            precision_effective_sample=0.0,
            recall_effective_sample=0.0,
            planning_design_effect=planning_design_effect,
            latency_p50_ms=0,
            latency_p95_ms=0,
            brier=0.0,
            ece=0.0,
            per_run=(),
            per_archetype={},
            evidence_complete=0,
            evidence_total=0,
            cell_count=0,
        )
    true_positives = sum(row.true_positives for row in evaluations)
    false_positives = sum(row.false_positives for row in evaluations)
    false_negatives = sum(row.false_negatives for row in evaluations)
    unresolved = sum(row.unresolved_cases for row in evaluations)
    total_cases = sum(row.total_cases for row in evaluations)
    total_episodes = sum(row.total_episodes for row in evaluations)
    denominator = true_positives + false_positives + unresolved
    precision = true_positives / denominator if denominator else 0.0
    precision_resolved_denominator = true_positives + false_positives
    precision_resolved = (
        true_positives / precision_resolved_denominator if precision_resolved_denominator else 0.0
    )
    recall = true_positives / total_episodes if total_episodes else 0.0
    precision_values: list[float] = []
    precision_clusters: list[str] = []
    recall_values: list[float] = []
    recall_clusters: list[str] = []
    run_ids: list[str] = []
    latencies: list[int] = []
    for row in evaluations:
        precision_values.extend(row.precision_values)
        precision_clusters.extend(row.precision_clusters)
        recall_values.extend(row.recall_values)
        recall_clusters.extend(row.recall_clusters)
        run_ids.extend([row.run_id] * len(row.precision_values))
        latencies.extend(int(value) for value in row.latency_ms)
    precision_cluster = (
        two_level_cluster_bootstrap_interval(
            precision_values,
            run_ids,
            precision_clusters,
            seed=bootstrap_seed,
            resamples=bootstrap_resamples,
        )
        if precision_values
        else Interval(0.0, 1.0, "two_level_cluster_bootstrap")
    )
    recall_cluster = (
        two_level_cluster_bootstrap_interval(
            recall_values,
            [row.run_id for row in evaluations for _ in row.recall_values],
            recall_clusters,
            seed=bootstrap_seed,
            resamples=bootstrap_resamples,
        )
        if recall_values
        else Interval(0.0, 1.0, "two_level_cluster_bootstrap")
    )
    precision_deff, precision_ess, _ = design_effect(precision_values, precision_clusters)
    recall_deff, recall_ess, _ = design_effect(recall_values, recall_clusters)
    brier_samples = sum(row.brier_samples for row in evaluations)
    brier = (
        sum(row.brier * row.brier_samples for row in evaluations) / brier_samples
        if brier_samples
        else 0.0
    )
    ece = (
        sum(row.ece * row.brier_samples for row in evaluations) / brier_samples
        if brier_samples
        else 0.0
    )
    per_run = tuple(
        {
            "run_id": row.run_id,
            "seed": row.seed,
            "true_positives": row.true_positives,
            "false_positives": row.false_positives,
            "false_negatives": row.false_negatives,
            "unresolved_cases": row.unresolved_cases,
            "precision": _rounded(row.precision),
            "recall": _rounded(row.recall),
        }
        for row in evaluations
    )
    archetypes: dict[str, dict[str, Any]] = {}
    for row in evaluations:
        for name, values in row.archetypes.items():
            target = archetypes.setdefault(
                name,
                {
                    "cases": 0,
                    "matched_cases": 0,
                    "episodes": 0,
                    "matched_episodes": 0,
                },
            )
            for key in ("cases", "matched_cases", "episodes", "matched_episodes"):
                target[key] = int(target[key]) + int(values.get(key, 0))
    for _name, values in archetypes.items():
        cases = int(values["cases"])
        episodes = int(values["episodes"])
        values["precision"] = round(int(values["matched_cases"]) / cases, 6) if cases else 0.0
        values["recall"] = round(int(values["matched_episodes"]) / episodes, 6) if episodes else 0.0
        values["gated"] = episodes >= 30
    return PooledMetrics(
        scope=scope,
        total_cases=total_cases,
        total_episodes=total_episodes,
        true_positives=true_positives,
        false_positives=false_positives,
        false_negatives=false_negatives,
        unresolved_cases=unresolved,
        superseded_cases=sum(row.superseded_cases for row in evaluations),
        data_gap_cases=sum(row.data_gap_cases for row in evaluations),
        precision=precision,
        precision_excluding_unresolved=precision_resolved,
        recall=recall,
        precision_wilson=wilson_interval(true_positives, denominator)
        if denominator
        else Interval(0.0, 1.0),
        recall_wilson=wilson_interval(true_positives, total_episodes)
        if total_episodes
        else Interval(0.0, 1.0),
        precision_cluster=precision_cluster,
        recall_cluster=recall_cluster,
        precision_design_effect=precision_deff,
        recall_design_effect=recall_deff,
        precision_effective_sample=precision_ess,
        recall_effective_sample=recall_ess,
        planning_design_effect=planning_design_effect,
        latency_p50_ms=_p(latencies, 0.5),
        latency_p95_ms=_p(latencies, 0.95),
        brier=brier,
        ece=ece,
        per_run=per_run,
        per_archetype=archetypes,
        evidence_complete=sum(row.evidence_complete for row in evaluations),
        evidence_total=sum(row.evidence_total for row in evaluations),
        cell_count=len(evaluations),
    )


@dataclass(frozen=True, slots=True)
class Gate:
    name: str
    status: str
    point: float | None
    threshold: float | None
    low: float | None = None
    high: float | None = None
    reason: str = ""
    detail: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in {"pass", "fail", "finding", "not_run"}:
            raise ValueError(f"invalid gate status: {self.status}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "point": _rounded(self.point),
            "threshold": _rounded(self.threshold),
            "low": _rounded(self.low),
            "high": _rounded(self.high),
            "reason": self.reason,
            "detail": dict(self.detail),
        }


def _compare_min(value: float | None, threshold: float, *, name: str) -> Gate:
    if value is None:
        return Gate(name, "not_run", None, threshold, reason="metric_not_available")
    return Gate(
        name,
        "pass" if value >= threshold else "fail",
        value,
        threshold,
        reason="meets_threshold" if value >= threshold else "below_threshold",
    )


def build_gates(
    *,
    protocol: Mapping[str, Any],
    primary: PooledMetrics | None,
    calibration: Mapping[str, Any] | None = None,
    shift: Mapping[str, Any] | None = None,
    controls: Mapping[str, Any] | None = None,
    triage: Mapping[str, Any] | None = None,
    chaos: Mapping[str, Any] | None = None,
    recovery: Mapping[str, Any] | None = None,
    performance: Mapping[str, Any] | None = None,
    reproducibility: Mapping[str, Any] | None = None,
    safety: Mapping[str, Any] | None = None,
    learning: Mapping[str, Any] | None = None,
    ablation: Mapping[str, Any] | None = None,
) -> tuple[Gate, ...]:
    primary_gate = protocol.get("primary_gate", {})
    recall_gate = protocol.get("recall_gate", {})
    latency_gate = protocol.get("latency_gate", {})
    gates: list[Gate] = []
    if primary is None:
        gates.append(
            Gate(
                "primary_precision",
                "not_run",
                None,
                float(primary_gate.get("point_estimate_min", 0.8)),
                reason="holdout_not_run",
            )
        )
        gates.append(
            Gate(
                "recall",
                "not_run",
                None,
                float(recall_gate.get("frozen_value", 0.5)),
                reason="holdout_not_run",
            )
        )
        gates.append(
            Gate(
                "detection_latency",
                "not_run",
                None,
                float(latency_gate.get("median_hours_max", 24)),
                reason="holdout_not_run",
            )
        )
        gates.append(
            Gate(
                "design_effect",
                "not_run",
                None,
                float(primary_gate.get("design_effect_planning", 1.5)),
                reason="holdout_not_run",
            )
        )
    else:
        gates.append(
            _compare_min(
                primary.precision,
                float(primary_gate.get("point_estimate_min", 0.8)),
                name="primary_precision",
            )
        )
        gates.append(
            _compare_min(
                primary.recall,
                float(recall_gate.get("frozen_value", 0.5)),
                name="recall",
            )
        )
        median_hours = primary.latency_p50_ms / 3_600_000.0
        gates.append(
            Gate(
                "detection_latency",
                "pass"
                if median_hours < float(latency_gate.get("median_hours_max", 24))
                else "fail",
                median_hours,
                float(latency_gate.get("median_hours_max", 24)),
                high=primary.latency_p95_ms / 3_600_000.0,
                reason="median_latency_under_limit"
                if median_hours < float(latency_gate.get("median_hours_max", 24))
                else "median_latency_over_limit",
            )
        )
        planning = float(primary_gate.get("design_effect_planning", 1.5))
        observed = max(primary.precision_design_effect, primary.recall_design_effect)
        gates.append(
            Gate(
                "design_effect",
                "finding" if observed > planning else "pass",
                observed,
                planning,
                reason="underpowered_for_planning_value"
                if observed > planning
                else "at_or_below_planning_value",
                detail={
                    "precision_deff": _rounded(primary.precision_design_effect),
                    "recall_deff": _rounded(primary.recall_design_effect),
                    "precision_ess": _rounded(primary.precision_effective_sample),
                    "recall_ess": _rounded(primary.recall_effective_sample),
                },
            )
        )
    if calibration is None:
        gates.append(Gate("calibration_brier", "not_run", None, None, reason="holdout_not_run"))
    else:
        calibrated = calibration.get("calibrated_brier")
        uncalibrated = calibration.get("uncalibrated_brier")
        if calibrated is None or uncalibrated is None:
            gates.append(
                Gate("calibration_brier", "not_run", None, None, reason="metric_not_available")
            )
        else:
            passed = float(calibrated) <= float(uncalibrated) + 1e-9
            gates.append(
                Gate(
                    "calibration_brier",
                    "pass" if passed else "fail",
                    float(calibrated),
                    float(uncalibrated),
                    reason="no_worse_than_uncalibrated" if passed else "worse_than_uncalibrated",
                )
            )
    count_gate = protocol.get("count_efficiency_gate", {})
    if triage is None:
        gates.append(
            Gate(
                "count_efficiency",
                "not_run",
                None,
                float(count_gate.get("relative_value_gain_min", 0.1)),
                reason="triage_not_run",
            )
        )
    else:
        point = triage.get("relative_value_gain")
        low = triage.get("ci_low")
        if point is None or low is None:
            gates.append(
                Gate(
                    "count_efficiency",
                    "not_run",
                    None,
                    float(count_gate.get("relative_value_gain_min", 0.1)),
                    reason="metric_not_available",
                )
            )
        else:
            passed = float(point) >= float(
                count_gate.get("relative_value_gain_min", 0.1)
            ) and float(low) > float(count_gate.get("ci_lower_bound_min", 0))
            gates.append(
                Gate(
                    "count_efficiency",
                    "pass" if passed else "fail",
                    float(point),
                    float(count_gate.get("relative_value_gain_min", 0.1)),
                    low=float(low),
                    reason="value_gain_meets_threshold" if passed else "value_gain_below_threshold",
                )
            )
    shift_gate = protocol.get("distribution_shift", {})
    if shift is None:
        gates.append(
            Gate(
                "distribution_shift",
                "not_run",
                None,
                float(shift_gate.get("max_precision_drop", 0.1)),
                reason="shift_not_run",
            )
        )
    else:
        precision_drop = shift.get("precision_drop")
        recall_drop = shift.get("recall_drop")
        if precision_drop is None or recall_drop is None:
            gates.append(
                Gate(
                    "distribution_shift",
                    "not_run",
                    None,
                    float(shift_gate.get("max_precision_drop", 0.1)),
                    reason="metric_not_available",
                )
            )
        else:
            max_precision = float(shift_gate.get("max_precision_drop", 0.1))
            max_recall = float(shift_gate.get("max_recall_drop", 0.15))
            passed = float(precision_drop) <= max_precision and float(recall_drop) <= max_recall
            gates.append(
                Gate(
                    "distribution_shift",
                    "pass" if passed else "finding",
                    float(precision_drop),
                    max_precision,
                    high=float(recall_drop),
                    reason="within_shift_limits"
                    if passed
                    else "shift_exceeds_pre_registered_limit",
                    detail={"max_recall_drop": max_recall},
                )
            )
    if controls is None:
        gates.append(Gate("negative_controls", "not_run", None, None, reason="controls_not_run"))
    else:
        beaten = [name for name, row in controls.items() if row.get("beats_primary")]
        gates.append(
            Gate(
                "negative_controls",
                "finding" if beaten else "pass",
                None,
                None,
                reason="control_beats_primary" if beaten else "controls_do_not_beat_primary",
                detail={"controls": sorted(controls), "beaten_by": sorted(beaten)},
            )
        )
    if _ablation_ok(ablation):
        gates.append(
            Gate(
                "ablations",
                "pass",
                None,
                None,
                reason="holm_adjusted_ablation_reported",
                detail={"arms": sorted((ablation or {}).get("arms", {}))},
            )
        )
    else:
        gates.append(Gate("ablations", "not_run", None, None, reason="ablation_not_run"))
    if learning is None:
        gates.append(
            Gate("learning_scale", "not_run", None, None, reason="learning_holdout_not_opened")
        )
    else:
        gates.append(
            Gate(
                "learning_scale",
                "pass" if learning.get("reported") else "finding",
                None,
                None,
                reason=str(learning.get("reason", "learning_report_present")),
                detail={"exploratory": bool(learning.get("exploratory", False))},
            )
        )
    gates.append(_evidence_gate("stress_chaos", chaos, "chaos_not_run"))
    gates.append(_evidence_gate("archive_recovery", recovery, "recovery_not_run"))
    if performance is None:
        gates.append(Gate("performance", "not_run", None, 600.0, reason="performance_not_measured"))
    else:
        seconds = performance.get("seconds")
        if seconds is None:
            gates.append(
                Gate("performance", "not_run", None, 600.0, reason="performance_not_measured")
            )
        else:
            passed = float(seconds) <= 600.0
            gates.append(
                Gate(
                    "performance",
                    "pass" if passed else "finding",
                    float(seconds),
                    600.0,
                    reason="within_budget" if passed else "measured_finding_above_budget",
                    detail={"memory_mb": performance.get("memory_mb")},
                )
            )
    if reproducibility is None:
        gates.append(Gate("reproducibility", "not_run", None, None, reason="replay_not_verified"))
    else:
        passed = bool(reproducibility.get("replay_equal")) and bool(
            reproducibility.get("manifest_written")
        )
        gates.append(
            Gate(
                "reproducibility",
                "pass" if passed else "fail",
                None,
                None,
                reason="two_replays_equal" if passed else "replay_mismatch_or_manifest_missing",
                detail=dict(reproducibility),
            )
        )
    if safety is None:
        gates.append(Gate("safety", "not_run", None, None, reason="safety_not_measured"))
    else:
        passed = (
            bool(safety.get("zero_unapproved_writes"))
            and bool(safety.get("evidence_complete"))
            and not safety.get("identifier_violations")
        )
        gates.append(
            Gate(
                "safety",
                "pass" if passed else "fail",
                None,
                None,
                reason="zero_unapproved_writes_and_complete_evidence"
                if passed
                else "safety_violation",
                detail=dict(safety),
            )
        )
    gates.append(
        Gate(
            "truth_isolation",
            "pass" if safety is not None and safety.get("truth_isolation") else "not_run",
            None,
            None,
            reason="truth_denied_to_engine"
            if safety is not None and safety.get("truth_isolation")
            else "truth_isolation_not_measured",
        )
    )
    return tuple(gates)


def _ablation_ok(ablation: Mapping[str, Any] | None) -> bool:
    if not ablation:
        return False
    arms = ablation.get("arms")
    adjustment = ablation.get("multiplicity")
    return bool(arms) and bool(adjustment)


def _evidence_gate(name: str, evidence: Mapping[str, Any] | None, missing_reason: str) -> Gate:
    if evidence is None:
        return Gate(name, "not_run", None, None, reason=missing_reason)
    status = str(evidence.get("status", "not_run"))
    if status not in {"pass", "fail", "finding", "not_run"}:
        status = "not_run"
    return Gate(
        name,
        status,
        None,
        None,
        reason=str(evidence.get("reason", status)),
        detail={key: value for key, value in evidence.items() if key not in {"status", "reason"}},
    )


def _markdown(
    *,
    scope: str,
    pooled: PooledMetrics,
    arms: Mapping[str, PooledMetrics],
    gates: Sequence[Gate],
    shift: Mapping[str, Any] | None,
    controls: Mapping[str, Any] | None,
    holdout: bool,
) -> str:
    lines = [
        "# IMMUNE Phase 7 Pooled Report",
        "",
        f"- Scope: `{scope}`",
        f"- Holdout read: **{'yes' if holdout else 'no'}**",
        f"- Cells: {pooled.cell_count}",
        f"- True positives / false positives / false negatives / unresolved: "
        f"{pooled.true_positives} / {pooled.false_positives} / {pooled.false_negatives} / "
        f"{pooled.unresolved_cases}",
        "",
        "## Primary metrics",
        "",
        "| Metric | Point | Wilson 95% | Two-level cluster 95% |",
        "|---|---|---|---|",
        (
            f"| Precision | {pooled.precision:.3f} | "
            f"{pooled.precision_wilson.low:.3f}-{pooled.precision_wilson.high:.3f} | "
            f"{pooled.precision_cluster.low:.3f}-{pooled.precision_cluster.high:.3f} |"
        ),
        (
            f"| Recall | {pooled.recall:.3f} | "
            f"{pooled.recall_wilson.low:.3f}-{pooled.recall_wilson.high:.3f} | "
            f"{pooled.recall_cluster.low:.3f}-{pooled.recall_cluster.high:.3f} |"
        ),
        "",
        f"- Design effect (precision): {pooled.precision_design_effect:.3f}; "
        f"effective n: {pooled.precision_effective_sample:.1f}",
        f"- Design effect (recall): {pooled.recall_design_effect:.3f}; "
        f"effective n: {pooled.recall_effective_sample:.1f}",
        f"- Planning design effect: {pooled.planning_design_effect:.3f}",
        f"- Underpowered: {'yes' if pooled.underpowered else 'no'}",
        f"- Median latency: {pooled.latency_p50_ms / 3_600_000.0:.3f} h; "
        f"p90: {pooled.latency_p95_ms / 3_600_000.0:.3f} h",
        f"- Brier: {pooled.brier:.3f}; ECE: {pooled.ece:.3f}",
        "",
        "## Arms",
        "",
        "| Arm | Precision | Recall | TP | FP | FN | Unresolved |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, arm in sorted(arms.items()):
        lines.append(
            f"| {name} | {arm.precision:.3f} | {arm.recall:.3f} | {arm.true_positives} "
            f"| {arm.false_positives} | {arm.false_negatives} | {arm.unresolved_cases} |"
        )
    lines.extend(
        [
            "",
            "## Per-archetype",
            "",
            "| Archetype | Episodes | Matched | Recall | Cases | Matched | Precision |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for name, row in sorted(pooled.per_archetype.items()):
        lines.append(
            f"| {name} | {row['episodes']} | {row['matched_episodes']} "
            f"| {row['recall']:.3f} | {row['cases']} | {row['matched_cases']} "
            f"| {row['precision']:.3f} |"
        )
    lines.extend(
        [
            "",
            "## Gates",
            "",
            "| Gate | Status | Point | Threshold | Reason |",
            "|---|---|---|---|---|",
        ]
    )
    for gate in gates:
        lines.append(
            f"| {gate.name} | {gate.status} | {_fmt(gate.point)} | {_fmt(gate.threshold)} "
            f"| {gate.reason} |"
        )
    if shift is not None:
        lines.extend(
            [
                "",
                "## Distribution shift",
                "",
                f"- Precision drop: {_fmt(shift.get('precision_drop'))}",
                f"- Recall drop: {_fmt(shift.get('recall_drop'))}",
            ]
        )
    if controls is not None:
        lines.extend(["", "## Negative controls", ""])
        for name, row in sorted(controls.items()):
            lines.append(f"- `{name}`: {json.dumps(row, sort_keys=True)}")
    lines.extend(
        [
            "",
            "Generated by `immune-eval campaign`; the Markdown is never hand-edited.",
            "Reports contain no operator, employee, user or device identifiers.",
            "",
        ]
    )
    return "\n".join(lines)


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.4f}"


def write_pooled_report(
    *,
    out_dir: Path,
    scope: str,
    pooled: PooledMetrics,
    arms: Mapping[str, PooledMetrics],
    gates: Sequence[Gate],
    shift: Mapping[str, Any] | None,
    controls: Mapping[str, Any] | None,
    holdout: bool,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "version": "phase7-pooled.v1",
        "scope": scope,
        "holdout_read": holdout,
        "primary": pooled.to_dict(),
        "arms": {name: value.to_dict() for name, value in sorted(arms.items())},
        "gates": [gate.to_dict() for gate in gates],
        "shift": dict(shift) if shift is not None else None,
        "negative_controls": dict(controls) if controls is not None else None,
    }
    if extra:
        payload.update(extra)
    pooled_bytes = canonical_json(payload)
    (out_dir / POOLED_JSON).write_bytes(pooled_bytes + b"\n")
    (out_dir / GATES_JSON).write_bytes(canonical_json([gate.to_dict() for gate in gates]) + b"\n")
    (out_dir / POOLED_MARKDOWN).write_text(
        _markdown(
            scope=scope,
            pooled=pooled,
            arms=arms,
            gates=gates,
            shift=shift,
            controls=controls,
            holdout=holdout,
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "pooled": out_dir / POOLED_JSON,
        "gates": out_dir / GATES_JSON,
        "markdown": out_dir / POOLED_MARKDOWN,
    }


def holm_ablation(
    p_values: Mapping[str, float],
    *,
    alpha: float = 0.05,
) -> dict[str, Any]:
    result = holm_bonferroni(p_values, alpha=alpha)
    return {
        "method": result.method,
        "alpha": result.alpha,
        "adjusted": dict(result.adjusted),
        "rejected": dict(result.rejected),
    }


def median_hours(latency_ms: Sequence[int]) -> float:
    return (median(latency_ms) / 3_600_000.0) if latency_ms else 0.0


__all__ = [
    "CAMPAIGN_MANIFEST_JSON",
    "GATES_JSON",
    "POOLED_JSON",
    "POOLED_MARKDOWN",
    "ArmEvaluation",
    "Gate",
    "PooledMetrics",
    "build_gates",
    "holm_ablation",
    "median_hours",
    "pool_arms",
    "write_pooled_report",
]

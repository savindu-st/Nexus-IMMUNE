"""Case-level precision, recall, latency and uncertainty (Phase 3, MAT4-MAT7)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from immune.domain.evaluation import Episode, EvaluationCase, TolerancePolicy
from immune.eval.matcher import (
    MatchTable,
    case_family_matches_archetype,
    match_cases,
)
from immune.eval.stats import (
    DEFAULT_RESAMPLES,
    Interval,
    cluster_bootstrap_interval,
    wilson_interval,
)


def _p(values: Sequence[int], fraction: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


@dataclass(frozen=True, slots=True)
class ScopeMetrics:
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
    latency_p50_ms: int
    latency_p95_ms: int
    precision_interval: Interval
    recall_interval: Interval

    @property
    def precision_if_unresolved_fp(self) -> float:
        """Primary precision already treats every unresolved case as not-TP."""
        denominator = self.true_positives + self.false_positives + self.unresolved_cases
        return self.true_positives / denominator if denominator else 0.0

    @property
    def precision_if_unresolved_tp(self) -> float:
        """Upper sensitivity bound: every unresolved case would be a true positive."""
        denominator = self.true_positives + self.false_positives + self.unresolved_cases
        return (self.true_positives + self.unresolved_cases) / denominator if denominator else 0.0

    @property
    def unresolved_rate(self) -> float:
        denominator = self.true_positives + self.false_positives + self.unresolved_cases
        return self.unresolved_cases / denominator if denominator else 0.0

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
            "precision": round(self.precision, 6),
            "precision_excluding_unresolved": round(self.precision_excluding_unresolved, 6),
            "precision_if_unresolved_fp": round(self.precision_if_unresolved_fp, 6),
            "precision_if_unresolved_tp": round(self.precision_if_unresolved_tp, 6),
            "unresolved_rate": round(self.unresolved_rate, 6),
            "recall": round(self.recall, 6),
            "latency_p50_ms": self.latency_p50_ms,
            "latency_p95_ms": self.latency_p95_ms,
            "precision_interval": {
                "low": round(self.precision_interval.low, 6),
                "high": round(self.precision_interval.high, 6),
                "method": self.precision_interval.method,
            },
            "recall_interval": {
                "low": round(self.recall_interval.low, 6),
                "high": round(self.recall_interval.high, 6),
                "method": self.recall_interval.method,
            },
        }


@dataclass(frozen=True, slots=True)
class ArchetypeMetrics:
    archetype: str
    cases: int
    matched_cases: int
    episodes: int
    matched_episodes: int
    precision: float
    recall: float
    precision_interval: Interval
    recall_interval: Interval

    def to_dict(self) -> dict[str, Any]:
        return {
            "archetype": self.archetype,
            "cases": self.cases,
            "matched_cases": self.matched_cases,
            "episodes": self.episodes,
            "matched_episodes": self.matched_episodes,
            "precision": round(self.precision, 6),
            "recall": round(self.recall, 6),
            "precision_interval": {
                "low": round(self.precision_interval.low, 6),
                "high": round(self.precision_interval.high, 6),
                "method": self.precision_interval.method,
            },
            "recall_interval": {
                "low": round(self.recall_interval.low, 6),
                "high": round(self.recall_interval.high, 6),
                "method": self.recall_interval.method,
            },
        }


@dataclass(frozen=True, slots=True)
class ScopeEvaluation:
    metrics: ScopeMetrics
    table: MatchTable


@dataclass(frozen=True, slots=True)
class EvaluationMetrics:
    injection_only: ScopeEvaluation
    all_truth: ScopeEvaluation
    by_archetype: Mapping[str, ArchetypeMetrics]
    provisional_cases: int
    promoted_cases: int
    superseded_cases: int
    data_gap_cases: int
    bootstrap_seed: int
    bootstrap_resamples: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "injection_only": self.injection_only.metrics.to_dict(),
            "all_truth": self.all_truth.metrics.to_dict(),
            "by_archetype": {
                key: value.to_dict() for key, value in sorted(self.by_archetype.items())
            },
            "provisional": {
                "provisional": self.provisional_cases,
                "promoted": self.promoted_cases,
                "superseded": self.superseded_cases,
            },
            "data_gap_cases": self.data_gap_cases,
            "intervals": {
                "method": "wilson+cluster_bootstrap",
                "seed": self.bootstrap_seed,
                "resamples": self.bootstrap_resamples,
            },
        }


def _eligible_cases(cases: tuple[EvaluationCase, ...]) -> list[EvaluationCase]:
    return [case for case in cases if not case.superseded and case.archetype_family != "data_gap"]


def compute_scope(
    *,
    scope: str,
    cases: tuple[EvaluationCase, ...],
    episodes: tuple[Episode, ...],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    bootstrap_seed: int,
    bootstrap_resamples: int = DEFAULT_RESAMPLES,
) -> ScopeEvaluation:
    table = match_cases(cases, episodes, tolerances, zones)
    eligible = _eligible_cases(cases)
    matched_case_ids = table.matched_case_ids
    matched_episode_ids = table.matched_episode_ids
    unresolved = {
        case.case_id
        for case in eligible
        if case.unresolved and case.case_id not in matched_case_ids
    }
    resolved_unmatched = [
        case.case_id
        for case in eligible
        if case.case_id not in matched_case_ids and not case.unresolved
    ]
    true_positives = len(table.matches)
    false_positives = len(resolved_unmatched)
    false_negatives = max(0, len(episodes) - len(matched_episode_ids))
    denominator_primary = true_positives + false_positives + len(unresolved)
    denominator_resolved = true_positives + false_positives
    precision = true_positives / denominator_primary if denominator_primary else 0.0
    precision_resolved = true_positives / denominator_resolved if denominator_resolved else 0.0
    recall = true_positives / len(episodes) if episodes else 0.0
    latencies = [match.latency_ms for match in table.matches]
    metrics = ScopeMetrics(
        scope=scope,
        total_cases=len(eligible),
        total_episodes=len(episodes),
        true_positives=true_positives,
        false_positives=false_positives,
        false_negatives=false_negatives,
        unresolved_cases=len(unresolved),
        superseded_cases=len(table.superseded_case_ids),
        data_gap_cases=len(table.data_gap_case_ids),
        precision=precision,
        precision_excluding_unresolved=precision_resolved,
        recall=recall,
        latency_p50_ms=_p(latencies, 0.5),
        latency_p95_ms=_p(latencies, 0.95),
        precision_interval=(
            wilson_interval(true_positives, denominator_primary)
            if denominator_primary
            else Interval(0.0, 1.0)
        ),
        recall_interval=(
            wilson_interval(len(matched_episode_ids), len(episodes))
            if episodes
            else Interval(0.0, 1.0)
        ),
    )
    # The bootstrap is computed for the report but the scalar primary interval stays
    # Wilson, as pre-registered. The cluster intervals are produced separately.
    del bootstrap_resamples
    return ScopeEvaluation(metrics=metrics, table=table)


def matched_episode_for(table: MatchTable, case_id: Any) -> Any:
    for match in table.matches:
        if match.case_id == case_id:
            return match.episode_id
    return None


def compute_evaluation_metrics(
    *,
    cases: tuple[EvaluationCase, ...],
    episodes: tuple[Episode, ...],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    bootstrap_seed: int = 7,
    bootstrap_resamples: int = DEFAULT_RESAMPLES,
) -> EvaluationMetrics:
    injection_episodes = tuple(episode for episode in episodes if episode.injection_id is not None)
    injection_only = compute_scope(
        scope="injection_only",
        cases=cases,
        episodes=injection_episodes,
        tolerances=tolerances,
        zones=zones,
        bootstrap_seed=bootstrap_seed,
        bootstrap_resamples=bootstrap_resamples,
    )
    all_truth = compute_scope(
        scope="all_truth",
        cases=cases,
        episodes=episodes,
        tolerances=tolerances,
        zones=zones,
        bootstrap_seed=bootstrap_seed,
        bootstrap_resamples=bootstrap_resamples,
    )
    by_archetype: dict[str, ArchetypeMetrics] = {}
    eligible = _eligible_cases(cases)
    for archetype_name in sorted({episode.archetype.value for episode in episodes}):
        archetype_episodes = tuple(
            episode for episode in episodes if episode.archetype.value == archetype_name
        )
        archetype_enum = archetype_episodes[0].archetype
        archetype_cases = tuple(
            case
            for case in cases
            if case_family_matches_archetype(case.archetype_family, archetype_enum)
        )
        scoped = compute_scope(
            scope=f"archetype:{archetype_name}",
            cases=archetype_cases,
            episodes=archetype_episodes,
            tolerances=tolerances,
            zones=zones,
            bootstrap_seed=bootstrap_seed,
            bootstrap_resamples=bootstrap_resamples,
        )
        matched = scoped.table.matched_case_ids
        by_archetype[archetype_name] = ArchetypeMetrics(
            archetype=archetype_name,
            cases=len(_eligible_cases(archetype_cases)),
            matched_cases=len(matched),
            episodes=len(archetype_episodes),
            matched_episodes=len(scoped.table.matched_episode_ids),
            precision=scoped.metrics.precision,
            recall=scoped.metrics.recall,
            precision_interval=scoped.metrics.precision_interval,
            recall_interval=scoped.metrics.recall_interval,
        )
    return EvaluationMetrics(
        injection_only=injection_only,
        all_truth=all_truth,
        by_archetype=by_archetype,
        provisional_cases=sum(1 for case in eligible if case.provisional),
        promoted_cases=sum(1 for case in cases if not case.provisional and not case.superseded),
        superseded_cases=sum(1 for case in cases if case.superseded),
        data_gap_cases=sum(1 for case in cases if case.archetype_family == "data_gap"),
        bootstrap_seed=bootstrap_seed,
        bootstrap_resamples=bootstrap_resamples,
    )


def cluster_intervals(
    metrics: EvaluationMetrics,
    *,
    cases: tuple[EvaluationCase, ...],
    episodes: tuple[Episode, ...],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    seed: int,
    resamples: int,
) -> dict[str, dict[str, float]]:
    """Cluster-bootstrap intervals by episode for recall and by case for precision."""
    injection_episodes = tuple(episode for episode in episodes if episode.injection_id is not None)
    result: dict[str, dict[str, float]] = {}
    for name, scoped_episodes in (
        ("injection_only", injection_episodes),
        ("all_truth", episodes),
    ):
        table = match_cases(cases, scoped_episodes, tolerances, zones)
        matched_cases = table.matched_case_ids
        matched_episodes = table.matched_episode_ids
        eligible = _eligible_cases(cases)
        precision_values = [1.0 if case.case_id in matched_cases else 0.0 for case in eligible]
        precision_clusters = [
            str(matched_episode_for(table, case.case_id) or case.case_id) for case in eligible
        ]
        recall_values = [
            1.0 if episode.episode_id in matched_episodes else 0.0 for episode in scoped_episodes
        ]
        recall_clusters = [str(episode.episode_id) for episode in scoped_episodes]
        precision_interval = cluster_bootstrap_interval(
            precision_values, precision_clusters, seed=seed, resamples=resamples
        )
        recall_interval = cluster_bootstrap_interval(
            recall_values, recall_clusters, seed=seed, resamples=resamples
        )
        result[name] = {
            "precision_low": round(precision_interval.low, 6),
            "precision_high": round(precision_interval.high, 6),
            "recall_low": round(recall_interval.low, 6),
            "recall_high": round(recall_interval.high, 6),
        }
    return result


__all__ = [
    "ArchetypeMetrics",
    "EvaluationMetrics",
    "ScopeEvaluation",
    "ScopeMetrics",
    "cluster_intervals",
    "compute_evaluation_metrics",
    "compute_scope",
]

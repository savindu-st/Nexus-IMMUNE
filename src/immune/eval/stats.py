"""Intervals, design effects and multiplicity for Phase 3/7 reports (MAT7, STAT2-STAT5).

Intervals cover sampling variation inside the simulator, not simulator misspecification.
All randomness is seeded and the seed/resample count is recorded in the report manifest.

Phase 7 adds the two-level cluster bootstrap (runs then clusters within a run), the
observed design effect and effective sample size, and Holm-Bonferroni adjustment. The
Phase 3 helpers are unchanged so their golden report values stay stable.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

DEFAULT_Z = 1.959963984540054
DEFAULT_RESAMPLES = 1000


@dataclass(frozen=True, slots=True)
class Interval:
    low: float
    high: float
    method: str = "wilson"


def wilson_interval(successes: int, total: int, *, z: float = DEFAULT_Z) -> Interval:
    if total <= 0:
        return Interval(0.0, 1.0, "wilson")
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
    return Interval(max(0.0, centre - margin), min(1.0, centre + margin), "wilson")


def _percentile(values: np.ndarray, q: float) -> float:
    return float(np.percentile(values, q))


def cluster_bootstrap_interval(
    values: Sequence[float],
    clusters: Sequence[str],
    *,
    seed: int,
    resamples: int = DEFAULT_RESAMPLES,
) -> Interval:
    """Percentile bootstrap resampling whole clusters (episode or case)."""
    if not values or len(values) != len(clusters):
        return Interval(0.0, 1.0, "cluster_bootstrap")
    grouped: dict[str, list[float]] = {}
    for value, cluster in zip(values, clusters, strict=True):
        grouped.setdefault(cluster, []).append(float(value))
    keys = sorted(grouped)
    if not keys:
        return Interval(0.0, 1.0, "cluster_bootstrap")
    arrays = [np.asarray(grouped[key], dtype=float) for key in keys]
    rng = np.random.default_rng(seed)
    means = np.empty(resamples, dtype=float)
    for index in range(resamples):
        choice = rng.integers(0, len(keys), size=len(keys))
        sample = np.concatenate([arrays[int(position)] for position in choice])
        means[index] = float(sample.mean())
    return Interval(
        max(0.0, _percentile(means, 2.5)),
        min(1.0, _percentile(means, 97.5)),
        "cluster_bootstrap",
    )


def bootstrap_mean_interval(
    values: Sequence[float],
    *,
    seed: int,
    resamples: int = DEFAULT_RESAMPLES,
) -> Interval:
    if not values:
        return Interval(0.0, 0.0, "bootstrap")
    array = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    indexes = rng.integers(0, len(array), size=(resamples, len(array)))
    means = array[indexes].mean(axis=1)
    return Interval(
        _percentile(means, 2.5),
        _percentile(means, 97.5),
        "bootstrap",
    )


def wilson_for_rate(numerator: int, denominator: int) -> Interval:
    return wilson_interval(numerator, denominator)


def two_level_cluster_bootstrap_interval(
    values: Sequence[float],
    run_ids: Sequence[str],
    clusters: Sequence[str],
    *,
    seed: int,
    resamples: int = DEFAULT_RESAMPLES,
) -> Interval:
    """Percentile bootstrap that resamples runs first, then clusters within each run.

    The run is the independent replication unit; the cluster is the episode (recall) or
    matched episode / unmatched case (precision). Resampling runs captures run-to-run
    variation and stops a single large run from pretending to be many independent samples.
    """
    if not values or not (len(values) == len(run_ids) == len(clusters)):
        return Interval(0.0, 1.0, "two_level_cluster_bootstrap")
    grouped: dict[str, dict[str, list[float]]] = {}
    for value, run_id, cluster in zip(values, run_ids, clusters, strict=True):
        grouped.setdefault(str(run_id), {}).setdefault(str(cluster), []).append(float(value))
    run_keys = sorted(grouped)
    if not run_keys:
        return Interval(0.0, 1.0, "two_level_cluster_bootstrap")
    prepared = {
        run_id: (
            tuple(sorted(grouped[run_id])),
            tuple(np.asarray(grouped[run_id][key], dtype=float) for key in sorted(grouped[run_id])),
        )
        for run_id in run_keys
    }
    rng = np.random.default_rng(seed)
    means = np.empty(resamples, dtype=float)
    all_values = np.asarray(values, dtype=float)
    fallback = float(all_values.mean())
    for index in range(resamples):
        selected_runs = rng.integers(0, len(run_keys), size=len(run_keys))
        chunks: list[np.ndarray] = []
        for position in selected_runs:
            keys, arrays = prepared[run_keys[int(position)]]
            selected_clusters = rng.integers(0, len(keys), size=len(keys))
            chunks.extend(arrays[int(cluster)] for cluster in selected_clusters)
        means[index] = float(np.concatenate(chunks).mean()) if chunks else fallback
    return Interval(
        max(0.0, _percentile(means, 2.5)),
        min(1.0, _percentile(means, 97.5)),
        "two_level_cluster_bootstrap",
    )


def _wilson_variance(successes: int, total: int) -> float:
    interval = wilson_interval(successes, total)
    half_width = (interval.high - interval.low) / 2.0
    variance = (half_width / DEFAULT_Z) ** 2
    return variance if variance > 0 else 1.0 / max(4, 4 * total)


def design_effect(
    values: Sequence[float],
    clusters: Sequence[str],
) -> tuple[float, float, int]:
    """Return ``(deff, n_eff, n)`` for a 0/1 outcome clustered by episode or case.

    ``deff = var_cluster / var_srs`` where ``var_srs`` is ``p(1-p)/n`` (the Wilson
    variance is used at the 0/1 boundary). The cluster variance is the standard
    one-stage estimator that accounts for unequal cluster sizes. A result above the
    planning value means the nominal sample size overstates the independent information.
    """
    if not values or len(values) != len(clusters):
        return 1.0, 0, 0
    n = len(values)
    successes = sum(1 for value in values if float(value) >= 0.5)
    p = successes / n
    grouped: dict[str, list[float]] = {}
    for value, cluster in zip(values, clusters, strict=True):
        grouped.setdefault(str(cluster), []).append(float(value))
    cluster_count = len(grouped)
    if cluster_count <= 1:
        return (float(n), 1.0, n) if n else (1.0, 0, 0)
    cluster_means = [sum(members) / len(members) for members in grouped.values()]
    cluster_sizes = [len(members) for members in grouped.values()]
    weighted = [size * mean for size, mean in zip(cluster_sizes, cluster_means, strict=True)]
    cluster_mean = sum(weighted) / n
    variance_cluster = (
        cluster_count
        / (cluster_count - 1)
        * sum(
            size * size * (mean - cluster_mean) ** 2
            for size, mean in zip(cluster_sizes, cluster_means, strict=True)
        )
        / (n * n)
    )
    variance_srs = _wilson_variance(successes, n) if p <= 0.0 or p >= 1.0 else p * (1.0 - p) / n
    if variance_srs <= 0:
        variance_srs = _wilson_variance(successes, n)
    deff = variance_cluster / variance_srs if variance_srs > 0 else 1.0
    if not math.isfinite(deff) or deff <= 0:
        deff = 1.0
    return deff, (n / deff if deff > 0 else float(n)), n


@dataclass(frozen=True, slots=True)
class HolmResult:
    alpha: float
    adjusted: Mapping[str, float]
    rejected: Mapping[str, bool]
    method: str = "holm_bonferroni"

    def to_dict(self) -> dict[str, object]:
        return {
            "method": self.method,
            "alpha": self.alpha,
            "adjusted": {key: round(value, 12) for key, value in self.adjusted.items()},
            "rejected": dict(self.rejected),
        }


def holm_bonferroni(
    p_values: Mapping[str, float],
    *,
    alpha: float = 0.05,
) -> HolmResult:
    """Holm-Bonferroni step-down adjustment over a pre-registered family of tests.

    The primary gate is a single test and is not passed here. Ties are broken by the
    metric name so the order, and therefore the report, is deterministic.
    """
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must be in (0,1)")
    ordered = sorted(
        ((name, float(value)) for name, value in p_values.items()),
        key=lambda item: (item[1], item[0]),
    )
    count = len(ordered)
    adjusted: dict[str, float] = {}
    rejected: dict[str, bool] = {}
    running = 0.0
    for index, (name, value) in enumerate(ordered):
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"p-value for {name} must be in [0,1]")
        running = max(running, min(1.0, value * (count - index)))
        adjusted[name] = running
        rejected[name] = running <= alpha
    return HolmResult(alpha=alpha, adjusted=adjusted, rejected=rejected)


__all__ = [
    "DEFAULT_RESAMPLES",
    "HolmResult",
    "Interval",
    "bootstrap_mean_interval",
    "cluster_bootstrap_interval",
    "design_effect",
    "holm_bonferroni",
    "two_level_cluster_bootstrap_interval",
    "wilson_for_rate",
    "wilson_interval",
]

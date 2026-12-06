"""Wilson and cluster-bootstrap intervals for Phase 3 reports (MAT7).

Intervals cover sampling variation inside the simulator, not simulator misspecification.
All randomness is seeded and the seed/resample count is recorded in the report manifest.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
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


__all__ = [
    "DEFAULT_RESAMPLES",
    "Interval",
    "bootstrap_mean_interval",
    "cluster_bootstrap_interval",
    "wilson_for_rate",
    "wilson_interval",
]

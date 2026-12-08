"""Deterministic candidate generation and shadow gates (Phase 6, REG2-REG3).

Candidates are scalar threshold jitters seeded from the checkpoint coordinates. No active
artifact is ever mutated: a candidate gets a new content-addressed manifest and a new ID.
Floating point is avoided in record values; randomness comes from SHA-256 bytes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from uuid import UUID, uuid5

from immune.domain.ids import SIMULATED_EVENT_NAMESPACE
from immune.domain.learning import (
    SCALE,
    ZERO,
    CandidateDecision,
    CandidateMutation,
    CandidateReason,
    CheckpointPolicy,
    count_fitness,
)

LEARNING_NAMESPACE = uuid5(SIMULATED_EVENT_NAMESPACE, "learning")
BASIS_POINTS = Decimal(10_000)


def seed_for(
    *,
    run_id: str,
    day: date,
    family: str,
    base_artifact_id: str,
    policy_version: str,
    checkpoint_seed: int,
    index: int = 0,
) -> int:
    body = "|".join(
        (
            run_id,
            day.isoformat(),
            family,
            base_artifact_id,
            policy_version,
            str(checkpoint_seed),
            str(index),
        )
    )
    digest = hashlib.sha256(body.encode("utf-8")).digest()
    # Keep seeds inside the RFC 8785 safe-integer domain so they can be hashed verbatim.
    return int.from_bytes(digest[:8], "big") % (2**31 - 1)


def _basis_points(seed: int, index: int) -> int:
    # Deterministic in [-1000, 1000] basis points (i.e. +/-10%).
    return (seed + index * 7919) % 2001 - 1000


def jitter_threshold(
    base_threshold: Decimal,
    *,
    jitter_pct: Decimal,
    seed: int,
    index: int = 0,
) -> tuple[Decimal, Decimal]:
    """Return ``(new_threshold, delta)`` quantized to six places, clamped to [0, 1]."""
    max_delta = jitter_pct * BASIS_POINTS
    basis = Decimal(_basis_points(seed, index))
    delta = (base_threshold * basis / BASIS_POINTS).quantize(SCALE, rounding=ROUND_HALF_EVEN)
    if abs(delta) > max_delta:
        delta = max_delta if delta > ZERO else -max_delta
    new_threshold = (base_threshold + delta).quantize(SCALE, rounding=ROUND_HALF_EVEN)
    if new_threshold < ZERO:
        new_threshold = ZERO
    if new_threshold > Decimal("1"):
        new_threshold = Decimal("1")
    return new_threshold, delta


def generate_mutations(
    *,
    run_id: str,
    day: date,
    family: str,
    base_artifact_id: str,
    base_threshold: Decimal,
    policy_version: str,
    policy: CheckpointPolicy,
    manifest_factory: Callable[[Decimal, int], Any],
) -> tuple[CandidateMutation, ...]:
    """Generate at most ``max_candidates`` deterministic threshold mutations."""
    mutations: list[CandidateMutation] = []
    seen: set[Decimal] = set()
    for index in range(policy.max_candidates):
        seed = seed_for(
            run_id=run_id,
            day=day,
            family=family,
            base_artifact_id=base_artifact_id,
            policy_version=policy_version,
            checkpoint_seed=policy.seed,
            index=index,
        )
        threshold, delta = jitter_threshold(
            base_threshold,
            jitter_pct=policy.threshold_jitter_pct,
            seed=seed,
            index=index,
        )
        if threshold in seen:
            continue
        seen.add(threshold)
        manifest = manifest_factory(threshold, seed)
        mutations.append(
            CandidateMutation(
                family=family,
                base_artifact_id=base_artifact_id,
                candidate_artifact_id=manifest.artifact_id,
                threshold=threshold,
                delta=delta,
                seed=seed,
            )
        )
    return tuple(mutations)


@dataclass(frozen=True, slots=True)
class ShadowLabel:
    score: Decimal
    positive: bool
    value_at_risk_cents: int = 0
    false_positive_cents: int = 0


@dataclass(frozen=True, slots=True)
class ShadowMetrics:
    support: int
    tp: int
    fp: int
    fitness: Decimal
    cost_fitness: Decimal
    false_positive_rate: Decimal
    compute_seconds: Decimal

    def canonical_dict(self) -> dict[str, object]:
        return {
            "support": self.support,
            "tp": self.tp,
            "fp": self.fp,
            "fitness": f"{self.fitness:f}",
            "cost_fitness": f"{self.cost_fitness:f}",
            "false_positive_rate": f"{self.false_positive_rate:f}",
            "compute_seconds": f"{self.compute_seconds:f}",
        }


def shadow_evaluate(
    labels: Sequence[ShadowLabel],
    *,
    threshold: Decimal,
    prior_tp: int,
    prior_fp: int,
    cost_prior_cents: int,
    compute_seconds: Decimal,
) -> ShadowMetrics:
    """Evaluate a threshold candidate on labels available at the checkpoint boundary."""
    tp = 0
    fp = 0
    true_negatives = 0
    value_tp = 0
    value_fp = 0
    for label in labels:
        predicted = label.score >= threshold
        if predicted and label.positive:
            tp += 1
            value_tp += label.value_at_risk_cents
        elif predicted:
            fp += 1
            value_fp += label.false_positive_cents
        elif not label.positive:
            true_negatives += 1
    negatives = fp + true_negatives
    fpr = (
        (Decimal(fp) / Decimal(negatives)).quantize(SCALE, rounding=ROUND_HALF_EVEN)
        if negatives
        else ZERO
    )
    return ShadowMetrics(
        support=len(labels),
        tp=tp,
        fp=fp,
        fitness=count_fitness(tp, fp, prior_tp=prior_tp, prior_fp=prior_fp),
        cost_fitness=(
            (Decimal(value_tp + cost_prior_cents) / Decimal(value_tp + value_fp + cost_prior_cents))
            if value_tp + value_fp + cost_prior_cents
            else ZERO
        ).quantize(SCALE, rounding=ROUND_HALF_EVEN),
        false_positive_rate=fpr,
        compute_seconds=compute_seconds.quantize(SCALE, rounding=ROUND_HALF_EVEN),
    )


def gate_candidate(
    metrics: ShadowMetrics,
    *,
    policy: CheckpointPolicy,
    active_fitness: Decimal,
    active_support: int,
) -> tuple[CandidateDecision, CandidateReason]:
    """Return the enumerated decision for one shadow-evaluated candidate."""
    if metrics.support < policy.min_support or active_support < policy.min_support:
        return CandidateDecision.REJECTED, CandidateReason.LOW_SUPPORT
    if metrics.compute_seconds > policy.compute_cap_seconds:
        return CandidateDecision.REJECTED, CandidateReason.COMPUTE_CAP
    if metrics.false_positive_rate > policy.max_false_positive_rate:
        return CandidateDecision.REJECTED, CandidateReason.FALSE_POSITIVE_BUDGET
    if metrics.fitness < active_fitness + policy.fitness_margin:
        return CandidateDecision.REJECTED, CandidateReason.FITNESS_MARGIN
    return CandidateDecision.PROMOTED, CandidateReason.PASSED


def candidate_id_for(checkpoint_id: UUID, family: str, candidate_artifact_id: str) -> UUID:
    return uuid5(
        LEARNING_NAMESPACE,
        f"candidate:{checkpoint_id}:{family}:{candidate_artifact_id}",
    )


def checkpoint_id_for(run_id: str, day: date) -> UUID:
    return uuid5(LEARNING_NAMESPACE, f"checkpoint:{run_id}:{day.isoformat()}")


__all__ = [
    "BASIS_POINTS",
    "LEARNING_NAMESPACE",
    "ShadowLabel",
    "ShadowMetrics",
    "candidate_id_for",
    "checkpoint_id_for",
    "gate_candidate",
    "generate_mutations",
    "jitter_threshold",
    "seed_for",
    "shadow_evaluate",
]

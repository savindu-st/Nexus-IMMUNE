"""Risk-stratified random audits and the IPW estimator (Phase 6, AUD1-AUD7).

The sampling frame is independent of alarms: every eligible location appears once, and a
location with no alarm gets the explicit ``unflagged`` archetype stratum. Selection
probabilities are recorded per stratum. Open audits are censored, never labelled negative.

Audit labels are separate records. They are never joined into case TP/FP or case precision.
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from uuid import UUID, uuid5

from immune.domain.ids import SIMULATED_EVENT_NAMESPACE
from immune.domain.learning import (
    ONE,
    ZERO,
    AuditFrameLocation,
    AuditPolicy,
    IPWEstimate,
)

AUDIT_NAMESPACE = uuid5(SIMULATED_EVENT_NAMESPACE, "audit_sample")
QUANTUM = Decimal("0.000001")


@dataclass(frozen=True, slots=True)
class AuditPlanItem:
    location: AuditFrameLocation
    selection_probability: Decimal
    frame_size: int
    selected: int


def audit_sample_id_for(run_id: str, shift_key: str, gtin: str, location_key: str) -> UUID:
    return uuid5(AUDIT_NAMESPACE, f"{run_id}:{shift_key}:{gtin}:{location_key}")


def _stratum_groups(
    frame: Sequence[AuditFrameLocation],
) -> dict[str, list[AuditFrameLocation]]:
    groups: dict[str, list[AuditFrameLocation]] = defaultdict(list)
    for location in frame:
        groups[location.stratum().key()].append(location)
    for rows in groups.values():
        rows.sort(key=lambda item: (item.gtin, item.location_key))
    return dict(sorted(groups.items()))


def _allocate(counts: Mapping[str, int], total: int, minimum: int) -> dict[str, int]:
    """Allocate proportionally with a minimum per stratum and a hard frame cap."""
    allocation = {key: 0 for key in counts}
    remaining = total
    # Minimum per stratum first, in stable key order.
    for key in sorted(counts):
        if remaining <= 0:
            break
        take = min(counts[key], minimum, remaining)
        allocation[key] += take
        remaining -= take
    # Proportional allocation by largest remainder.
    if remaining > 0:
        population = sum(counts.values())
        if population > 0:
            exact = {
                key: Decimal(remaining) * Decimal(counts[key]) / Decimal(population)
                for key in counts
            }
            for key in counts:
                take = min(counts[key] - allocation[key], int(exact[key]))
                if take > 0:
                    allocation[key] += take
                    remaining -= take
            # Distribute the rounding remainder deterministically.
            for key in sorted(counts, key=lambda item: (-(exact[item] % 1), item)):
                if remaining <= 0:
                    break
                if allocation[key] < counts[key]:
                    allocation[key] += 1
                    remaining -= 1
    return allocation


def plan_audits(
    *,
    run_id: str,
    shift_key: str,
    frame: Sequence[AuditFrameLocation],
    budget_samples: int,
    policy: AuditPolicy,
) -> tuple[AuditPlanItem, ...]:
    """Return the deterministic stratified sample for a shift.

    The PRNG is seeded by ``(run_id, shift_key, policy.seed)``. Selection probability is
    ``n_h / N_h`` and is recorded for every selected location.
    """
    if budget_samples < 0:
        raise ValueError("budget_samples must be non-negative")
    groups = _stratum_groups(frame)
    counts = {key: len(rows) for key, rows in groups.items()}
    allocation = _allocate(counts, min(budget_samples, len(frame)), policy.min_per_stratum)
    seed_body = f"{run_id}:{shift_key}:{policy.seed}"
    seed = int.from_bytes(seed_body.encode("utf-8")[:8], "big")
    selected: list[AuditPlanItem] = []
    for stratum_key in sorted(groups):
        rows = groups[stratum_key]
        take = allocation[stratum_key]
        if take <= 0:
            continue
        probability = (Decimal(take) / Decimal(len(rows))).quantize(
            QUANTUM, rounding=ROUND_HALF_EVEN
        )
        # Include the stratum key in the generator so one stratum's sample cannot shift
        # another's, and the plan is stable when strata are added.
        rng = random.Random(f"{seed}:{stratum_key}")
        chosen = sorted(rng.sample(rows, take), key=lambda item: (item.gtin, item.location_key))
        for location in chosen:
            selected.append(
                AuditPlanItem(
                    location=location,
                    selection_probability=probability,
                    frame_size=len(rows),
                    selected=take,
                )
            )
    selected.sort(key=lambda item: (item.location.gtin, item.location.location_key))
    return tuple(selected)


def audit_budget_samples(
    *,
    controller_minutes: int,
    audit_reserve_share: Decimal,
    minutes_per_count: int,
) -> int:
    reserve_minutes = Decimal(controller_minutes) * audit_reserve_share
    return int(reserve_minutes // Decimal(minutes_per_count))


def due_at_for(selected_at: datetime, *, policy: AuditPolicy) -> datetime:
    return selected_at + timedelta(minutes=policy.minutes_per_count * 60)


@dataclass(frozen=True, slots=True)
class AuditObservation:
    stratum_key: str
    selection_probability: Decimal
    frame_size: int
    indicator: int | None
    calibrated_probability: Decimal | None = None


def _estimate(observations: Sequence[AuditObservation]) -> tuple[Decimal, Decimal | None, Decimal]:
    weights = [
        Decimal(1) / item.selection_probability
        for item in observations
        if item.indicator is not None and item.selection_probability > ZERO
    ]
    tp_hat = sum(weights, ZERO)
    if tp_hat <= ZERO:
        return ZERO, None, ZERO
    weight_square = sum((weight * weight for weight in weights), ZERO)
    ess = (tp_hat * tp_hat / weight_square) if weight_square > ZERO else ZERO
    brier_numerator = ZERO
    brier_weight = ZERO
    for item in observations:
        if item.indicator is None or item.selection_probability <= ZERO:
            continue
        probability = item.calibrated_probability
        if probability is None:
            continue
        weight = Decimal(1) / item.selection_probability
        error = probability - Decimal(item.indicator)
        brier_numerator += weight * error * error
        brier_weight += weight
    brier = brier_numerator / brier_weight if brier_weight > ZERO else None
    return tp_hat, brier, ess


def ipw_estimate(
    *,
    observations: Sequence[AuditObservation],
    detected_true_positives: int,
    policy: AuditPolicy,
    seed: int | None = None,
    frame_size: int | None = None,
) -> IPWEstimate:
    """Estimate recall with inverse-probability weighting and a cluster bootstrap CI."""
    if detected_true_positives < 0:
        raise ValueError("detected_true_positives must be non-negative")
    selected = len(observations)
    labelled = sum(1 for item in observations if item.indicator is not None)
    censored = selected - labelled
    total_frame = (
        frame_size
        if frame_size is not None
        else sum({item.stratum_key: item.frame_size for item in observations}.values())
    )
    zero_probability = tuple(
        sorted({item.stratum_key for item in observations if item.selection_probability <= ZERO})
    )
    strata: list[Mapping[str, object]] = []
    by_stratum: dict[str, list[AuditObservation]] = defaultdict(list)
    for item in observations:
        by_stratum[item.stratum_key].append(item)
    for key in sorted(by_stratum):
        rows = by_stratum[key]
        strata.append(
            {
                "stratum": key,
                "frame_size": rows[0].frame_size,
                "selected": len(rows),
                "selection_probability": f"{rows[0].selection_probability:f}",
                "labelled": sum(1 for item in rows if item.indicator is not None),
                "censored": sum(1 for item in rows if item.indicator is None),
            }
        )
    usable = [
        item
        for item in observations
        if item.indicator is not None and item.selection_probability > ZERO
    ]
    tp_hat, brier, ess = _estimate(usable)
    if tp_hat <= ZERO:
        return IPWEstimate(
            frame_size=total_frame,
            selected=selected,
            labelled=labelled,
            censored=censored,
            detected_true_positives=detected_true_positives,
            estimated_true_positives=None,
            recall=None,
            recall_lower=None,
            recall_upper=None,
            weighted_brier=None,
            effective_sample_size=ZERO,
            strata=tuple(strata),
            zero_probability_strata=zero_probability,
            reason="zero_estimated_true_positives",
        )
    recall = (Decimal(detected_true_positives) / tp_hat).quantize(QUANTUM, rounding=ROUND_HALF_EVEN)
    # The weighted denominator can be below the detected count in a small or degenerate
    # frame; recall is a proportion and is clipped rather than published above one.
    if recall > ONE:
        recall = ONE
    lower, upper = _cluster_bootstrap(
        usable,
        detected_true_positives=detected_true_positives,
        policy=policy,
        seed=seed if seed is not None else policy.seed,
    )
    return IPWEstimate(
        frame_size=total_frame,
        selected=selected,
        labelled=labelled,
        censored=censored,
        detected_true_positives=detected_true_positives,
        estimated_true_positives=tp_hat.quantize(QUANTUM, rounding=ROUND_HALF_EVEN),
        recall=recall,
        recall_lower=lower,
        recall_upper=upper,
        weighted_brier=(
            brier.quantize(QUANTUM, rounding=ROUND_HALF_EVEN) if brier is not None else None
        ),
        effective_sample_size=ess.quantize(QUANTUM, rounding=ROUND_HALF_EVEN),
        strata=tuple(strata),
        zero_probability_strata=zero_probability,
    )


def _cluster_bootstrap(
    observations: Sequence[AuditObservation],
    *,
    detected_true_positives: int,
    policy: AuditPolicy,
    seed: int,
) -> tuple[Decimal | None, Decimal | None]:
    """Percentile bootstrap by stratum cluster; deterministic for a fixed seed."""
    by_stratum: dict[str, list[AuditObservation]] = defaultdict(list)
    for item in observations:
        by_stratum[item.stratum_key].append(item)
    clusters = [rows for _, rows in sorted(by_stratum.items())]
    if not clusters:
        return None, None
    rng = random.Random(seed)
    estimates: list[float] = []
    for _ in range(policy.bootstrap_resamples):
        drawn = [clusters[rng.randrange(len(clusters))] for _ in range(len(clusters))]
        total = 0.0
        for cluster in drawn:
            for item in cluster:
                if item.indicator is not None and item.selection_probability > ZERO:
                    total += float(item.indicator) / float(item.selection_probability)
        if total > 0:
            estimates.append(min(1.0, detected_true_positives / total))
    if not estimates:
        return None, None
    estimates.sort()

    def percentile(fraction: float) -> float:
        index = int(fraction * (len(estimates) - 1))
        return estimates[index]

    return (
        Decimal(str(percentile(0.025))).quantize(QUANTUM, rounding=ROUND_HALF_EVEN),
        Decimal(str(percentile(0.975))).quantize(QUANTUM, rounding=ROUND_HALF_EVEN),
    )


__all__ = [
    "AUDIT_NAMESPACE",
    "AuditObservation",
    "AuditPlanItem",
    "audit_budget_samples",
    "audit_sample_id_for",
    "due_at_for",
    "ipw_estimate",
    "plan_audits",
]

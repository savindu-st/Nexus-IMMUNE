"""Pure fitness and calibration helpers (Phase 6, FIT1-FIT5).

The application service composes these functions with repositories; nothing here touches
storage, YAML or the wall clock.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal

from immune.domain.learning import (
    SCALE,
    CalibrationStat,
    CreditAward,
    CreditRole,
    FitnessPolicy,
    FitnessRecord,
    cost_fitness,
    count_fitness,
)


def update_fitness(
    record: FitnessRecord | None,
    award: CreditAward,
    *,
    run_id: str,
    value_at_risk_cents: int,
    false_positive_cents: int,
    at: datetime,
) -> FitnessRecord:
    """Apply one attribution award to a fitness aggregate.

    Only the winner (``highest_pi``) changes fitness. Contributors are reported in
    ``learning.credit`` but leave the aggregate untouched.
    """
    current = record or FitnessRecord(
        run_id=run_id,
        family=award.family,
        artifact_id=award.artifact_id,
    )
    if award.role is not CreditRole.HIGHEST_PI:
        return current
    updated = current.with_credit(
        award,
        value_at_risk_cents=value_at_risk_cents,
        false_positive_cents=false_positive_cents,
        at=at,
    )
    if updated is current:
        return current
    return replace(updated, version=current.version + 1)


def fitness_summary(record: FitnessRecord, policy: FitnessPolicy) -> dict[str, object]:
    fitness = count_fitness(
        record.tp, record.fp, prior_tp=policy.prior_tp, prior_fp=policy.prior_fp
    )
    cost = cost_fitness(
        record.value_tp_cents, record.value_fp_cents, prior_cents=policy.cost_prior_cents
    )
    return {
        "run_id": record.run_id,
        "family": record.family,
        "artifact_id": record.artifact_id,
        "tp": record.tp,
        "fp": record.fp,
        "support": record.support,
        "excluded": record.excluded,
        "excluded_inconclusive": record.excluded_inconclusive,
        "excluded_duplicate": record.excluded_duplicate,
        "excluded_superseded": record.excluded_superseded,
        "value_tp_cents": record.value_tp_cents,
        "value_fp_cents": record.value_fp_cents,
        "fitness": f"{fitness:f}",
        "cost_fitness": f"{cost:f}",
        "version": record.version,
    }


def calibration_bin(probability: Decimal, bins: int = 10) -> int:
    """Map a probability to ``[0, bins-1]`` using deterministic decimal arithmetic."""
    if bins < 1:
        raise ValueError("bins must be >= 1")
    scaled = int((probability * Decimal(bins)).to_integral_value(rounding=ROUND_HALF_EVEN))
    return min(bins - 1, max(0, scaled))


def update_calibration(
    rows: Sequence[CalibrationStat],
    *,
    run_id: str,
    family: str,
    artifact_id: str,
    probability: Decimal,
    positive: bool,
    bins: int = 10,
) -> CalibrationStat:
    """Increment one calibration bin and return only the changed row.

    Returning only the changed row keeps the PostgreSQL version guard valid: unchanged rows
    are not re-upserted with the same version.
    """
    index = calibration_bin(probability, bins)
    lower = (Decimal(index) / Decimal(bins)).quantize(SCALE, rounding=ROUND_HALF_EVEN)
    upper = (Decimal(index + 1) / Decimal(bins)).quantize(SCALE, rounding=ROUND_HALF_EVEN)
    for row in rows:
        if (
            row.run_id == run_id
            and row.family == family
            and row.artifact_id == artifact_id
            and row.bin_index == index
        ):
            return replace(
                row,
                positives=row.positives + (1 if positive else 0),
                negatives=row.negatives + (0 if positive else 1),
                version=row.version + 1,
            )
    return CalibrationStat(
        run_id=run_id,
        family=family,
        artifact_id=artifact_id,
        bin_index=index,
        lower=lower,
        upper=upper,
        positives=1 if positive else 0,
        negatives=0 if positive else 1,
    )


__all__ = [
    "calibration_bin",
    "fitness_summary",
    "update_calibration",
    "update_fitness",
]

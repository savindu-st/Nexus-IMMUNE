from __future__ import annotations

from decimal import Decimal
from time import perf_counter

import pytest

from immune.domain.learning import AuditPolicy
from immune.memory.audit import AuditObservation, ipw_estimate
from immune.memory.candidates import ShadowLabel, shadow_evaluate

pytestmark = [pytest.mark.learning_perf]


def test_checkpoint_shadow_slice_over_10k_labels() -> None:
    labels = [
        ShadowLabel(
            score=Decimal(index % 1000) / Decimal(1000),
            positive=index % 7 == 0,
            value_at_risk_cents=2500,
            false_positive_cents=4000,
        )
        for index in range(10_000)
    ]
    started = perf_counter()
    results = [
        shadow_evaluate(
            labels,
            threshold=Decimal(index) / Decimal(100),
            prior_tp=1,
            prior_fp=1,
            cost_prior_cents=10_000,
            compute_seconds=Decimal("0"),
        )
        for index in range(1, 21)
    ]
    elapsed = perf_counter() - started
    assert len(results) == 20
    assert elapsed < 5.0
    print(f"checkpoint shadow slice: {len(labels)} labels x 20 candidates in {elapsed:.3f} s")


def test_ipw_bootstrap_slice() -> None:
    observations = [
        AuditObservation(
            stratum_key=f"stratum-{index % 20}",
            selection_probability=Decimal("0.100000"),
            frame_size=10,
            indicator=1 if index % 3 == 0 else 0,
        )
        for index in range(1_000)
    ]
    policy = AuditPolicy(bootstrap_resamples=2000, seed=17)
    started = perf_counter()
    estimate = ipw_estimate(
        observations=observations,
        detected_true_positives=50,
        policy=policy,
        seed=17,
        frame_size=10_000,
    )
    elapsed = perf_counter() - started
    assert estimate.recall is not None
    assert elapsed < 5.0
    print(f"IPW bootstrap: {len(observations)} observations, 2,000 resamples in {elapsed:.3f} s")

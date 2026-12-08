from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.domain.events import OutcomeKind
from immune.domain.learning import (
    AuditFrameLocation,
    AuditPolicy,
    Contributor,
    CreditKind,
    CreditRole,
    FitnessRecord,
    LearningPolicy,
    MemoryKey,
    MemoryPolicy,
    SignatureMemoryRecord,
    attribute_credits,
    cost_fitness,
    count_fitness,
)
from immune.memory.audit import AuditObservation, ipw_estimate, plan_audits
from immune.memory.candidates import generate_mutations, jitter_threshold, seed_for
from immune.memory.signature import apply_memory_outcome, memory_application, memory_key_for

NOW = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)

pytestmark = pytest.mark.learning


def test_count_and_cost_fitness_formulas() -> None:
    assert count_fitness(0, 0) == Decimal("0.500000")
    assert count_fitness(10, 0) == Decimal("0.916667")
    assert count_fitness(0, 10) == Decimal("0.083333")
    assert count_fitness(1, 1, prior_tp=1, prior_fp=1) == Decimal("0.500000")
    assert cost_fitness(0, 0, prior_cents=1000) == Decimal("1.000000")
    assert cost_fitness(1000, 1000, prior_cents=1000) == Decimal("0.666667")


def test_attribution_tie_break_is_deterministic() -> None:
    first_alarm = uuid4()
    second_alarm = uuid4()
    contributors = (
        Contributor(
            family="beta",
            artifact_id="b" * 64,
            alarm_id=second_alarm,
            probability=Decimal("0.500000"),
        ),
        Contributor(
            family="alpha",
            artifact_id="a" * 64,
            alarm_id=first_alarm,
            probability=Decimal("0.500000"),
        ),
        Contributor(
            family="gamma",
            artifact_id="c" * 64,
            alarm_id=None,
            probability=Decimal("0.100000"),
        ),
    )
    awards = attribute_credits(contributors, OutcomeKind.CONFIRMED)
    assert awards[0].role is CreditRole.HIGHEST_PI
    assert awards[0].family == "alpha"
    assert awards[0].credit_kind is CreditKind.TP
    assert [row.role for row in awards[1:]] == [CreditRole.CONTRIBUTOR] * 2
    assert all(row.weight == 0 for row in awards[1:])


def test_excluded_outcomes_are_not_tp_or_fp() -> None:
    contributors = (
        Contributor(
            family="alpha",
            artifact_id="a" * 64,
            alarm_id=None,
            probability=Decimal("0.900000"),
        ),
    )
    for outcome in (
        OutcomeKind.INCONCLUSIVE,
        OutcomeKind.DUPLICATE,
        OutcomeKind.SUPERSEDED,
    ):
        award = attribute_credits(contributors, outcome)[0]
        assert award.credit_kind is CreditKind.EXCLUDED
        record = FitnessRecord(run_id="run-1", family="alpha", artifact_id="a" * 64)
        updated = record.with_credit(
            award,
            value_at_risk_cents=100,
            false_positive_cents=10,
            at=NOW,
        )
        assert updated.tp == 0 and updated.fp == 0
        assert updated.excluded == 1


def test_no_contributors_is_unattributed() -> None:
    assert attribute_credits((), OutcomeKind.CONFIRMED) == ()


def test_memory_key_falls_back_to_unknown() -> None:
    key = memory_key_for(
        run_id="run-1",
        archetype_family=None,
        sku_family="",
        zone_key=None,
        shift_type=None,
        detector_family="innate",
    )
    assert key.sku_family == "unknown"
    assert key.archetype_family == "unknown"
    assert key.zone_key == "unknown"


def test_memory_upsert_and_late_label_ordering() -> None:
    policy = MemoryPolicy(recurrence_hits=1, severity_uplift_max=Decimal("0.15"))
    key = MemoryKey("run-1", "cold_chain", "dairy", "ZONE-A", "day", "innate")
    first = apply_memory_outcome(
        None,
        key=key,
        outcome=OutcomeKind.CONFIRMED,
        outcome_id=uuid4(),
        case_id=uuid4(),
        at=NOW,
        policy=policy,
    )
    assert first.hit_count == 1
    assert first.last_outcome is OutcomeKind.CONFIRMED
    later = apply_memory_outcome(
        first,
        key=key,
        outcome=OutcomeKind.REJECTED,
        outcome_id=uuid4(),
        case_id=uuid4(),
        at=NOW + timedelta(hours=1),
        policy=policy,
    )
    assert later.last_outcome is OutcomeKind.REJECTED
    # A late label increments hits but cannot rewrite the newer last outcome.
    late = apply_memory_outcome(
        later,
        key=key,
        outcome=OutcomeKind.CONFIRMED,
        outcome_id=uuid4(),
        case_id=uuid4(),
        at=NOW - timedelta(hours=1),
        policy=policy,
    )
    assert late.hit_count == 3
    assert late.last_outcome is OutcomeKind.REJECTED
    assert late.last_outcome_at == later.last_outcome_at


def test_memory_uplift_is_capped_and_prefills_only() -> None:
    policy = MemoryPolicy(recurrence_hits=3, severity_uplift_max=Decimal("0.15"))
    record = SignatureMemoryRecord(
        key=MemoryKey("run-1", "cold_chain", "dairy", "ZONE-A", "day", "innate"),
        hit_count=100,
        last_outcome=OutcomeKind.CONFIRMED,
        last_outcome_at=NOW,
        severity_uplift=Decimal("0.150000"),
    )
    application = memory_application(record, policy)
    assert application is not None
    assert application.severity_uplift == Decimal("0.150000")
    assert application.prefill_action == "L2_count"
    assert application.prefill_level == "L2"
    too_few = memory_application(record, MemoryPolicy(recurrence_hits=101))
    assert too_few is None


def test_candidate_jitter_is_deterministic() -> None:
    seed = seed_for(
        run_id="run-1",
        day=NOW.date(),
        family="residual_z",
        base_artifact_id="a" * 64,
        policy_version="policy.learning.v1",
        checkpoint_seed=17,
    )
    first = jitter_threshold(Decimal("0.500000"), jitter_pct=Decimal("0.05"), seed=seed)
    second = jitter_threshold(Decimal("0.500000"), jitter_pct=Decimal("0.05"), seed=seed)
    assert first == second
    assert Decimal("0.45") <= first[0] <= Decimal("0.55")


def test_candidate_generation_is_deterministic_and_bounded() -> None:
    policy = LearningPolicy.from_mapping(
        {
            "version": "learning.v1",
            "policy_version": "policy.learning.v1",
            "checkpoint": {
                "threshold_jitter_pct": "0.05",
                "max_candidates": 3,
                "seed": 17,
            },
        }
    )

    class _Manifest:
        def __init__(self, threshold: Decimal) -> None:
            self.artifact_id = f"{threshold:f}".replace(".", "")[:64].ljust(64, "0")

    def factory(threshold: Decimal, _seed: int) -> _Manifest:
        return _Manifest(threshold)

    first = generate_mutations(
        run_id="run-1",
        day=NOW.date(),
        family="residual_z",
        base_artifact_id="a" * 64,
        base_threshold=Decimal("0.500000"),
        policy_version="policy.learning.v1",
        policy=policy.checkpoint,
        manifest_factory=factory,
    )
    second = generate_mutations(
        run_id="run-1",
        day=NOW.date(),
        family="residual_z",
        base_artifact_id="a" * 64,
        base_threshold=Decimal("0.500000"),
        policy_version="policy.learning.v1",
        policy=policy.checkpoint,
        manifest_factory=factory,
    )
    assert [row.canonical_dict() for row in first] == [row.canonical_dict() for row in second]
    assert len(first) == 3


def test_ipw_known_population() -> None:
    observations = [
        AuditObservation(
            stratum_key="high|normal|high|cold_chain",
            selection_probability=Decimal("0.100000"),
            frame_size=10,
            indicator=1,
        )
        for _ in range(10)
    ]
    policy = AuditPolicy(bootstrap_resamples=200, seed=17)
    estimate = ipw_estimate(
        observations=observations,
        detected_true_positives=50,
        policy=policy,
        frame_size=100,
    )
    assert estimate.estimated_true_positives == Decimal("100.000000")
    assert estimate.recall == Decimal("0.500000")
    assert estimate.labelled == 10
    assert estimate.censored == 0
    assert estimate.effective_sample_size == Decimal("10.000000")
    assert estimate.recall_lower is not None
    assert estimate.recall_upper is not None


def test_ipw_censoring_and_zero_denominator() -> None:
    observations = [
        AuditObservation(
            stratum_key="a",
            selection_probability=Decimal("0.500000"),
            frame_size=2,
            indicator=None,
        )
    ]
    estimate = ipw_estimate(
        observations=observations,
        detected_true_positives=1,
        policy=AuditPolicy(bootstrap_resamples=100),
        frame_size=2,
    )
    assert estimate.recall is None
    assert estimate.reason == "zero_estimated_true_positives"
    assert estimate.censored == 1


def test_audit_plan_records_probabilities_and_is_independent_per_shift() -> None:
    frame = [
        AuditFrameLocation(
            gtin=f"0123456789012{index}",
            location_key=f"BIN-{index}",
            zone_key="ZONE-A",
            value_bucket="high" if index < 2 else "standard",
            zone_risk="normal",
            confidence_bucket="high" if index % 2 == 0 else "low",
            archetype_family="unflagged",
        )
        for index in range(8)
    ]
    policy = AuditPolicy(min_per_stratum=1, bootstrap_resamples=100, seed=17)
    first = plan_audits(
        run_id="run-1",
        shift_key="shift-a",
        frame=frame,
        budget_samples=4,
        policy=policy,
    )
    second = plan_audits(
        run_id="run-1",
        shift_key="shift-a",
        frame=frame,
        budget_samples=4,
        policy=policy,
    )
    assert [row.location.location_key for row in first] == [
        row.location.location_key for row in second
    ]
    assert all(row.selection_probability > 0 for row in first)
    assert len(first) == 4

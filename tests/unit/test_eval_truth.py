from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.domain.evaluation import (
    BalanceField,
    BalanceMutation,
    DemandProfile,
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    EvaluationScenario,
    FailureArchetype,
    Injection,
    MutationReason,
    MutationSource,
    PhysicalBalanceRow,
    Severity,
    TolerancePolicy,
    episodes_from_injections,
    injection_id_for,
)
from immune.eval.truth import compute_all_truth_episodes, truth_hash

pytestmark = [pytest.mark.unit, pytest.mark.eval]

START = datetime(2026, 3, 1, tzinfo=UTC)
GTIN = "4000000000001"
LOT = "LOT-00001"
LOCATION = "A-01"


def scenario(*, archetypes: tuple[FailureArchetype, ...] = ()) -> EvaluationScenario:
    return EvaluationScenario(
        name="truth-unit",
        version=1,
        run_id="run-truth",
        seed=1,
        start=START,
        days=1,
        tick_minutes=60,
        split="calibration",
        noise_profile="profile-clean.v1",
        demand=DemandProfile(sku_count=4, unit_value_cents=100),
        archetypes=archetypes,
        injections_per_archetype=1 if archetypes else 0,
    )


def mutation(
    *,
    at: datetime,
    delta: str,
    source: MutationSource = MutationSource.OBSERVED,
    field: BalanceField = BalanceField.ON_HAND,
    reason: MutationReason = MutationReason.COUNT_CORRECTION,
) -> BalanceMutation:
    return BalanceMutation(
        mutation_id=uuid4(),
        run_id="run-truth",
        source=source,
        occurred_at=at,
        gtin=GTIN,
        location_id=LOCATION,
        lot_id=LOT,
        field=field,
        delta=Decimal(delta),
        reason=reason,
    )


def compute(mutations: tuple[BalanceMutation, ...], tolerances: TolerancePolicy):
    return compute_all_truth_episodes(
        scenario=scenario(),
        initial_balances=(
            PhysicalBalanceRow(
                run_id="run-truth",
                gtin=GTIN,
                location_id=LOCATION,
                lot_id=LOT,
                qty=Decimal("10.000"),
            ),
        ),
        mutations=mutations,
        injections=(),
        tolerances=tolerances,
        zones={LOCATION: "ZONE-A"},
    )


def test_quantity_tolerance_boundary() -> None:
    tolerances = TolerancePolicy(
        version="t", quantity_ratio=Decimal("0.0"), quantity_units=Decimal("1.000")
    )
    inside = compute(
        (
            mutation(at=START + timedelta(minutes=10), delta="1.000"),
            mutation(at=START + timedelta(minutes=130), delta="-1.000"),
        ),
        tolerances,
    )
    assert inside == ()
    outside = compute(
        (
            mutation(at=START + timedelta(minutes=10), delta="2.000"),
            mutation(at=START + timedelta(minutes=130), delta="-2.000"),
        ),
        tolerances,
    )
    assert len(outside) == 1
    assert outside[0].started_at == START + timedelta(hours=1)
    assert outside[0].ended_at == START + timedelta(hours=2)
    assert outside[0].archetype is EpisodeArchetype.QUANTITY_MISMATCH


def test_negative_available_episode() -> None:
    tolerances = TolerancePolicy(version="t")
    episodes = compute(
        (
            mutation(
                at=START + timedelta(minutes=10),
                delta="12.000",
                field=BalanceField.ALLOCATED,
                reason=MutationReason.ALLOCATE,
            ),
            mutation(
                at=START + timedelta(minutes=130),
                delta="-12.000",
                field=BalanceField.ALLOCATED,
                reason=MutationReason.DEALLOCATE,
            ),
        ),
        tolerances,
    )
    assert len(episodes) == 1
    assert episodes[0].archetype is EpisodeArchetype.NEGATIVE_AVAILABLE


def test_injection_episode_contract_and_duration() -> None:
    tolerances = TolerancePolicy(version="t", cold_chain_minutes=15)
    injection = Injection(
        injection_id=injection_id_for("run-truth", FailureArchetype.COLD_CHAIN, 0),
        run_id="run-truth",
        archetype=FailureArchetype.COLD_CHAIN,
        gtin=GTIN,
        location_key=LOCATION,
        lot_id=LOT,
        started_at=START,
        ended_at=START + timedelta(minutes=45),
        severity=Severity.MEDIUM,
        value_at_risk_cents=1000,
        parameters={"qty": "2.000"},
        tolerance_version="t",
    )
    episodes = episodes_from_injections((injection,), tolerances, run_end=START + timedelta(days=1))
    assert len(episodes) == 1
    assert episodes[0].source is EpisodeSource.INJECTION
    assert episodes[0].started_at == START + timedelta(minutes=15)
    assert episodes[0].duration_minutes == 30
    assert episodes[0].tolerance_version == "t"


def test_truth_hash_changes_when_a_row_changes() -> None:
    injection = Injection(
        injection_id=injection_id_for("run-truth", FailureArchetype.PHANTOM_RECEIPT, 0),
        run_id="run-truth",
        archetype=FailureArchetype.PHANTOM_RECEIPT,
        gtin=GTIN,
        location_key=LOCATION,
        lot_id=LOT,
        started_at=START,
        ended_at=START + timedelta(hours=1),
        severity=Severity.LOW,
        value_at_risk_cents=100,
        tolerance_version="t",
    )
    episodes = episodes_from_injections(
        (injection,), TolerancePolicy(version="t"), run_end=START + timedelta(days=1)
    )
    baseline = truth_hash((injection,), episodes)
    changed = Episode(
        episode_id=episodes[0].episode_id,
        run_id=episodes[0].run_id,
        archetype=episodes[0].archetype,
        source=episodes[0].source,
        gtin=episodes[0].gtin,
        location_key=episodes[0].location_key,
        lot_id=episodes[0].lot_id,
        started_at=episodes[0].started_at,
        ended_at=episodes[0].ended_at,
        severity=Severity.HIGH,
        value_at_risk_cents=200,
        injection_id=episodes[0].injection_id,
        tolerance_version="t",
    )
    assert truth_hash((injection,), (changed,)) != baseline


def test_injection_parameters_reject_free_text() -> None:
    with pytest.raises(ValueError):
        Injection(
            injection_id=uuid4(),
            run_id="run-truth",
            archetype=FailureArchetype.PHANTOM_RECEIPT,
            gtin=GTIN,
            location_key=LOCATION,
            started_at=START,
            ended_at=START + timedelta(hours=1),
            severity=Severity.LOW,
            value_at_risk_cents=1,
            parameters={"note": "operator said the bin looked empty"},
        )


def test_cold_chain_duration_boundary() -> None:
    injection = Injection(
        injection_id=injection_id_for("run-truth", FailureArchetype.COLD_CHAIN, 0),
        run_id="run-truth",
        archetype=FailureArchetype.COLD_CHAIN,
        gtin=GTIN,
        location_key=LOCATION,
        lot_id=LOT,
        started_at=START,
        ended_at=START + timedelta(minutes=30),
        severity=Severity.MEDIUM,
        value_at_risk_cents=1000,
        tolerance_version="t",
    )
    short = episodes_from_injections(
        (injection,),
        TolerancePolicy(version="t", cold_chain_minutes=20),
        run_end=START + timedelta(days=1),
    )
    assert len(short) == 1
    assert short[0].started_at == START + timedelta(minutes=20)
    none = episodes_from_injections(
        (injection,),
        TolerancePolicy(version="t", cold_chain_minutes=60),
        run_end=START + timedelta(days=1),
    )
    assert none == ()

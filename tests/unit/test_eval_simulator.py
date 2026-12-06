from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

import pytest

from immune.adapters.simulator.world import build_world
from immune.domain.evaluation import (
    DemandProfile,
    EpisodeSource,
    EvaluationScenario,
    FailureArchetype,
    LegitimatePattern,
    MutationSource,
    dataset_id_for,
)
from immune.eval.config import load_noise, load_tolerances
from immune.eval.truth import compute_all_truth_episodes

pytestmark = [pytest.mark.unit, pytest.mark.eval]

START = datetime(2026, 3, 1, tzinfo=UTC)


def scenario(
    *,
    days: int = 1,
    archetypes: tuple[FailureArchetype, ...] = (),
    patterns: tuple[LegitimatePattern, ...] = (),
    sku_count: int = 8,
) -> EvaluationScenario:
    return EvaluationScenario(
        name="unit-world",
        version=1,
        run_id="run-world",
        seed=7,
        start=START,
        days=days,
        tick_minutes=60,
        split="calibration",
        noise_profile="profile-clean.v1",
        demand=DemandProfile(
            sku_count=sku_count,
            receipts_per_day=4,
            orders_per_day=4,
            moves_per_day=2,
            temperature_readings_per_day=2,
            unit_value_cents=100,
        ),
        archetypes=archetypes,
        injections_per_archetype=1 if archetypes else 0,
        legitimate_patterns=patterns,
    )


def clean_noise():
    return load_noise(Path("configs/noise/profile-clean.v1.yaml"))


def test_same_seed_produces_identical_history() -> None:
    first = build_world(scenario(archetypes=tuple(FailureArchetype)), clean_noise())
    second = build_world(scenario(archetypes=tuple(FailureArchetype)), clean_noise())
    assert [row.event.model_dump() for row in first.stream.events] == [
        row.event.model_dump() for row in second.stream.events
    ]
    assert [mutation.canonical_dict() for mutation in first.mutations] == [
        mutation.canonical_dict() for mutation in second.mutations
    ]
    assert [injection.canonical_dict() for injection in first.injections] == [
        injection.canonical_dict() for injection in second.injections
    ]


def test_missing_scan_does_not_change_physical_truth() -> None:
    noise = replace(
        clean_noise(),
        scan_miss_rate=Decimal("1.0"),
        scan_delay_minutes=0,
        sensor_latency_minutes=0,
    )
    result = build_world(scenario(), noise)
    physical = [row for row in result.mutations if row.source is MutationSource.PHYSICAL]
    observed = [row for row in result.mutations if row.source is MutationSource.OBSERVED]
    assert any(row.reason.value == "receipt" for row in physical)
    assert not any(row.reason.value == "receipt" for row in observed)
    assert sum(row.qty for row in result.physical_balances) > 0


def test_expiry_and_shrink_have_truth_and_observable_signals() -> None:
    world = build_world(scenario(days=2, archetypes=tuple(FailureArchetype)), clean_noise())
    expiry = next(row for row in world.injections if row.archetype is FailureArchetype.EXPIRY_DRIFT)
    shrink = next(
        row for row in world.injections if row.archetype is FailureArchetype.RECURRING_SHRINK
    )
    assert expiry.parameters["physical_expiry"]
    assert expiry.parameters["observed_expiry"]
    assert expiry.parameters["physical_expiry"] != expiry.parameters["observed_expiry"]
    assert shrink.parameters["shrink_units"] == "6.000"
    assert any(
        getattr(event, "lot_id", None) == expiry.lot_id
        and getattr(event, "expiry", None) is not None
        and event.expiry.isoformat() == expiry.parameters["physical_expiry"]
        for event in (row.event for row in world.stream.events)
    )
    assert any(
        event.type.value == "count"
        and getattr(event, "lot_id", None) == shrink.lot_id
        and getattr(event, "gtin", None) == shrink.gtin
        for event in (row.event for row in world.stream.events)
    )


def test_all_eight_archetypes_have_injection_episodes() -> None:
    tolerances = load_tolerances()
    world = build_world(scenario(days=2, archetypes=tuple(FailureArchetype)), clean_noise())
    episodes = compute_all_truth_episodes(
        scenario=world.stream.scenario,
        initial_balances=world.initial_balances,
        mutations=world.mutations,
        injections=world.injections,
        tolerances=tolerances,
        zones=world.zones,
    )
    assert len(world.injections) == 8
    injected = {
        episode.archetype for episode in episodes if episode.source is EpisodeSource.INJECTION
    }
    assert len(injected) == 8


def test_legitimate_patterns_produce_no_episodes() -> None:
    tolerances = load_tolerances()
    world = build_world(
        scenario(
            days=2,
            patterns=tuple(LegitimatePattern),
        ),
        clean_noise(),
    )
    episodes = compute_all_truth_episodes(
        scenario=world.stream.scenario,
        initial_balances=world.initial_balances,
        mutations=world.mutations,
        injections=world.injections,
        tolerances=tolerances,
        zones=world.zones,
    )
    assert episodes == ()
    assert world.injections == ()


def test_simulator_never_emits_ticks() -> None:
    world = build_world(scenario(), clean_noise())
    assert all(timed.event.type.value != "tick" for timed in world.stream.events)
    assert world.stream.spec.tick_minutes == 60


def test_source_outage_creates_heartbeat_gap() -> None:
    noise = replace(
        clean_noise(),
        outage_rate=Decimal("1.0"),
        outage_duration_minutes=60,
    )
    world = build_world(scenario(days=1), noise)
    heartbeat_times: dict[str, list[datetime]] = {}
    for timed in world.stream.events:
        if timed.event.type.value == "source_heartbeat":
            heartbeat_times.setdefault(timed.event.source_id, []).append(timed.arrival_at)
    assert heartbeat_times
    largest_gap = max(
        max((right - left).total_seconds() / 60 for left, right in pairwise(times))
        for times in heartbeat_times.values()
        if len(times) > 1
    )
    assert largest_gap > 10


def test_dataset_id_is_deterministic() -> None:
    first = dataset_id_for(
        scenario_hash="a" * 64,
        seed=1,
        noise_profile_hash="b" * 64,
        split="calibration",
        code_version="dev",
    )
    second = dataset_id_for(
        scenario_hash="a" * 64,
        seed=1,
        noise_profile_hash="b" * 64,
        split="calibration",
        code_version="dev",
    )
    assert first == second
    assert first.startswith("ds-")


def test_scan_miss_rate_is_recovered() -> None:
    from immune.domain.evaluation import DemandProfile

    busy = scenario(days=1, sku_count=20)
    busy = replace(
        busy,
        demand=DemandProfile(
            sku_count=20,
            receipts_per_day=100,
            orders_per_day=0,
            moves_per_day=0,
            temperature_readings_per_day=0,
            unit_value_cents=100,
        ),
    )
    profile_a = load_noise(Path("configs/noise/profile-a.v1.yaml"))
    world = build_world(busy, profile_a)
    physical = [
        row
        for row in world.mutations
        if row.source is MutationSource.PHYSICAL and row.reason.value == "receipt"
    ]
    observed = [
        row
        for row in world.mutations
        if row.source is MutationSource.OBSERVED and row.reason.value == "receipt"
    ]
    assert len(physical) == 100
    recovered_miss = 1.0 - len(observed) / len(physical)
    assert 0.0 <= recovered_miss <= 0.12

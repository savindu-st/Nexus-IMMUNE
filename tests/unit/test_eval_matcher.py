from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from immune.domain.evaluation import (
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    EvaluationCase,
    TolerancePolicy,
)
from immune.eval.matcher import match_cases
from immune.eval.metrics import compute_evaluation_metrics
from immune.eval.stats import cluster_bootstrap_interval, wilson_interval

pytestmark = [pytest.mark.unit, pytest.mark.eval]

START = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
TOLERANCES = TolerancePolicy(version="tolerances.v1")
ZONES = {"A-01": "ZONE-A", "A-02": "ZONE-A", "B-01": "ZONE-B"}
GTIN = "4000000000001"


def episode(
    *,
    started_at: datetime = START,
    ended_at: datetime | None = None,
    location: str = "A-01",
    archetype: EpisodeArchetype = EpisodeArchetype.PHANTOM_RECEIPT,
    injection_id: UUID | None = None,
) -> Episode:
    return Episode(
        episode_id=uuid4(),
        run_id="run-eval",
        archetype=archetype,
        source=(EpisodeSource.INJECTION if injection_id else EpisodeSource.DIVERGENCE),
        gtin=GTIN,
        location_key=location,
        started_at=started_at,
        ended_at=ended_at or started_at + timedelta(hours=6),
        severity="medium",
        value_at_risk_cents=1000,
        injection_id=injection_id,
        tolerance_version="tolerances.v1",
    )


def case(
    *,
    detected_at: datetime = START,
    location: str = "A-01",
    family: str = "phantom_receipt",
    status: str = "OPEN",
    provisional: bool = False,
) -> EvaluationCase:
    return EvaluationCase(
        case_id=uuid4(),
        run_id="run-eval",
        gtin=GTIN,
        location_key=location,
        zone_key=ZONES.get(location, location),
        archetype_family=family,
        status=status,
        provisional=provisional,
        detection_at=detected_at,
        first_seen=detected_at,
        finalized_at=None,
    )


def test_exact_location_match() -> None:
    table = match_cases((case(),), (episode(),), TOLERANCES, ZONES)
    assert len(table.matches) == 1


def test_zone_compatible_match() -> None:
    table = match_cases((case(location="ZONE-A"),), (episode(location="A-02"),), TOLERANCES, ZONES)
    assert len(table.matches) == 1


def test_incompatible_location_does_not_match() -> None:
    table = match_cases((case(location="B-01"),), (episode(location="A-01"),), TOLERANCES, ZONES)
    assert not table.matches


def test_grace_window_boundaries() -> None:
    target = episode(started_at=START, ended_at=START + timedelta(hours=6))
    assert match_cases(
        (case(detected_at=START - timedelta(hours=2)),), (target,), TOLERANCES, ZONES
    ).matches
    assert not match_cases(
        (case(detected_at=START - timedelta(hours=2, seconds=1)),),
        (target,),
        TOLERANCES,
        ZONES,
    ).matches
    assert match_cases(
        (case(detected_at=START + timedelta(hours=30)),), (target,), TOLERANCES, ZONES
    ).matches
    assert not match_cases(
        (case(detected_at=START + timedelta(hours=30, seconds=1)),),
        (target,),
        TOLERANCES,
        ZONES,
    ).matches


def test_extra_cases_on_one_episode_are_false_positives() -> None:
    first = case(detected_at=START, status="CLOSED_CONFIRMED")
    second = case(detected_at=START + timedelta(minutes=1), status="CLOSED_CONFIRMED")
    target = episode()
    table = match_cases((first, second), (target,), TOLERANCES, ZONES)
    assert len(table.matches) == 1
    assert len(table.unmatched_case_ids) == 1
    metrics = compute_evaluation_metrics(
        cases=(first, second), episodes=(target,), tolerances=TOLERANCES, zones=ZONES
    )
    assert metrics.all_truth.metrics.true_positives == 1
    assert metrics.all_truth.metrics.false_positives == 1
    assert metrics.all_truth.metrics.precision == pytest.approx(0.5)


def test_unresolved_case_counts_in_primary_denominator() -> None:
    unresolved = case(status="OPEN", location="B-01")
    target = episode()
    metrics = compute_evaluation_metrics(
        cases=(unresolved,), episodes=(target,), tolerances=TOLERANCES, zones=ZONES
    )
    assert metrics.all_truth.metrics.unresolved_cases == 1
    assert metrics.all_truth.metrics.precision == 0.0
    assert metrics.all_truth.metrics.precision_excluding_unresolved == 0.0


def test_superseded_case_is_reported_not_false_positive() -> None:
    superseded = case(status="SUPERSEDED")
    metrics = compute_evaluation_metrics(
        cases=(superseded,), episodes=(episode(),), tolerances=TOLERANCES, zones=ZONES
    )
    assert metrics.all_truth.metrics.superseded_cases == 1
    assert metrics.all_truth.metrics.false_positives == 0
    assert metrics.all_truth.metrics.total_cases == 0


def test_provisional_case_scored_on_finalized_outcome() -> None:
    provisional = case(
        status="CLOSED_CONFIRMED",
        provisional=True,
    )
    metrics = compute_evaluation_metrics(
        cases=(provisional,),
        episodes=(episode(injection_id=uuid4()),),
        tolerances=TOLERANCES,
        zones=ZONES,
    )
    assert metrics.all_truth.metrics.true_positives == 1


def test_injection_only_and_all_truth_are_separate() -> None:
    divergence = episode()
    injected = episode(
        started_at=START + timedelta(days=1),
        injection_id=uuid4(),
        location="A-02",
    )
    divergence_case = case(detected_at=START, status="CLOSED_CONFIRMED")
    table = match_cases((divergence_case,), (divergence,), TOLERANCES, ZONES)
    assert len(table.matches) == 1
    metrics = compute_evaluation_metrics(
        cases=(divergence_case,),
        episodes=(divergence, injected),
        tolerances=TOLERANCES,
        zones=ZONES,
    )
    assert metrics.injection_only.metrics.precision == 0.0
    assert metrics.all_truth.metrics.precision == 1.0
    assert metrics.injection_only.metrics.false_positives == 1


def test_matcher_is_deterministic() -> None:
    first = case(detected_at=START)
    second = case(detected_at=START + timedelta(minutes=5))
    target = episode()
    left = match_cases((first, second), (target,), TOLERANCES, ZONES)
    right = match_cases((second, first), (target,), TOLERANCES, ZONES)
    assert [match.case_id for match in left.matches] == [match.case_id for match in right.matches]


def test_wilson_and_bootstrap_intervals() -> None:
    interval = wilson_interval(8, 10)
    assert 0.4 < interval.low < 0.6
    assert 0.8 < interval.high < 1.0
    first = cluster_bootstrap_interval(
        [1.0, 1.0, 0.0, 0.0], ["a", "b", "c", "d"], seed=7, resamples=200
    )
    second = cluster_bootstrap_interval(
        [1.0, 1.0, 0.0, 0.0], ["a", "b", "c", "d"], seed=7, resamples=200
    )
    assert first == second

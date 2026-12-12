from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from immune.domain.evaluation import (
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    EvaluationCase,
    Severity,
    TolerancePolicy,
)
from immune.eval.metrics import compute_scope

pytestmark = [pytest.mark.unit, pytest.mark.eval]

START = datetime(2026, 7, 1, 8, 0, tzinfo=UTC)
GTIN = "01234567890123"
LOCATION = "BIN-A-01"
TOLERANCES = TolerancePolicy(version="tolerances.invariants")
ZONES = {LOCATION: "ZONE-A"}


def _episode() -> Episode:
    return Episode(
        episode_id=uuid4(),
        run_id="run-invariants",
        archetype=EpisodeArchetype.PHANTOM_RECEIPT,
        source=EpisodeSource.INJECTION,
        gtin=GTIN,
        location_key=LOCATION,
        started_at=START,
        ended_at=START + timedelta(hours=1),
        severity=Severity.MEDIUM,
        value_at_risk_cents=500,
        tolerance_version=TOLERANCES.version,
        injection_id=uuid4(),
    )


def _case(
    *,
    status: str = "OPEN",
    family: str = "phantom_receipt",
    gtin: str = GTIN,
    detected_at: datetime = START + timedelta(minutes=5),
) -> EvaluationCase:
    return EvaluationCase(
        case_id=uuid4(),
        run_id="run-invariants",
        gtin=gtin,
        location_key=LOCATION,
        zone_key=ZONES[LOCATION],
        archetype_family=family,
        status=status,
        provisional=True,
        detection_at=detected_at,
        first_seen=detected_at,
        finalized_at=None,
    )


def _scope(cases: tuple[EvaluationCase, ...]):
    return compute_scope(
        scope="injection_only",
        cases=cases,
        episodes=(_episode(),),
        tolerances=TOLERANCES,
        zones=ZONES,
        bootstrap_seed=7,
    )


def test_unresolved_cases_stay_in_the_primary_denominator() -> None:
    cases = (_case(), _case(status="OPEN"))
    scoped = _scope(cases).metrics
    assert scoped.true_positives == 1
    assert scoped.unresolved_cases == 1
    denominator = scoped.true_positives + scoped.false_positives + scoped.unresolved_cases
    assert denominator == 2
    assert scoped.total_cases == denominator
    assert scoped.precision == 0.5
    assert scoped.precision_if_unresolved_fp == scoped.precision
    assert scoped.precision_if_unresolved_tp == 1.0


def test_closing_an_unmatched_case_makes_it_a_false_positive_not_a_true_positive() -> None:
    unresolved = _scope((_case(gtin="01234567890199"),)).metrics
    closed = _scope((_case(status="CLOSED_REJECTED", gtin="01234567890199"),)).metrics
    assert unresolved.unresolved_cases == 1
    assert unresolved.false_positives == 0
    assert closed.unresolved_cases == 0
    assert closed.false_positives == 1
    assert closed.true_positives == 0
    assert closed.precision == 0.0


def test_a_matched_case_is_a_true_positive_regardless_of_status() -> None:
    for status in ("OPEN", "CLOSED_CONFIRMED", "CLOSED_REJECTED", "EXPIRED"):
        scoped = _scope((_case(status=status),)).metrics
        assert scoped.true_positives == 1
        assert scoped.false_positives == 0
        assert scoped.unresolved_cases == 0
        assert scoped.precision == 1.0


def test_superseded_and_data_gap_cases_are_not_false_positives() -> None:
    scoped = _scope(
        (
            _case(),
            _case(status="SUPERSEDED"),
            _case(family="data_gap"),
        )
    ).metrics
    assert scoped.total_cases == 1
    assert scoped.superseded_cases == 1
    assert scoped.data_gap_cases == 1
    assert scoped.false_positives == 0
    assert scoped.unresolved_cases == 0


def test_precision_bounds_are_ordered_and_never_claim_an_unresolved_tp() -> None:
    scoped = _scope((_case(), _case(), _case(status="CLOSED_REJECTED"))).metrics
    assert scoped.precision_if_unresolved_fp == scoped.precision
    assert scoped.precision_if_unresolved_tp >= scoped.precision
    assert scoped.precision_if_unresolved_tp <= 1.0
    assert 0.0 <= scoped.unresolved_rate <= 1.0
    row = scoped.to_dict()
    assert row["precision_if_unresolved_fp"] == row["precision"]
    assert row["precision_if_unresolved_tp"] >= row["precision"]
    assert "unresolved_rate" in row

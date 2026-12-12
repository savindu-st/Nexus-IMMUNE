from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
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
from immune.eval.diagnostics import (
    BUCKETS,
    UnmatchedBucket,
    classify_cases,
    diagnose,
    disposition_audit,
    duplicate_measurement,
    family_contribution,
    fn_coverage,
    reconcile,
    write_diagnostics,
)
from immune.eval.metrics import compute_evaluation_metrics
from immune.eval.parquet import read_rows

pytestmark = [pytest.mark.unit, pytest.mark.eval]

START = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
GTIN = "01234567890123"
GTIN_B = "01234567890124"
LOCATION = "BIN-A-01"
LOCATION_B = "BIN-B-01"
TOLERANCES = TolerancePolicy(version="tolerances.test")
ZONES = {LOCATION: "ZONE-A", LOCATION_B: "ZONE-B"}


def _episode(
    *,
    gtin: str = GTIN,
    location: str = LOCATION,
    archetype: EpisodeArchetype = EpisodeArchetype.PHANTOM_RECEIPT,
    start: datetime = START,
    injection: bool = True,
) -> Episode:
    return Episode(
        episode_id=uuid4(),
        run_id="run-diagnostics",
        archetype=archetype,
        source=EpisodeSource.INJECTION if injection else EpisodeSource.DIVERGENCE,
        gtin=gtin,
        location_key=location,
        started_at=start,
        ended_at=start + timedelta(hours=1),
        severity=Severity.MEDIUM,
        value_at_risk_cents=500,
        tolerance_version=TOLERANCES.version,
        injection_id=uuid4() if injection else None,
    )


def _case(
    *,
    gtin: str = GTIN,
    location: str = LOCATION,
    family: str = "phantom_receipt",
    detected_at: datetime = START + timedelta(minutes=5),
    status: str = "OPEN",
    provisional: bool = True,
    finalized_at: datetime | None = None,
    close_reason: str | None = None,
) -> EvaluationCase:
    return EvaluationCase(
        case_id=uuid4(),
        run_id="run-diagnostics",
        gtin=gtin,
        location_key=location,
        zone_key=ZONES.get(location, ""),
        archetype_family=family,
        status=status,
        provisional=provisional,
        detection_at=detected_at,
        first_seen=detected_at,
        finalized_at=finalized_at,
        close_reason=close_reason,
    )


@pytest.fixture()
def fixture():
    episode_a = _episode()
    episode_b = _episode(
        gtin=GTIN_B,
        location=LOCATION_B,
        archetype=EpisodeArchetype.WRONG_LOCATION_PUTAWAY,
    )
    cases = (
        _case(),
        _case(detected_at=START + timedelta(minutes=6)),
        _case(gtin="01234567890199"),
        _case(family="wrong_location"),
        _case(location=LOCATION_B),
        _case(detected_at=START + timedelta(days=5)),
        _case(status="SUPERSEDED", close_reason="superseded"),
        _case(family="data_gap", status="OPEN"),
    )
    episodes = (episode_a, episode_b)
    metrics = compute_evaluation_metrics(
        cases=cases,
        episodes=episodes,
        tolerances=TOLERANCES,
        zones=ZONES,
    ).injection_only.metrics
    return cases, episodes, metrics


def test_each_case_gets_exactly_one_bucket(fixture) -> None:
    cases, episodes, metrics = fixture
    diagnostics = classify_cases(cases=cases, episodes=episodes, tolerances=TOLERANCES, zones=ZONES)
    assert len(diagnostics) == len(cases)
    assert {row.bucket for row in diagnostics} == {
        UnmatchedBucket.MATCHED.value,
        UnmatchedBucket.DUPLICATE_ON_MATCHED_EPISODE.value,
        UnmatchedBucket.NO_EPISODE.value,
        UnmatchedBucket.FAMILY_MISMATCH.value,
        UnmatchedBucket.LOCATION_MISMATCH.value,
        UnmatchedBucket.TIME_MISMATCH.value,
        UnmatchedBucket.SUPERSEDED_CANDIDATE.value,
        UnmatchedBucket.DATA_GAP.value,
    }
    reconciliation = reconcile(diagnostics=diagnostics, metrics=metrics)
    assert reconciliation["counts_match"] is True
    assert reconciliation["metric_counts_match"] is True
    assert reconciliation["matched_cases"] == metrics.true_positives == 1
    assert reconciliation["unresolved_cases"] == metrics.unresolved_cases
    assert reconciliation["classified_unmatched_cases"] == 7


def test_duplicate_measurement_reports_distribution_and_ceiling(fixture) -> None:
    cases, episodes, metrics = fixture
    diagnostics = classify_cases(cases=cases, episodes=episodes, tolerances=TOLERANCES, zones=ZONES)
    duplicates = duplicate_measurement(
        diagnostics=diagnostics,
        episodes=episodes,
        metrics=metrics,
    )
    assert duplicates["duplicate_cases"] == 1
    assert duplicates["matched_episodes"] == 1
    assert duplicates["episodes_with_cases"] == {"0": 1, "1": 0, "2+": 1}
    assert duplicates["case_key_collisions"] == [
        {"case_key": f"run-diagnostics|{GTIN}|{LOCATION}|phantom_receipt", "count": 4}
    ]
    assert sum(duplicates["case_age_hours_at_run_end"].values()) == len(diagnostics)
    assert duplicates["duplicate_pairs"] == [
        {
            "case_family": "phantom_receipt",
            "episode_archetype": "phantom_receipt",
            "count": 1,
        }
    ]
    assert duplicates["precision_ceiling"]["denominator_before"] == 6
    assert duplicates["precision_ceiling"]["denominator_after"] == 5
    assert duplicates["precision_ceiling"]["precision_after"] > metrics.precision


def test_fn_coverage_classifies_detector_and_case_gaps(fixture) -> None:
    cases, episodes, _metrics = fixture
    diagnostics = classify_cases(cases=cases, episodes=episodes, tolerances=TOLERANCES, zones=ZONES)
    coverage = fn_coverage(
        cases=cases,
        episodes=episodes,
        diagnostics=diagnostics,
        tolerances=TOLERANCES,
        zones=ZONES,
    )
    assert coverage["false_negatives"] == 1
    assert coverage["causes"] == {"detector_miss_no_observable_events": 1}
    alarm = SimpleNamespace(
        gtin=GTIN_B,
        archetype_family="wrong_location",
        location_key=LOCATION_B,
        evidence_window_end=START + timedelta(minutes=5),
        family=SimpleNamespace(value="innate"),
    )
    with_alarm = fn_coverage(
        cases=cases,
        episodes=episodes,
        diagnostics=diagnostics,
        tolerances=TOLERANCES,
        zones=ZONES,
        results=(alarm,),
        labels={0: 0},
    )
    assert with_alarm["causes"] == {"case_missing": 1}
    assert with_alarm["episodes"][0]["nearby_alarm_labels"] == [0]
    with_events = fn_coverage(
        cases=cases,
        episodes=episodes,
        diagnostics=diagnostics,
        tolerances=TOLERANCES,
        zones=ZONES,
        events=(SimpleNamespace(gtin=GTIN_B, occurred_at=START + timedelta(minutes=1)),),
    )
    assert with_events["episodes"][0]["observable_events"] == 1


def test_family_contribution_excludes_non_metrics_buckets(fixture) -> None:
    cases, episodes, _metrics = fixture
    diagnostics = classify_cases(cases=cases, episodes=episodes, tolerances=TOLERANCES, zones=ZONES)
    contribution = family_contribution(cases=cases, episodes=episodes, diagnostics=diagnostics)
    by_family = {row["family"]: row for row in contribution["cases"]}
    assert by_family["phantom_receipt"]["matched"] == 1
    assert by_family["data_gap"]["excluded"] == 1
    assert by_family["wrong_location"]["false_positives"] == 0
    assert "wrong_location" in contribution["unearned_families"]


def test_disposition_audit_never_auto_closes(fixture) -> None:
    cases, _episodes, _metrics = fixture
    promoted = _case(
        status="OPEN",
        provisional=False,
        finalized_at=START + timedelta(minutes=30),
    )
    anomalous = _case(
        status="OPEN",
        provisional=True,
        finalized_at=START + timedelta(minutes=30),
    )
    audit = disposition_audit((*cases, promoted, anomalous))
    assert audit["auto_closed"] == 0
    assert audit["open_cases"] > 0
    assert audit["anomalies"] == [
        {"case_id": str(anomalous.case_id), "reason": "open_provisional_case_with_finalized_at"}
    ]


def test_write_diagnostics_is_deterministic(fixture, tmp_path: Path) -> None:
    cases, episodes, metrics = fixture
    report = diagnose(
        cases=cases,
        episodes=episodes,
        metrics=metrics,
        tolerances=TOLERANCES,
        zones=ZONES,
    )
    first = write_diagnostics(report, out_dir=tmp_path / "first")
    second = write_diagnostics(report, out_dir=tmp_path / "second")
    assert first["diagnostics"].read_bytes() == second["diagnostics"].read_bytes()
    assert set(report["buckets"]) == set(BUCKETS)
    rows = read_rows(first["cases"])
    assert len(rows) == len(cases)
    assert {row["bucket"] for row in rows} == {
        "matched",
        "duplicate_on_matched_episode",
        "no_episode",
        "family_mismatch",
        "location_mismatch",
        "time_mismatch",
        "superseded_candidate",
        "data_gap",
    }
    manifest = json.loads(first["manifest"].read_text(encoding="utf-8"))
    assert manifest["counts"]["matched"] == 1
    assert manifest["diagnostics_hash"]
    assert "Precision sensitivity" in first["markdown"].read_text(encoding="utf-8")

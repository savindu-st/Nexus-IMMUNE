from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryTriageRepository
from immune.application.case_identity import CaseIdentityPolicy
from immune.application.case_lifecycle import CaseLifecycleService
from immune.application.ports import CaseRecord
from immune.application.triage_config import load_triage_policy
from immune.domain.cases import ArchetypeFamily, case_key
from immune.domain.ids import case_id_for
from immune.domain.triage import TriageReason

pytestmark = [pytest.mark.unit, pytest.mark.triage]

START = datetime(2026, 8, 3, 8, 0, tzinfo=UTC)
RUN = "run-case-identity"
GTIN = "01234567890123"
LOCATION = "BIN-A-01"


def _service(
    *, enabled: bool = True, merge_window: int = 60
) -> tuple[CaseLifecycleService, InMemoryCaseRepository, InMemoryTriageRepository]:
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    service = CaseLifecycleService(
        case_repository=cases,
        triage_repository=triage,
        policy=load_triage_policy(),
        clock=FixedClock(START),
        identity_policy=CaseIdentityPolicy(enabled=enabled, merge_window_minutes=merge_window),
    )
    return service, cases, triage


def _attach(
    service: CaseLifecycleService,
    family: str,
    *,
    at: datetime = START,
    gtin: str = GTIN,
    location: str = LOCATION,
):
    return service.attach_alarm(
        run_id=RUN,
        gtin=gtin,
        location_key=location,
        family=family,
        provisional=True,
        at=at,
        alarm_id=uuid4(),
    )


def test_enabled_policy_merges_compatible_families_into_one_case() -> None:
    service, cases, triage = _service()
    first, created_first = _attach(service, "missing_scan")
    second, created_second = _attach(service, "quantity_mismatch", at=START + timedelta(minutes=5))
    assert created_first is True
    assert created_second is False
    assert first is not None and second is not None
    assert second.case_id == first.case_id
    assert len(cases.list_cases(RUN)) == 1
    suppressions = triage.list_suppressions(RUN)
    assert len(suppressions) == 1
    assert suppressions[0].reason is TriageReason.DUPLICATE
    assert suppressions[0].case_id == first.case_id
    assert suppressions[0].case_key == case_key(
        RUN, GTIN, LOCATION, ArchetypeFamily.QUANTITY_MISMATCH
    )


def test_disabled_policy_keeps_the_existing_family_cases() -> None:
    service, cases, _triage = _service(enabled=False)
    _attach(service, "missing_scan")
    _attach(service, "quantity_mismatch", at=START + timedelta(minutes=5))
    assert len(cases.list_cases(RUN)) == 2


def test_unrelated_episodes_and_locations_are_not_merged() -> None:
    service, cases, _triage = _service()
    _attach(service, "missing_scan")
    _attach(service, "quantity_mismatch", at=START + timedelta(minutes=5), gtin="01234567890199")
    _attach(service, "quantity_mismatch", at=START + timedelta(minutes=5), location="BIN-A-02")
    assert len(cases.list_cases(RUN)) == 3


def test_merge_window_is_enforced() -> None:
    service, cases, _triage = _service(merge_window=10)
    _attach(service, "missing_scan")
    _attach(service, "quantity_mismatch", at=START + timedelta(minutes=11))
    assert len(cases.list_cases(RUN)) == 2


def test_same_family_still_uses_the_normal_case_key_path() -> None:
    service, cases, triage = _service()
    _attach(service, "missing_scan")
    _attach(service, "missing_scan", at=START + timedelta(minutes=5))
    assert len(cases.list_cases(RUN)) == 1
    assert triage.list_suppressions(RUN) == ()


def test_primary_choice_is_severity_then_created_then_id() -> None:
    service, cases, _triage = _service()
    # Create two compatible open cases directly, as if an earlier policy version had
    # produced them. The newer, higher-severity case becomes the primary.
    first = cases.create(
        CaseRecord(
            case_id=case_id_for(case_key(RUN, GTIN, LOCATION, ArchetypeFamily.MISSING_SCAN)),
            run_id=RUN,
            case_key=case_key(RUN, GTIN, LOCATION, ArchetypeFamily.MISSING_SCAN),
            status="OPEN",
            version=0,
            primary_archetype="missing_scan",
            created_at=START,
            last_seen=START,
            severity=Decimal("1.0"),
        )
    )
    second = cases.create(
        CaseRecord(
            case_id=case_id_for(case_key(RUN, GTIN, LOCATION, ArchetypeFamily.QUANTITY_MISMATCH)),
            run_id=RUN,
            case_key=case_key(RUN, GTIN, LOCATION, ArchetypeFamily.QUANTITY_MISMATCH),
            status="OPEN",
            version=0,
            primary_archetype="quantity_mismatch",
            created_at=START + timedelta(minutes=1),
            last_seen=START + timedelta(minutes=1),
            severity=Decimal("3.0"),
        )
    )
    primary, created = _attach(service, "missing_scan", at=START + timedelta(minutes=2))
    assert created is False
    assert primary is not None
    assert primary.case_id == second.case_id
    assert first.case_id != second.case_id


def test_detection_service_attaches_secondary_alarm_as_evidence() -> None:
    from uuid import uuid4

    from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
    from immune.application.detection import DetectionAlarmService
    from immune.domain.cases import EvidenceReason
    from immune.domain.detection import DetectorFamily, DetectorResult

    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    alarms = InMemoryDetectionAlarmRepository()
    clock = FixedClock(START)
    lifecycle = CaseLifecycleService(
        case_repository=cases,
        triage_repository=triage,
        policy=load_triage_policy(),
        clock=clock,
        identity_policy=CaseIdentityPolicy(enabled=True, merge_window_minutes=60),
    )
    service = DetectionAlarmService(alarms, cases, clock, case_lifecycle=lifecycle)

    def _result(family: str, reason: EvidenceReason) -> DetectorResult:
        return DetectorResult(
            family=DetectorFamily.INNATE,
            archetype_family=family,
            reason_code=reason,
            artifact_id="a" * 64,
            gtin=GTIN,
            location_key=LOCATION,
            lot_id="LOT-1",
            zone_key="ZONE-A",
            feature_window_ids=(uuid4(),),
            feature_versions=(2,),
            feature_values={"event_count": 1},
            context={},
            context_level="stage1",
            shrinkage=Decimal("0"),
            effective_sample=Decimal("1"),
            baseline_value=Decimal("0"),
            variance_floor=Decimal("0"),
            score=Decimal("4.000000"),
            threshold=Decimal("3.000000"),
            score_components={"score": Decimal("4.000000")},
            calibrated_probability=Decimal("0.900000"),
            event_ids=(uuid4(),),
            evidence_window_start=START,
            evidence_window_end=START + timedelta(minutes=5),
            state_revision=1,
            state_hash="d" * 64,
        )

    first = service.record(
        run_id=RUN,
        result=_result("missing_scan", EvidenceReason.MISSING_SCAN),
        raised_at=START,
    )
    second = service.record(
        run_id=RUN,
        result=_result("quantity_mismatch", EvidenceReason.QUANTITY_MISMATCH),
        raised_at=START + timedelta(minutes=5),
    )
    assert first is not None and second is not None
    stored = cases.list_cases(RUN)
    assert len(stored) == 1
    assert len(cases.list_evidence(stored[0].case_id)) == 2
    assert len(triage.list_suppressions(RUN)) == 1

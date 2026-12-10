from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.domain.cases import EvidenceReason
from immune.domain.detection import DetectionAlarm, DetectorFamily, DetectorResult

pytestmark = pytest.mark.property


def _alarms(count: int = 24) -> list[DetectionAlarm]:
    rows: list[DetectionAlarm] = []
    start = datetime(2026, 1, 5, tzinfo=UTC)
    for index in range(count):
        family = DetectorFamily.INNATE if index % 2 == 0 else DetectorFamily.RESIDUAL_Z
        gtin = f"0123456789{index:04d}"
        location = f"BIN-{index:03d}"
        result = DetectorResult(
            family=family,
            archetype_family="phantom_receipt" if family is DetectorFamily.INNATE else "cold_chain",
            reason_code=EvidenceReason.PHANTOM_RECEIPT,
            artifact_id="a" * 64,
            gtin=gtin,
            location_key=location,
            lot_id=f"LOT-{index}",
            zone_key="ZONE-A",
            feature_window_ids=(uuid4(),),
            feature_versions=(1,),
            feature_values={"overdue_obligations": 1},
            context={},
            context_level="innate",
            shrinkage=Decimal("0"),
            effective_sample=Decimal("0"),
            baseline_value=Decimal("0"),
            variance_floor=Decimal("0"),
            score=Decimal("1"),
            threshold=Decimal("0.5"),
            score_components={"rule_fired": Decimal("1")},
            calibrated_probability=Decimal("0.8"),
            event_ids=(uuid4(),),
            evidence_window_start=start + timedelta(minutes=index),
            evidence_window_end=start + timedelta(minutes=index + 1),
            state_revision=index,
            state_hash="b" * 64,
        )
        rows.append(
            DetectionAlarm(
                alarm_id=uuid4(),
                run_id="run-property",
                result=result,
                raised_at=start + timedelta(minutes=index),
            )
        )
    return rows


@settings(max_examples=40, deadline=None)
@given(
    limit=st.integers(min_value=1, max_value=8),
    family=st.sampled_from(["innate", "residual_z"]),
)
def test_paged_filtered_alarms_equal_unpaged_filtered(limit: int, family: str) -> None:
    repository = InMemoryDetectionAlarmRepository()
    for alarm in _alarms():
        repository.save_alarm(alarm)
    unpaged = list(repository.list_alarms("run-property", limit=1000, family=family))
    paged: list[DetectionAlarm] = []
    after = 0
    while True:
        page = list(repository.list_alarms("run-property", after=after, limit=limit, family=family))
        if not page:
            break
        paged.extend(page)
        after += len(page)
    assert [row.alarm_id for row in paged] == [row.alarm_id for row in unpaged]
    assert len(paged) == 12

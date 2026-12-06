"""Stage 0 innate rules for Phase 4 (architecture §6.1, INN1-INN8).

These rules are explainable and provisional. They never trigger a control action. A data
gap is a data-quality finding, not an inventory case, and a dead source suppresses
inventory alarms derived from its silent period. Task-replacement detection is degraded
when no task context is supplied; the frozen v1 event contract is unchanged.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

import rfc8785

from immune.detectors.features import FEATURE_VERSION
from immune.domain.cases import EvidenceReason
from immune.domain.detection import (
    DETECTOR_POLICY_VERSION,
    FEATURE_SCHEMA_VERSION,
    ArtifactManifest,
    DetectorFamily,
    DetectorResult,
    canonical_hash,
)
from immune.domain.events import (
    AdjustmentEvent,
    AllocateEvent,
    CountEvent,
    DeallocateEvent,
    Direction,
    EventPayload,
    EventType,
    MoveEvent,
    PickEvent,
    PutawayEvent,
    ReceiptEvent,
    ReturnEvent,
    TemperatureEvent,
)
from immune.domain.time import ensure_utc, format_utc
from immune.domain.twin_v2 import (
    ObligationKind,
    ObligationStatus,
    TwinStateV2,
    feature_window_id_for,
)

INNATE_ARTIFACT_VERSION = "innate.v1"
COLD_CHAIN_LIMIT_C = Decimal("8.00")
COLD_CHAIN_ALERT_AFTER = timedelta(minutes=15)
DEFAULT_COLD_CHAIN_RATE_WINDOW = timedelta(minutes=60)

INNATE_RULE_SPEC: Mapping[str, Any] = {
    "version": INNATE_ARTIFACT_VERSION,
    "rules": [
        "phantom_receipt",
        "negative_available",
        "duplicate_serial",
        "task_substitution",
        "cold_chain",
        "impossible_sequences",
        "data_gap",
    ],
    "temperature_limit_c": "8.000000",
    "cold_chain_rate_window_minutes": 60,
    "feature_schema_version": FEATURE_SCHEMA_VERSION,
    "policy_version": DETECTOR_POLICY_VERSION,
}


def innate_artifact_id() -> str:
    """Content address for the static innate rule set and its thresholds."""
    return canonical_hash(dict(INNATE_RULE_SPEC))


INNATE_ARTIFACT_ID = innate_artifact_id()


def innate_artifact_bytes() -> bytes:
    return rfc8785.dumps(dict(INNATE_RULE_SPEC))


def innate_artifact_manifest() -> ArtifactManifest:
    """Stable registry metadata for the static innate rule set.

    The manifest is intentionally independent of a dataset: the rules are static and their
    content hash is the artifact identity. Dataset provenance lives in the alarms/report.
    """
    return ArtifactManifest(
        family="innate",
        version=INNATE_ARTIFACT_VERSION,
        scope="run",
        params=dict(INNATE_RULE_SPEC),
        preprocessing=("static_rules",),
        calibration={},
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        training_manifest_hash=INNATE_ARTIFACT_ID,
        training_split="static",
        code_version="static",
        dependency_lock_hash="0" * 64,
        content_hash=INNATE_ARTIFACT_ID,
    )


class TaskContext(Protocol):
    """Optional task-reference port. The event contract remains unchanged."""

    def expected_gtin(self, run_id: str, task_id: str) -> str | None: ...


@dataclass(frozen=True, slots=True)
class StaticTaskContext:
    """Small adapter used by fixtures and tests; production supplies a WMS-backed port."""

    expected: Mapping[tuple[str, str], str]

    def expected_gtin(self, run_id: str, task_id: str) -> str | None:
        return self.expected.get((run_id, task_id))


def _data_events(events: Sequence[EventPayload]) -> list[EventPayload]:
    rows = [
        event
        for event in events
        if event.type
        not in {
            EventType.TICK,
            EventType.SOURCE_HEARTBEAT,
            EventType.APPROVAL,
            EventType.REJECTION,
            EventType.OUTCOME,
        }
    ]
    rows.sort(
        key=lambda event: (
            event.occurred_at,
            event.source_id,
            event.source_seq,
            str(event.event_id),
        )
    )
    return rows


def _last_event(events: Sequence[EventPayload]) -> EventPayload | None:
    return max(
        events,
        key=lambda event: (
            event.occurred_at,
            event.source_id,
            event.source_seq,
            str(event.event_id),
        ),
        default=None,
    )


def _gap_covers(state: TwinStateV2, at: datetime, *, source_id: str | None = None) -> bool:
    at = ensure_utc(at)
    for gap in state.gaps.values():
        if source_id is not None and gap.source_id != source_id:
            continue
        if gap.opened_at <= at and (gap.closed_at is None or gap.closed_at > at):
            return True
    return False


def _window_ids(
    state: TwinStateV2, gtin: str, location: str, at: datetime
) -> tuple[tuple[UUID, ...], tuple[int, ...]]:
    rows = [
        window
        for window in state.feature_windows.values()
        if window.entity_key == f"{gtin}|{location}"
    ]
    rows.sort(
        key=lambda window: (
            window.window_end,
            window.feature_version,
            str(window.feature_window_id),
        )
    )
    if rows:
        selected = rows[-2:]
        return (
            tuple(row.feature_window_id for row in selected),
            tuple(row.feature_version for row in selected),
        )
    end = ensure_utc(at).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    start = end - timedelta(hours=1)
    return (
        (
            feature_window_id_for(
                state.run_id, f"{gtin}|{location}", "hourly", start, end, FEATURE_VERSION
            ),
        ),
        (FEATURE_VERSION,),
    )


def _result(
    *,
    state: TwinStateV2,
    state_hash: str,
    reason_code: EvidenceReason,
    archetype_family: str,
    gtin: str,
    location: str,
    lot_id: str | None,
    event: EventPayload,
    score: Decimal = Decimal("1.000000"),
    threshold: Decimal = Decimal("0.500000"),
    features: Mapping[str, int | str] | None = None,
    context: Mapping[str, str] | None = None,
    components: Mapping[str, Decimal] | None = None,
    zone_key: str | None = None,
) -> DetectorResult:
    window_ids, versions = _window_ids(state, gtin, location, event.occurred_at)
    zone = zone_key
    if zone is None:
        model = state.locations.get(location)
        zone = model.zone_id if model is not None and model.zone_id else location.split("-", 1)[0]
    return DetectorResult(
        family=DetectorFamily.INNATE,
        archetype_family=archetype_family,
        reason_code=reason_code,
        artifact_id=INNATE_ARTIFACT_ID,
        gtin=gtin,
        location_key=location,
        lot_id=lot_id,
        zone_key=zone,
        feature_window_ids=window_ids,
        feature_versions=versions,
        feature_values=dict(features or {"event_count": 1}),
        context=dict(context or {}),
        context_level="innate",
        shrinkage=Decimal("0"),
        effective_sample=Decimal("0"),
        baseline_value=Decimal("0"),
        variance_floor=Decimal("0"),
        score=score,
        threshold=threshold,
        score_components=dict(components or {"rule_fired": Decimal("1.000000")}),
        calibrated_probability=None,
        event_ids=(event.event_id,),
        evidence_window_start=event.occurred_at,
        evidence_window_end=event.occurred_at,
        state_revision=state.state_revision,
        state_hash=state_hash,
        policy_version=DETECTOR_POLICY_VERSION,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
    )


def detect_innate(
    *,
    state: TwinStateV2,
    events: Sequence[EventPayload],
    state_hash: str,
    task_context: TaskContext | None = None,
    known_locations: Sequence[str] | None = None,
    cold_chain_limit_c: Decimal = COLD_CHAIN_LIMIT_C,
    cold_chain_rate_window: timedelta = DEFAULT_COLD_CHAIN_RATE_WINDOW,
    evaluation_at: datetime | None = None,
    count_variance_threshold: Decimal = Decimal("2.000"),
) -> tuple[DetectorResult, ...]:
    """Return every innate finding in deterministic order."""
    data_events = _data_events(events)
    if not data_events:
        return ()
    last_event = _last_event(data_events)
    assert last_event is not None
    reference_at = (
        ensure_utc(evaluation_at) if evaluation_at is not None else last_event.occurred_at
    )
    locations = set(known_locations or ()) | set(state.locations)
    findings: list[DetectorResult] = []
    seen: set[tuple[str, str, str, str]] = set()

    def add(result: DetectorResult) -> None:
        hour = ensure_utc(result.evidence_window_start).replace(minute=0, second=0, microsecond=0)
        key = (
            result.family.value,
            result.reason_code.value,
            result.gtin,
            f"{result.location_key}|{result.lot_id}|{format_utc(hour)}",
        )
        if key in seen:
            return
        seen.add(key)
        findings.append(result)

    # INN0 phantom receipt: an overdue putaway obligation whose source is not dark. This is
    # the Phase 1 rule retained in the Phase 4 innate set.
    for obligation in sorted(
        state.obligations.values(),
        key=lambda row: (row.deadline, str(row.obligation_id)),
    ):
        if (
            obligation.kind is not ObligationKind.PUTAWAY
            or obligation.status is not ObligationStatus.OPEN
            or obligation.deadline > reference_at
            or _gap_covers(state, obligation.deadline, source_id=obligation.source_id)
        ):
            continue
        anchor = next(
            (event for event in data_events if event.event_id == obligation.opened_by_event_id),
            last_event,
        )
        add(
            _result(
                state=state,
                state_hash=state_hash,
                reason_code=EvidenceReason.PHANTOM_RECEIPT,
                archetype_family="phantom_receipt",
                gtin=obligation.gtin,
                location=obligation.location_id,
                lot_id=obligation.lot_id,
                event=anchor,
                features={
                    "overdue_obligations": 1,
                    "open_obligations": 1,
                    "qty_in": f"{obligation.qty:.3f}",
                },
                context={"obligation_id": str(obligation.obligation_id)},
                components={
                    "remaining_qty": obligation.remaining_qty,
                    "overdue_minutes": Decimal(
                        str(
                            max(
                                0.0,
                                (reference_at - obligation.deadline).total_seconds() / 60.0,
                            )
                        )
                    ),
                },
            )
        )

    # INN1 negative available: final state, suppressed while the source inventory is dark.
    if not _gap_covers(state, reference_at):
        for balance_key, balance in sorted(
            state.balances.items(),
            key=lambda item: (item[0].gtin, item[0].location_id, item[0].lot_id),
        ):
            if balance.available >= 0:
                continue
            matching = [
                event
                for event in data_events
                if getattr(event, "gtin", None) == balance_key.gtin
                and (
                    getattr(event, "location", None)
                    or getattr(event, "from_location", None)
                    or getattr(event, "to_location", None)
                )
                == balance_key.location_id
            ]
            anchor = matching[-1] if matching else last_event
            add(
                _result(
                    state=state,
                    state_hash=state_hash,
                    reason_code=EvidenceReason.NEGATIVE_AVAILABLE,
                    archetype_family="negative_available",
                    gtin=balance_key.gtin,
                    location=balance_key.location_id,
                    lot_id=balance_key.lot_id,
                    event=anchor,
                    score=abs(balance.available),
                    threshold=Decimal("0.000000"),
                    features={
                        "negative_available": 1,
                        "qty_out": f"{abs(balance.available):.3f}",
                    },
                    context={"lot_id": balance_key.lot_id},
                    components={"available": balance.available},
                )
            )

    # INN2 duplicate serial/lot receipt: one alarm per repeated serial.
    seen_serials: dict[str, EventPayload] = {}
    for event in data_events:
        serial = getattr(event, "serial", None)
        if not serial:
            continue
        if serial in seen_serials:
            if seen_serials[serial].event_id == event.event_id:
                continue
            if _gap_covers(state, event.occurred_at, source_id=event.source_id):
                continue
            gtin = getattr(event, "gtin", None) or getattr(seen_serials[serial], "gtin", None)
            location = (
                getattr(event, "to_location", None)
                or getattr(event, "from_location", None)
                or getattr(event, "location", None)
            )
            if not gtin or not location:
                continue
            add(
                _result(
                    state=state,
                    state_hash=state_hash,
                    reason_code=EvidenceReason.DUPLICATE_SERIAL,
                    archetype_family="duplicate_serial",
                    gtin=str(gtin),
                    location=str(location),
                    lot_id=str(getattr(event, "lot_id", "unknown")),
                    event=event,
                    features={"duplicate_serial": 1},
                    context={"serial": str(serial)},
                    components={"serial_occurrences": Decimal("2.000000")},
                )
            )
        else:
            seen_serials[serial] = event

    # INN3 scanned GTIN differs from the task GTIN. Without task context this is degraded.
    if task_context is not None:
        for event in data_events:
            task_id = getattr(event, "task_id", None)
            gtin = getattr(event, "gtin", None)
            if not task_id or not gtin:
                continue
            expected = task_context.expected_gtin(state.run_id, str(task_id))
            if expected is None or expected == str(gtin):
                continue
            location = (
                getattr(event, "from_location", None)
                or getattr(event, "location", None)
                or getattr(event, "to_location", None)
            )
            if not location:
                continue
            add(
                _result(
                    state=state,
                    state_hash=state_hash,
                    reason_code=EvidenceReason.SKU_SUBSTITUTION,
                    archetype_family="sku_substitution",
                    gtin=str(gtin),
                    location=str(location),
                    lot_id=str(getattr(event, "lot_id", "unknown")),
                    event=event,
                    features={"event_count": 1},
                    context={"task_id": str(task_id), "expected_gtin": str(expected)},
                    components={"gtin_mismatch": Decimal("1.000000")},
                )
            )

    # INN4 cold chain: threshold breach is immediate and independent of the watermark.
    cold_groups: dict[tuple[str, str, str, datetime], dict[str, object]] = {}
    for event in data_events:
        if not isinstance(event, TemperatureEvent):
            continue
        if event.temp_c <= cold_chain_limit_c:
            continue
        gtin = event.gtin
        if gtin is None:
            lot = state.lots.get(event.lot_id)
            gtin = lot.gtin if lot is not None else None
        if gtin is None or gtin == "00000000":
            continue
        hour = event.occurred_at.replace(minute=0, second=0, microsecond=0)
        key = (str(gtin), event.lot_id, event.location, hour)
        group = cold_groups.setdefault(
            key,
            {
                "max": event.temp_c,
                "count": 0,
                "last": event,
            },
        )
        group["max"] = max(Decimal(str(group["max"])), event.temp_c)
        group["count"] = int(str(group["count"])) + 1
        group["last"] = event
    for (gtin, lot_id, location, _hour), group in sorted(
        cold_groups.items(), key=lambda item: (item[0][3], item[0][0], item[0][2])
    ):
        anchor_raw = group["last"]
        assert isinstance(anchor_raw, TemperatureEvent)
        anchor = anchor_raw
        count = int(str(group["count"]))
        add(
            _result(
                state=state,
                state_hash=state_hash,
                reason_code=EvidenceReason.COLD_CHAIN,
                archetype_family="cold_chain",
                gtin=gtin,
                location=location,
                lot_id=lot_id,
                event=anchor,
                score=max(Decimal("0"), Decimal(str(group["max"])) - cold_chain_limit_c),
                threshold=Decimal("0.000000"),
                features={
                    "temp_max_c": f"{Decimal(str(group['max'])):.3f}",
                    "temp_breaches": count,
                },
                context={"lot_id": lot_id},
                components={
                    "temperature_c": Decimal(str(group["max"])),
                    "limit_c": cold_chain_limit_c,
                    "readings_in_window": Decimal(count),
                },
            )
        )

    # INN5 impossible sequences: putaway from a non-dock, pick without allocation, and
    # allocation beyond on-hand. The latter overlaps INN1 but is immediate.
    on_hand: dict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    allocated: dict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    expiry_by_lot: dict[str, date] = {}
    for event in data_events:
        if isinstance(event, ReceiptEvent):
            if event.expiry is not None:
                previous_expiry = expiry_by_lot.get(event.lot_id)
                if previous_expiry is not None and previous_expiry != event.expiry:
                    lot_location = next(
                        (
                            key.location_id
                            for key, balance in sorted(
                                state.balances.items(),
                                key=lambda item: (
                                    item[0].location_id,
                                    item[0].lot_id,
                                ),
                            )
                            if key.gtin == event.gtin
                            and key.lot_id == event.lot_id
                            and balance.on_hand > 0
                        ),
                        event.to_location,
                    )
                    add(
                        _result(
                            state=state,
                            state_hash=state_hash,
                            reason_code=EvidenceReason.EXPIRY_DRIFT,
                            archetype_family="expiry_drift",
                            gtin=event.gtin,
                            location=lot_location,
                            lot_id=event.lot_id,
                            event=event,
                            features={"event_count": 1},
                            context={
                                "lot_id": event.lot_id,
                                "previous_expiry": previous_expiry.isoformat(),
                                "observed_expiry": event.expiry.isoformat(),
                            },
                            components={"expiry_changed": Decimal("1.000000")},
                        )
                    )
                expiry_by_lot[event.lot_id] = event.expiry
            on_hand[(event.gtin, event.lot_id, event.to_location)] += event.qty
        elif isinstance(event, PutawayEvent):
            on_hand[(event.gtin, event.lot_id, event.from_location)] -= event.qty
            on_hand[(event.gtin, event.lot_id, event.to_location)] += event.qty
            if not event.from_location.startswith("DOCK") and not _gap_covers(
                state, event.occurred_at
            ):
                add(
                    _result(
                        state=state,
                        state_hash=state_hash,
                        reason_code=EvidenceReason.WRONG_LOCATION,
                        archetype_family="wrong_location",
                        gtin=event.gtin,
                        location=event.to_location,
                        lot_id=event.lot_id,
                        event=event,
                        features={"putaway_from_bin": 1},
                        context={
                            "from_location": event.from_location,
                            "to_location": event.to_location,
                        },
                        components={"from_location_is_dock": Decimal("0.000000")},
                    )
                )
            if (
                locations
                and event.to_location not in locations
                and not _gap_covers(state, event.occurred_at, source_id=event.source_id)
            ):
                add(
                    _result(
                        state=state,
                        state_hash=state_hash,
                        reason_code=EvidenceReason.WRONG_LOCATION,
                        archetype_family="wrong_location",
                        gtin=event.gtin,
                        location=event.to_location,
                        lot_id=event.lot_id,
                        event=event,
                        features={"event_count": 1},
                        context={"to_location": event.to_location},
                        components={"known_location": Decimal("0.000000")},
                    )
                )
        elif isinstance(event, MoveEvent):
            on_hand[(event.gtin, event.lot_id, event.from_location)] -= event.qty
            on_hand[(event.gtin, event.lot_id, event.to_location)] += event.qty
        elif isinstance(event, ReturnEvent):
            on_hand[(event.gtin, event.lot_id, event.to_location)] += event.qty
        elif isinstance(event, AdjustmentEvent):
            delta = event.qty if event.direction is Direction.INCREASE else -event.qty
            on_hand[(event.gtin, event.lot_id, event.location)] += delta
        elif isinstance(event, AllocateEvent):
            allocation_key = (event.gtin, event.lot_id, event.location)
            allocated[allocation_key] += event.qty
            if on_hand[allocation_key] - allocated[allocation_key] < 0 and not _gap_covers(
                state, event.occurred_at
            ):
                add(
                    _result(
                        state=state,
                        state_hash=state_hash,
                        reason_code=EvidenceReason.NEGATIVE_AVAILABLE,
                        archetype_family="negative_available",
                        gtin=event.gtin,
                        location=event.location,
                        lot_id=event.lot_id,
                        event=event,
                        score=abs(on_hand[allocation_key] - allocated[allocation_key]),
                        threshold=Decimal("0.000000"),
                        features={
                            "negative_available": 1,
                            "allocation_qty": f"{event.qty:.3f}",
                        },
                        context={"lot_id": event.lot_id},
                        components={
                            "on_hand": on_hand[allocation_key],
                            "allocated": allocated[allocation_key],
                        },
                    )
                )
        elif isinstance(event, DeallocateEvent):
            deallocation_key = (event.gtin, event.lot_id, event.location)
            allocated[deallocation_key] = max(Decimal("0"), allocated[deallocation_key] - event.qty)
        elif isinstance(event, PickEvent):
            pick_key = (event.gtin, event.lot_id, event.from_location)
            available = allocated[pick_key]
            excess = max(Decimal("0"), event.qty - available)
            allocated[pick_key] = max(Decimal("0"), available - event.qty)
            on_hand[pick_key] -= event.qty
            if excess > 0 and not _gap_covers(state, event.occurred_at):
                add(
                    _result(
                        state=state,
                        state_hash=state_hash,
                        reason_code=EvidenceReason.SKU_SUBSTITUTION,
                        archetype_family="sku_substitution",
                        gtin=event.gtin,
                        location=event.from_location,
                        lot_id=event.lot_id,
                        event=event,
                        score=excess,
                        threshold=Decimal("0.000000"),
                        features={
                            "pick_without_allocation_qty": f"{excess:.3f}",
                            "qty_out": f"{event.qty:.3f}",
                        },
                        context={"lot_id": event.lot_id},
                        components={
                            "allocated": available,
                            "picked": event.qty,
                        },
                    )
                )
        elif isinstance(event, CountEvent):
            count_key = (event.gtin, event.lot_id, event.location)
            recorded = on_hand[count_key]
            shortfall = recorded - event.observed_qty
            if shortfall > count_variance_threshold and not _gap_covers(
                state, event.occurred_at, source_id=event.source_id
            ):
                add(
                    _result(
                        state=state,
                        state_hash=state_hash,
                        reason_code=EvidenceReason.RECURRING_SHRINK,
                        archetype_family="recurring_shrink",
                        gtin=event.gtin,
                        location=event.location,
                        lot_id=event.lot_id,
                        event=event,
                        score=shortfall,
                        threshold=count_variance_threshold,
                        features={
                            "qty_out": f"{shortfall:.3f}",
                            "event_count": 1,
                        },
                        context={"lot_id": event.lot_id},
                        components={
                            "recorded_qty": recorded,
                            "observed_qty": event.observed_qty,
                        },
                    )
                )
            on_hand[count_key] = event.observed_qty

    # INN6 data gap: a data-quality finding. It never opens an inventory case.
    for gap in sorted(state.gaps.values(), key=lambda item: (item.opened_at, str(item.gap_id))):
        if gap.closed_at is not None and gap.closed_at <= reference_at:
            continue
        anchor_candidates = [event for event in data_events if event.occurred_at <= gap.opened_at]
        anchor = anchor_candidates[-1] if anchor_candidates else last_event
        add(
            _result(
                state=state,
                state_hash=state_hash,
                reason_code=EvidenceReason.DATA_GAP,
                archetype_family="data_gap",
                gtin="00000000",
                location="DOCK-1",
                lot_id=None,
                event=anchor,
                features={"data_gap": 1},
                context={"source_id": gap.source_id},
                components={
                    "gap_minutes": Decimal(
                        str(
                            max(
                                0.0,
                                ((gap.closed_at or reference_at) - gap.opened_at).total_seconds()
                                / 60.0,
                            )
                        )
                    )
                },
                zone_key="GLOBAL",
            )
        )

    findings.sort(
        key=lambda result: (
            result.evidence_window_start,
            result.family.value,
            result.reason_code.value,
            result.gtin,
            result.location_key,
            str(result.feature_window_ids[0]) if result.feature_window_ids else "",
        )
    )
    return tuple(findings)


__all__ = [
    "COLD_CHAIN_LIMIT_C",
    "INNATE_ARTIFACT_ID",
    "INNATE_ARTIFACT_VERSION",
    "INNATE_RULE_SPEC",
    "StaticTaskContext",
    "TaskContext",
    "detect_innate",
    "innate_artifact_bytes",
    "innate_artifact_id",
    "innate_artifact_manifest",
]

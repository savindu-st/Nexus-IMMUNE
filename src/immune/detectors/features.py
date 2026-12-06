"""Versioned Phase 4 feature pipeline over finalized windows.

Features are computed from the canonical event stream and the twin state. They never read
truth, injection metadata or holdout labels. The pipeline is batched and pure: the same
events and window options produce byte-identical feature values and hashes.

Window types follow the plan: hourly, eight-hour shift and daily. Rolling 24-hour and 7-day
counts are attached to hourly rows. Only windows that have closed at the watermark are
produced; provisional windows are never scored.
"""

from __future__ import annotations

import itertools
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from immune.domain.detection import (
    FEATURE_SCHEMA_VERSION,
    FEATURES_V2,
    FeatureKind,
    FeatureVector,
    feature_schema_hash,
)
from immune.domain.events import (
    AllocateEvent,
    CountEvent,
    DeallocateEvent,
    EventPayload,
    EventType,
    MoveEvent,
    PickEvent,
    PutawayEvent,
    ReceiptEvent,
    ReturnEvent,
    TemperatureEvent,
)
from immune.domain.time import ensure_utc
from immune.domain.twin_v2 import (
    ObligationStatus,
    TwinStateV2,
    feature_window_id_for,
)

DATA_EVENT_TYPES = frozenset(
    {
        EventType.RECEIPT,
        EventType.PUTAWAY,
        EventType.MOVE,
        EventType.ALLOCATE,
        EventType.DEALLOCATE,
        EventType.PICK,
        EventType.RETURN,
        EventType.COUNT,
        EventType.TEMPERATURE,
        EventType.ADJUSTMENT,
        EventType.QUARANTINE,
        EventType.RELEASE,
        EventType.FREEZE,
        EventType.UNFREEZE,
    }
)
CLOCK_OR_DECISION = frozenset(
    {
        EventType.TICK,
        EventType.SOURCE_HEARTBEAT,
        EventType.APPROVAL,
        EventType.REJECTION,
        EventType.OUTCOME,
    }
)

WINDOW_MINUTES: Mapping[str, int] = {"hourly": 60, "shift": 480, "daily": 1440}
FEATURE_VERSION = 2
TEMPERATURE_LIMIT_C = Decimal("8.00")
SHIFT_HOURS = (6, 14, 22)


def feature_schema_version() -> str:
    return FEATURE_SCHEMA_VERSION


def _q(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.001"))


def _dec(value: Decimal | int) -> str:
    if isinstance(value, int):
        value = Decimal(value)
    return f"{_q(value):.3f}"


def _quantized_seconds(value: timedelta) -> str:
    return _dec(Decimal(str(value.total_seconds() / 60.0)))


def _event_gtin(event: EventPayload, state: TwinStateV2) -> str | None:
    gtin = getattr(event, "gtin", None)
    if gtin:
        return str(gtin)
    if isinstance(event, TemperatureEvent):
        lot = state.lots.get(event.lot_id)
        if lot is not None and lot.gtin and lot.gtin != "00000000":
            return lot.gtin
    return None


def _event_location(event: EventPayload) -> str | None:
    for name in ("location", "to_location", "from_location"):
        value = getattr(event, name, None)
        if value:
            return str(value)
    return None


def _event_qty(event: EventPayload) -> Decimal:
    qty = getattr(event, "qty", None)
    if qty is None and isinstance(event, CountEvent):
        return event.observed_qty
    return Decimal(str(qty)) if qty is not None else Decimal("0")


def _event_lot(event: EventPayload) -> str:
    return str(getattr(event, "lot_id", "unknown"))


def _zone_for(location: str, state: TwinStateV2) -> str:
    model = state.locations.get(location)
    if model is not None and model.zone_id:
        return model.zone_id
    return location.split("-", 1)[0] if "-" in location else location


def _sku_metadata(gtin: str, state: TwinStateV2) -> tuple[str, str]:
    sku = state.skus.get(gtin)
    if sku is None:
        return "unknown", "C"
    return sku.family, sku.abc_class


def _shift_for(hour: int) -> int:
    if SHIFT_HOURS[0] <= hour < SHIFT_HOURS[1]:
        return 1
    if SHIFT_HOURS[1] <= hour < SHIFT_HOURS[2]:
        return 2
    return 0


def _abc_code(value: str) -> int:
    return {"A": 0, "B": 1, "C": 2}.get(value.upper(), 2)


def _window_start(at: datetime, minutes: int) -> datetime:
    at = ensure_utc(at)
    if minutes == 60:
        return at.replace(minute=0, second=0, microsecond=0)
    if minutes == 480:
        local_hour = at.hour
        base_hour = (local_hour // 8) * 8
        return at.replace(hour=base_hour, minute=0, second=0, microsecond=0)
    if minutes == 1440:
        return at.replace(hour=0, minute=0, second=0, microsecond=0)
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    buckets = int((at - epoch).total_seconds() // (minutes * 60))
    return epoch + timedelta(minutes=buckets * minutes)


def _window_key(at: datetime, window_type: str) -> datetime:
    return _window_start(at, WINDOW_MINUTES[window_type])


def _dwell_by_receipt(events: Sequence[EventPayload]) -> dict[Any, Decimal]:
    putaways: dict[tuple[str, str], list[datetime]] = defaultdict(list)
    for event in events:
        if isinstance(event, PutawayEvent):
            putaways[(event.gtin, event.lot_id)].append(event.occurred_at)
    for values in putaways.values():
        values.sort()
    dwell: dict[Any, Decimal] = {}
    for event in events:
        if not isinstance(event, ReceiptEvent):
            continue
        candidates = putaways.get((event.gtin, event.lot_id), [])
        later = next((value for value in candidates if value >= event.occurred_at), None)
        if later is not None:
            dwell[event.event_id] = Decimal(str((later - event.occurred_at).total_seconds() / 60.0))
    return dwell


def _confidence_for(
    gtin: str, location: str, state: TwinStateV2
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    candidates = [
        row
        for key, row in state.confidence.items()
        if key.gtin == gtin and key.location_id == location
    ]
    if not candidates:
        return Decimal("1.000000"), Decimal("1.000000"), Decimal("1.000000"), Decimal("1.000000")
    row = max(candidates, key=lambda item: item.value)
    return row.value, row.coverage, row.staleness, row.integrity


def _expiry_days(gtin: str, at: datetime, state: TwinStateV2) -> Decimal | None:
    values = [
        Decimal((lot.expiry - at.date()).days)
        for lot in state.lots.values()
        if lot.gtin == gtin and lot.expiry is not None
    ]
    return min(values) if values else None


def _obligation_counts(
    gtin: str, location: str, window_start: datetime, window_end: datetime, state: TwinStateV2
) -> tuple[int, int]:
    del window_start
    open_count = 0
    overdue = 0
    for obligation in state.obligations.values():
        if obligation.gtin != gtin or obligation.location_id != location:
            continue
        if obligation.opened_at > window_end:
            continue
        if obligation.status is not ObligationStatus.OPEN and (
            obligation.closed_at is None or obligation.closed_at <= window_end
        ):
            continue
        open_count += 1
        if obligation.deadline <= window_end:
            overdue += 1
    return open_count, overdue


def _transition_counts(events: Sequence[EventPayload]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    ordered = sorted(
        events,
        key=lambda event: (
            event.occurred_at,
            event.source_id,
            event.source_seq,
            str(event.event_id),
        ),
    )
    for left, right in itertools.pairwise(ordered):
        counts[f"transition.{left.type.value}_{right.type.value}"] += 1
        counts["transition.known"] += 1
    return dict(counts)


def _source_penalty(state: TwinStateV2, at: datetime) -> int:
    penalty = 0
    for gap in state.gaps.values():
        if gap.opened_at <= at and (gap.closed_at is None or gap.closed_at > at):
            penalty += 3
    return penalty


def _data_gap(state: TwinStateV2, at: datetime) -> int:
    return int(
        any(
            gap.opened_at <= at and (gap.closed_at is None or gap.closed_at > at)
            for gap in state.gaps.values()
        )
    )


def _last_bucket_by_entity(vectors: Sequence[FeatureVector]) -> dict[str, datetime]:
    latest: dict[str, datetime] = {}
    for vector in vectors:
        if vector.entity_key not in latest or vector.window_end > latest[vector.entity_key]:
            latest[vector.entity_key] = vector.window_end
    return latest


def build_feature_vectors(
    *,
    run_id: str,
    events: Sequence[EventPayload],
    state: TwinStateV2,
    state_hash: str,
    window_types: Sequence[str] = ("hourly",),
    watermark: datetime | None = None,
) -> tuple[FeatureVector, ...]:
    """Build finalized feature vectors. No truth, no provisional windows."""
    ordered = [
        event
        for event in events
        if event.type not in CLOCK_OR_DECISION and event.type in DATA_EVENT_TYPES
    ]
    ordered.sort(
        key=lambda event: (
            event.occurred_at,
            event.source_id,
            event.source_seq,
            str(event.event_id),
        )
    )
    if not ordered:
        return ()
    cutoff = (
        ensure_utc(watermark)
        if watermark is not None
        else max(event.occurred_at for event in ordered)
    )
    dwell = _dwell_by_receipt(ordered)
    built: list[FeatureVector] = []
    for window_type in window_types:
        if window_type not in WINDOW_MINUTES:
            raise ValueError(f"unsupported window type: {window_type!r}")
        minutes = WINDOW_MINUTES[window_type]
        buckets: dict[tuple[str, str, datetime], list[EventPayload]] = defaultdict(list)
        for event in ordered:
            gtin = _event_gtin(event, state)
            location = _event_location(event)
            if not gtin or not location:
                continue
            if event.occurred_at > cutoff:
                continue
            start = _window_key(event.occurred_at, window_type)
            end = start + timedelta(minutes=minutes)
            if end > cutoff:
                # Only finalized windows may be scored.
                continue
            buckets[(gtin, location, start)].append(event)
        final_ends: dict[tuple[str, str], datetime] = {}
        for gtin, location, start in buckets:
            end = start + timedelta(minutes=minutes)
            key = (gtin, location)
            if key not in final_ends or end > final_ends[key]:
                final_ends[key] = end
        for gtin, location, start in sorted(buckets):
            bucket = buckets[(gtin, location, start)]
            end = start + timedelta(minutes=minutes)
            vector = _vector_for_bucket(
                run_id=run_id,
                gtin=gtin,
                location=location,
                window_type=window_type,
                start=start,
                end=end,
                bucket=bucket,
                all_events=ordered,
                state=state,
                state_hash=state_hash,
                dwell=dwell,
                is_last=final_ends.get((gtin, location)) == end,
            )
            built.append(vector)
    built.sort(key=lambda row: (row.window_type, row.window_start, row.entity_key))
    hourly = [row for row in built if row.window_type == "hourly"]
    if hourly:
        rolling: list[FeatureVector] = []
        for vector in built:
            if vector.window_type != "hourly":
                rolling.append(vector)
                continue
            trailing = [
                row
                for row in hourly
                if row.entity_key == vector.entity_key and row.window_end <= vector.window_end
            ]
            day_count = sum(
                int(row.features.get("event_count", 0))
                for row in trailing
                if row.window_start >= vector.window_end - timedelta(hours=24)
            )
            week_count = sum(
                int(row.features.get("event_count", 0))
                for row in trailing
                if row.window_start >= vector.window_end - timedelta(days=7)
            )
            features = dict(vector.features)
            features["rolling_24h_event_count"] = day_count
            features["rolling_7d_event_count"] = week_count
            rolling.append(replace(vector, features=features))
        built = rolling
    return tuple(built)


def _vector_for_bucket(
    *,
    run_id: str,
    gtin: str,
    location: str,
    window_type: str,
    start: datetime,
    end: datetime,
    bucket: Sequence[EventPayload],
    all_events: Sequence[EventPayload],
    state: TwinStateV2,
    state_hash: str,
    dwell: Mapping[Any, Decimal],
    is_last: bool,
) -> FeatureVector:
    del all_events
    counts: Counter[str] = Counter()
    qty_in = Decimal("0")
    qty_out = Decimal("0")
    allocation_qty = Decimal("0")
    pick_without_allocation = Decimal("0")
    temp_values: list[Decimal] = []
    temp_breaches = 0
    serial_counts: Counter[str] = Counter()
    task_count = 0
    putaway_from_bin = 0
    times: list[datetime] = []
    allocated_by_key: dict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    receipt_dwells: list[Decimal] = []
    lots: set[str] = set()
    for event in sorted(
        bucket, key=lambda row: (row.occurred_at, row.source_id, row.source_seq, str(row.event_id))
    ):
        counts[event.type.value] += 1
        times.append(event.occurred_at)
        lots.add(_event_lot(event))
        if getattr(event, "task_id", None):
            task_count += 1
        if getattr(event, "serial", None):
            serial_counts[str(event.serial)] += 1
        if isinstance(event, ReceiptEvent):
            qty_in += event.qty
            if event.event_id in dwell:
                receipt_dwells.append(dwell[event.event_id])
        elif isinstance(event, ReturnEvent):
            qty_in += event.qty
        elif isinstance(event, PutawayEvent):
            qty_in += event.qty
            qty_out += event.qty
            if not event.from_location.startswith("DOCK"):
                putaway_from_bin += 1
        elif isinstance(event, MoveEvent):
            qty_in += event.qty
            qty_out += event.qty
        elif isinstance(event, AllocateEvent):
            allocation_qty += event.qty
            allocated_by_key[(event.gtin, event.lot_id, event.location)] += event.qty
        elif isinstance(event, DeallocateEvent):
            key = (event.gtin, event.lot_id, event.location)
            allocated_by_key[key] = max(Decimal("0"), allocated_by_key[key] - event.qty)
        elif isinstance(event, PickEvent):
            qty_out += event.qty
            key = (event.gtin, event.lot_id, event.from_location)
            available = allocated_by_key[key]
            excess = max(Decimal("0"), event.qty - available)
            pick_without_allocation += excess
            allocated_by_key[key] = max(Decimal("0"), available - event.qty)
        elif isinstance(event, TemperatureEvent):
            temp_values.append(event.temp_c)
            if event.temp_c > TEMPERATURE_LIMIT_C:
                temp_breaches += 1
        elif isinstance(event, CountEvent):
            continue
    gaps = [
        Decimal(str((right - left).total_seconds() / 60.0))
        for left, right in itertools.pairwise(sorted(times))
    ]
    max_gap = max(gaps) if gaps else Decimal("0")
    since_last = Decimal(str(max(0.0, (end - max(times)).total_seconds() / 60.0)))
    event_count = len(bucket)
    open_obligations, overdue = _obligation_counts(gtin, location, start, end, state)
    confidence, coverage, staleness, integrity = _confidence_for(gtin, location, state)
    family, abc_class = _sku_metadata(gtin, state)
    zone = _zone_for(location, state)
    negative_available = 0
    if is_last:
        for balance_key, balance in state.balances.items():
            if (
                balance_key.gtin == gtin
                and balance_key.location_id == location
                and balance.available < 0
            ):
                negative_available += 1
    expiry = _expiry_days(gtin, end, state)
    features: dict[str, int | str] = {
        "event_count": event_count,
        "observed_events": event_count,
        "expected_events": max(event_count, event_count + overdue),
        "qty_in": _dec(qty_in),
        "qty_out": _dec(qty_out),
        "allocation_qty": _dec(allocation_qty),
        "open_obligations": open_obligations,
        "overdue_obligations": overdue,
        "negative_available": negative_available,
        "duplicate_serial": sum(max(0, count - 1) for count in serial_counts.values()),
        "max_gap_minutes": _dec(max_gap),
        "time_since_last_scan_minutes": _dec(since_last),
        "dwell_p50_minutes": _dec(
            statistics.median(receipt_dwells) if receipt_dwells else Decimal("0")
        ),
        "temp_max_c": _dec(max(temp_values) if temp_values else Decimal("0")),
        "temp_breaches": temp_breaches,
        "graph_degree": sum(1 for edge in state.graph_edges.values() if edge.gtin == gtin),
        "zone_degree": sum(1 for model in state.locations.values() if model.zone_id == zone),
        "source_health_penalty": _source_penalty(state, end),
        "confidence": f"{confidence:.6f}",
        "coverage": f"{coverage:.6f}",
        "staleness": f"{staleness:.6f}",
        "integrity": f"{integrity:.6f}",
        "lot_count": sum(1 for lot in state.lots.values() if lot.gtin == gtin),
        "serial_count": sum(1 for serial in state.serials.values() if serial.gtin == gtin),
        "expiry_min_days": _dec(expiry if expiry is not None else Decimal("0")),
        "task_count": task_count,
        "data_gap": _data_gap(state, end),
        "shift": _shift_for(end.hour),
        "day_type": int(end.weekday() >= 5),
        "hour": end.hour,
        "day_of_week": end.weekday(),
        "abc_class": _abc_code(abc_class),
        "putaway_from_bin": putaway_from_bin,
        "pick_without_allocation_qty": _dec(pick_without_allocation),
        "rolling_24h_event_count": 0,
        "rolling_7d_event_count": 0,
        "is_last_window": int(is_last),
        **{f"count.{name}": value for name, value in sorted(counts.items())},
        **_transition_counts(bucket),
    }
    feature_window_id = feature_window_id_for(
        run_id, f"{gtin}|{location}", window_type, start, end, FEATURE_VERSION
    )
    latest_event = max(bucket, key=lambda row: (row.occurred_at, row.source_seq))
    return FeatureVector(
        feature_window_id=feature_window_id,
        run_id=run_id,
        entity_key=f"{gtin}|{location}",
        gtin=gtin,
        location_key=location,
        zone_key=zone,
        lot_id=max(sorted(lots)) if lots else None,
        sku_family=family,
        abc_class=abc_class,
        window_type=window_type,
        window_start=start,
        window_end=end,
        feature_version=FEATURE_VERSION,
        state_revision=state.state_revision,
        state_hash=state_hash,
        features=features,
        canonical_key=latest_event.occurred_at.isoformat(),
        event_ids=tuple(
            event.event_id
            for event in sorted(
                bucket,
                key=lambda row: (row.occurred_at, row.source_id, row.source_seq, str(row.event_id)),
            )[-8:]
        ),
    )


def feature_matrix(vectors: Sequence[FeatureVector], names: Sequence[str]) -> list[list[float]]:
    """Dense numeric matrix for the Stage 2 detectors."""
    rows: list[list[float]] = []
    for vector in vectors:
        row: list[float] = []
        for name in names:
            value = vector.features.get(name, 0)
            row.append(float(Decimal(str(value))))
        rows.append(row)
    return rows


def feature_schema() -> tuple[str, ...]:
    return tuple(spec.name for spec in FEATURES_V2)


def feature_specs() -> tuple[Any, ...]:
    return FEATURES_V2


def feature_kinds() -> Mapping[str, FeatureKind]:
    return {spec.name: spec.kind for spec in FEATURES_V2}


def _unused(_: Iterable[Any]) -> None:
    return None


__all__ = [
    "DATA_EVENT_TYPES",
    "FEATURE_VERSION",
    "WINDOW_MINUTES",
    "build_feature_vectors",
    "feature_kinds",
    "feature_matrix",
    "feature_schema",
    "feature_schema_hash",
    "feature_schema_version",
    "feature_specs",
]

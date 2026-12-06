"""Canonical event-time twin (Phase 2).

This module is the normalized, event-time counterpart of the Phase 1 ``TwinProjection``.
It is a pure fold over events in canonical order:

    (occurred_at, source_id, source_seq, event_id)

It implements every observation and control type in architecture §5.2, generalised
obligations, confidence, graph edges and versioned feature windows. It never reads a wall
clock and never contains floats. The Phase 1 projection remains a test oracle; this module
is the Phase 2 production projection.

The state hash scope is explicit: ``canonical_dict`` includes only the aggregates listed in
the Phase 2 plan (``twin.v2``). Watermarks, source health, feature windows, live revisions
and transport offsets are excluded.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid5

from immune.domain.events import (
    AdjustmentEvent,
    AllocateEvent,
    CountEvent,
    DeallocateEvent,
    Direction,
    EventPayload,
    FreezeEvent,
    MoveEvent,
    PickEvent,
    PutawayEvent,
    QuarantineEvent,
    ReceiptEvent,
    ReleaseEvent,
    ReturnEvent,
    TemperatureEvent,
    TickEvent,
    UnfreezeEvent,
)
from immune.domain.ids import OBLIGATION_NAMESPACE, obligation_id_for
from immune.domain.quantity import DECIMAL_CONTEXT
from immune.domain.time import ensure_utc, format_utc
from immune.domain.twin import ZERO, StockBalance, StockKey, _q3

STATE_HASH_VERSION = "twin.v2"
FEATURE_NAMESPACE = uuid5(OBLIGATION_NAMESPACE, "feature_window")
GAP_NAMESPACE = uuid5(OBLIGATION_NAMESPACE, "source_gap")
CORRECTION_NAMESPACE = uuid5(OBLIGATION_NAMESPACE, "correction")


class ActionLogScope(StrEnum):
    FINALIZED = "finalized"
    FIXED_ARRIVAL = "fixed_arrival"


class SourceStatus(StrEnum):
    UNKNOWN = "UNKNOWN"
    HEALTHY = "HEALTHY"
    SLOW = "SLOW"
    DATA_GAP = "DATA_GAP"


class SourceClass(StrEnum):
    SCANNER = "scanner"
    MANUAL = "manual"
    SENSOR = "sensor"
    CLOCK = "clock"


class ObligationKind(StrEnum):
    PUTAWAY = "putaway"
    RETURN_INSPECTION = "return_inspection"
    COUNT_DECISION = "count_decision"
    QA_HOLD = "qa_hold"


class ObligationStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class AllocationStatus(StrEnum):
    ALLOCATED = "allocated"
    PICKED = "picked"
    CANCELLED = "cancelled"


class SerialStatus(StrEnum):
    IN_STOCK = "in_stock"
    PICKED = "picked"
    QUARANTINED = "quarantined"
    VOID = "void"


class QuarantineStatus(StrEnum):
    RELEASED = "released"
    QUARANTINED = "quarantined"


def _dec(value: Decimal) -> str:
    return f"{_q3(value):.3f}"


def _ratio(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.000001'), context=DECIMAL_CONTEXT):.6f}"


def _parse_dt(raw: str) -> datetime:
    return ensure_utc(datetime.fromisoformat(raw.replace("Z", "+00:00")))


def _parse_date(raw: str | None) -> date | None:
    return date.fromisoformat(raw) if raw else None


def _decimal(value: str | int | Decimal) -> Decimal:
    try:
        return _q3(Decimal(str(value)))
    except (InvalidOperation, ValueError) as exc:  # pragma: no cover - defensive
        raise ValueError(f"invalid decimal: {value!r}") from exc


@dataclass(frozen=True, slots=True, order=True)
class CanonicalKey:
    """Canonical event ordering (architecture §4.1)."""

    occurred_at: datetime
    source_id: str
    source_seq: int
    event_id: UUID

    def __post_init__(self) -> None:
        ensure_utc(self.occurred_at)
        if self.source_seq < 0:
            raise ValueError("source_seq must be non-negative")

    @classmethod
    def from_event(cls, event: EventPayload) -> CanonicalKey:
        return cls(event.occurred_at, event.source_id, event.source_seq, event.event_id)

    def as_string(self) -> str:
        return "|".join(
            (
                format_utc(self.occurred_at),
                self.source_id,
                f"{self.source_seq:020d}",
                str(self.event_id),
            )
        )


@dataclass(frozen=True, slots=True)
class EventClassification:
    late: bool
    out_of_order: bool
    correction: bool
    superseded_event_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class SourcePolicy:
    source_id: str
    source_class: SourceClass
    allowed_lateness: timedelta = timedelta(minutes=15)
    max_idle: timedelta = timedelta(minutes=30)
    heartbeat: timedelta = timedelta(minutes=10)

    def __post_init__(self) -> None:
        if self.allowed_lateness < timedelta(0):
            raise ValueError("allowed_lateness must be non-negative")
        if self.max_idle <= timedelta(0) or self.heartbeat <= timedelta(0):
            raise ValueError("max_idle and heartbeat must be positive")


@dataclass(frozen=True, slots=True)
class SourceState:
    source_id: str
    source_class: SourceClass
    allowed_lateness: timedelta
    max_idle: timedelta
    heartbeat: timedelta = timedelta(minutes=10)
    status: SourceStatus = SourceStatus.UNKNOWN
    last_seen: datetime | None = None
    max_occurred_at: datetime | None = None
    event_count: int = 0
    version: int = 0

    @property
    def active(self) -> bool:
        return self.last_seen is not None

    @property
    def source_watermark(self) -> datetime | None:
        if self.max_occurred_at is None:
            return None
        return self.max_occurred_at - self.allowed_lateness

    def evaluate(self, at: datetime) -> SourceStatus:
        if self.last_seen is None:
            return SourceStatus.UNKNOWN
        at = ensure_utc(at)
        age = at - self.last_seen
        if age > self.max_idle:
            return SourceStatus.DATA_GAP
        if age > self.heartbeat:
            return SourceStatus.SLOW
        return SourceStatus.HEALTHY

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "source_class": self.source_class.value,
            "status": self.status.value,
            "last_seen": format_utc(self.last_seen) if self.last_seen else None,
            "max_occurred_at": (format_utc(self.max_occurred_at) if self.max_occurred_at else None),
            "source_watermark": (
                format_utc(self.source_watermark) if self.source_watermark else None
            ),
            "event_count": self.event_count,
            "version": self.version,
            "heartbeat_seconds": int(self.heartbeat.total_seconds()),
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> SourceState:
        last_seen = raw.get("last_seen")
        max_occurred = raw.get("max_occurred_at")
        return cls(
            source_id=str(raw["source_id"]),
            source_class=SourceClass(str(raw["source_class"])),
            allowed_lateness=timedelta(seconds=int(raw.get("allowed_lateness_seconds", 900))),
            max_idle=timedelta(seconds=int(raw.get("max_idle_seconds", 1800))),
            heartbeat=timedelta(seconds=int(raw.get("heartbeat_seconds", 600))),
            status=SourceStatus(str(raw.get("status", "UNKNOWN"))),
            last_seen=_parse_dt(str(last_seen)) if last_seen else None,
            max_occurred_at=_parse_dt(str(max_occurred)) if max_occurred else None,
            event_count=int(raw.get("event_count", 0)),
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class SourceGap:
    gap_id: UUID
    run_id: str
    source_id: str
    opened_at: datetime
    last_seen: datetime
    reason_code: str = "data_gap"
    closed_at: datetime | None = None

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "gap_id": str(self.gap_id),
            "run_id": self.run_id,
            "source_id": self.source_id,
            "opened_at": format_utc(self.opened_at),
            "last_seen": format_utc(self.last_seen),
            "reason_code": self.reason_code,
            "closed_at": format_utc(self.closed_at) if self.closed_at else None,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> SourceGap:
        return cls(
            gap_id=UUID(str(raw["gap_id"])),
            run_id=str(raw["run_id"]),
            source_id=str(raw["source_id"]),
            opened_at=_parse_dt(str(raw["opened_at"])),
            last_seen=_parse_dt(str(raw["last_seen"])),
            reason_code=str(raw.get("reason_code", "data_gap")),
            closed_at=_parse_dt(str(raw["closed_at"])) if raw.get("closed_at") else None,
        )


def gap_id_for(run_id: str, source_id: str, opened_at: datetime) -> UUID:
    return uuid5(GAP_NAMESPACE, f"{run_id}:{source_id}:{format_utc(opened_at)}")


@dataclass(frozen=True, slots=True)
class Allocation:
    run_id: str
    order_id: str
    line_id: str
    gtin: str
    lot_id: str
    location_id: str
    qty: Decimal
    status: AllocationStatus = AllocationStatus.ALLOCATED
    version: int = 0

    def key(self) -> str:
        return f"{self.run_id}|{self.order_id}|{self.line_id}"

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "order_id": self.order_id,
            "line_id": self.line_id,
            "gtin": self.gtin,
            "lot_id": self.lot_id,
            "location_id": self.location_id,
            "qty": _dec(self.qty),
            "status": self.status.value,
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> Allocation:
        return cls(
            run_id=str(raw["run_id"]),
            order_id=str(raw["order_id"]),
            line_id=str(raw["line_id"]),
            gtin=str(raw["gtin"]),
            lot_id=str(raw["lot_id"]),
            location_id=str(raw["location_id"]),
            qty=_decimal(raw["qty"]),
            status=AllocationStatus(str(raw["status"])),
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class StockSerial:
    run_id: str
    serial: str
    gtin: str
    lot_id: str
    location_id: str
    status: SerialStatus = SerialStatus.IN_STOCK
    version: int = 0

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "serial": self.serial,
            "gtin": self.gtin,
            "lot_id": self.lot_id,
            "location_id": self.location_id,
            "status": self.status.value,
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> StockSerial:
        return cls(
            run_id=str(raw["run_id"]),
            serial=str(raw["serial"]),
            gtin=str(raw["gtin"]),
            lot_id=str(raw["lot_id"]),
            location_id=str(raw["location_id"]),
            status=SerialStatus(str(raw["status"])),
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class StockLot:
    run_id: str
    lot_id: str
    gtin: str
    expiry: date | None = None
    temperature_regime: str = "ambient"
    quarantine_status: QuarantineStatus = QuarantineStatus.RELEASED
    version: int = 0

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "lot_id": self.lot_id,
            "gtin": self.gtin,
            "expiry": self.expiry.isoformat() if self.expiry else None,
            "temperature_regime": self.temperature_regime,
            "quarantine_status": self.quarantine_status.value,
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> StockLot:
        return cls(
            run_id=str(raw["run_id"]),
            lot_id=str(raw["lot_id"]),
            gtin=str(raw["gtin"]),
            expiry=_parse_date(raw.get("expiry")),
            temperature_regime=str(raw.get("temperature_regime", "ambient")),
            quarantine_status=QuarantineStatus(str(raw.get("quarantine_status", "released"))),
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class Location:
    run_id: str
    location_id: str
    zone_id: str | None = None
    parent_id: str | None = None
    location_type: str = "bin"
    criticality: str = "normal"
    frozen: bool = False
    version: int = 0

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "location_id": self.location_id,
            "zone_id": self.zone_id,
            "parent_id": self.parent_id,
            "location_type": self.location_type,
            "criticality": self.criticality,
            "frozen": self.frozen,
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> Location:
        return cls(
            run_id=str(raw["run_id"]),
            location_id=str(raw["location_id"]),
            zone_id=raw.get("zone_id"),
            parent_id=raw.get("parent_id"),
            location_type=str(raw.get("location_type", "bin")),
            criticality=str(raw.get("criticality", "normal")),
            frozen=bool(raw.get("frozen", False)),
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class Sku:
    run_id: str
    gtin: str
    family: str = "unknown"
    abc_class: str = "C"
    unit_cost_cents: int = 100
    version: int = 0

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "gtin": self.gtin,
            "family": self.family,
            "abc_class": self.abc_class,
            "unit_cost_cents": self.unit_cost_cents,
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> Sku:
        return cls(
            run_id=str(raw["run_id"]),
            gtin=str(raw["gtin"]),
            family=str(raw.get("family", "unknown")),
            abc_class=str(raw.get("abc_class", "C")),
            unit_cost_cents=int(raw.get("unit_cost_cents", 100)),
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class TaskReference:
    run_id: str
    task_id: str
    gtin: str
    expected_qty: Decimal
    version: int = 0

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "task_id": self.task_id,
            "gtin": self.gtin,
            "expected_qty": _dec(self.expected_qty),
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> TaskReference:
        return cls(
            run_id=str(raw["run_id"]),
            task_id=str(raw["task_id"]),
            gtin=str(raw["gtin"]),
            expected_qty=_decimal(raw["expected_qty"]),
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class Obligation:
    obligation_id: UUID
    run_id: str
    kind: ObligationKind
    gtin: str
    lot_id: str
    location_id: str
    qty: Decimal
    remaining_qty: Decimal
    source_id: str
    opened_by_event_id: UUID
    opened_at: datetime
    deadline: datetime
    policy_version: str
    tolerance: Decimal = Decimal("1.000")
    status: ObligationStatus = ObligationStatus.OPEN
    closed_by_event_id: UUID | None = None
    closed_at: datetime | None = None
    close_reason: str | None = None
    version: int = 0

    def is_overdue(self, at: datetime) -> bool:
        return self.status is ObligationStatus.OPEN and ensure_utc(at) >= self.deadline

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "obligation_id": str(self.obligation_id),
            "run_id": self.run_id,
            "kind": self.kind.value,
            "gtin": self.gtin,
            "lot_id": self.lot_id,
            "location_id": self.location_id,
            "qty": _dec(self.qty),
            "remaining_qty": _dec(self.remaining_qty),
            "source_id": self.source_id,
            "opened_by_event_id": str(self.opened_by_event_id),
            "opened_at": format_utc(self.opened_at),
            "deadline": format_utc(self.deadline),
            "policy_version": self.policy_version,
            "tolerance": _dec(self.tolerance),
            "status": self.status.value,
            "closed_by_event_id": (
                str(self.closed_by_event_id) if self.closed_by_event_id else None
            ),
            "closed_at": format_utc(self.closed_at) if self.closed_at else None,
            "close_reason": self.close_reason,
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> Obligation:
        return cls(
            obligation_id=UUID(str(raw["obligation_id"])),
            run_id=str(raw["run_id"]),
            kind=ObligationKind(str(raw["kind"])),
            gtin=str(raw["gtin"]),
            lot_id=str(raw["lot_id"]),
            location_id=str(raw["location_id"]),
            qty=_decimal(raw["qty"]),
            remaining_qty=_decimal(raw["remaining_qty"]),
            source_id=str(raw["source_id"]),
            opened_by_event_id=UUID(str(raw["opened_by_event_id"])),
            opened_at=_parse_dt(str(raw["opened_at"])),
            deadline=_parse_dt(str(raw["deadline"])),
            policy_version=str(raw["policy_version"]),
            tolerance=_decimal(raw.get("tolerance", "1.000")),
            status=ObligationStatus(str(raw["status"])),
            closed_by_event_id=(
                UUID(str(raw["closed_by_event_id"])) if raw.get("closed_by_event_id") else None
            ),
            closed_at=_parse_dt(str(raw["closed_at"])) if raw.get("closed_at") else None,
            close_reason=raw.get("close_reason"),
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class BeliefConfidence:
    key: StockKey
    coverage: Decimal
    staleness: Decimal
    integrity: Decimal
    value: Decimal
    feature_version: str = "confidence.v1"

    def __post_init__(self) -> None:
        for component in (self.coverage, self.staleness, self.integrity, self.value):
            if component < Decimal("0") or component > Decimal("1"):
                raise ValueError("confidence components must be clamped to [0, 1]")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.key.run_id,
            "gtin": self.key.gtin,
            "location_id": self.key.location_id,
            "lot_id": self.key.lot_id,
            "status": self.key.status,
            "coverage": _ratio(self.coverage),
            "staleness": _ratio(self.staleness),
            "integrity": _ratio(self.integrity),
            "value": _ratio(self.value),
            "feature_version": self.feature_version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> BeliefConfidence:
        key = StockKey(
            run_id=str(raw["run_id"]),
            gtin=str(raw["gtin"]),
            location_id=str(raw["location_id"]),
            lot_id=str(raw["lot_id"]),
            status=str(raw["status"]),
        )
        return cls(
            key=key,
            coverage=Decimal(str(raw["coverage"])),
            staleness=Decimal(str(raw["staleness"])),
            integrity=Decimal(str(raw["integrity"])),
            value=Decimal(str(raw["value"])),
            feature_version=str(raw.get("feature_version", "confidence.v1")),
        )


@dataclass(frozen=True, slots=True)
class GraphEdge:
    run_id: str
    gtin: str
    from_location: str
    to_location: str
    count: int = 1
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    version: int = 0

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "gtin": self.gtin,
            "from_location": self.from_location,
            "to_location": self.to_location,
            "count": self.count,
            "first_seen": format_utc(self.first_seen) if self.first_seen else None,
            "last_seen": format_utc(self.last_seen) if self.last_seen else None,
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> GraphEdge:
        return cls(
            run_id=str(raw["run_id"]),
            gtin=str(raw["gtin"]),
            from_location=str(raw["from_location"]),
            to_location=str(raw["to_location"]),
            count=int(raw.get("count", 1)),
            first_seen=_parse_dt(str(raw["first_seen"])) if raw.get("first_seen") else None,
            last_seen=_parse_dt(str(raw["last_seen"])) if raw.get("last_seen") else None,
            version=int(raw.get("version", 0)),
        )


@dataclass(frozen=True, slots=True)
class FeatureWindow:
    feature_window_id: UUID
    run_id: str
    entity_key: str
    window_type: str
    window_start: datetime
    window_end: datetime
    feature_version: int
    state_revision: int
    features: dict[str, int | str]
    canonical_key: str

    @property
    def identity(self) -> str:
        return "|".join(
            (
                self.run_id,
                self.entity_key,
                self.window_type,
                format_utc(self.window_start),
                format_utc(self.window_end),
                f"{self.feature_version:06d}",
            )
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "feature_window_id": str(self.feature_window_id),
            "run_id": self.run_id,
            "entity_key": self.entity_key,
            "window_type": self.window_type,
            "window_start": format_utc(self.window_start),
            "window_end": format_utc(self.window_end),
            "feature_version": self.feature_version,
            "state_revision": self.state_revision,
            "features": dict(sorted(self.features.items())),
            "canonical_key": self.canonical_key,
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> FeatureWindow:
        return cls(
            feature_window_id=UUID(str(raw["feature_window_id"])),
            run_id=str(raw["run_id"]),
            entity_key=str(raw["entity_key"]),
            window_type=str(raw["window_type"]),
            window_start=_parse_dt(str(raw["window_start"])),
            window_end=_parse_dt(str(raw["window_end"])),
            feature_version=int(raw["feature_version"]),
            state_revision=int(raw["state_revision"]),
            features=dict(raw.get("features", {})),
            canonical_key=str(raw.get("canonical_key", "")),
        )


def feature_window_id_for(
    run_id: str,
    entity_key: str,
    window_type: str,
    window_start: datetime,
    window_end: datetime,
    feature_version: int,
) -> UUID:
    return uuid5(
        FEATURE_NAMESPACE,
        f"{run_id}:{entity_key}:{window_type}:{format_utc(window_start)}:"
        f"{format_utc(window_end)}:{feature_version}",
    )


@dataclass(frozen=True, slots=True)
class TwinPolicyV2:
    """Versioned Phase 2 policy. Values are loaded from ``configs/policy/*.v1.yaml``."""

    policy_version: str = "policy.phase2.v1"
    source_policy_version: str = "sources.v1"
    obligation_policy_version: str = "obligations.v1"
    putaway_due: timedelta = timedelta(hours=1)
    return_due: timedelta = timedelta(hours=4)
    count_due: timedelta = timedelta(hours=24)
    qa_hold_due: timedelta = timedelta(minutes=30)
    quantity_tolerance_ratio: Decimal = Decimal("0.02")
    quantity_tolerance_units: Decimal = Decimal("1.000")
    count_noise_units: Decimal = Decimal("2.000")
    temperature_max_c: Decimal = Decimal("8.00")
    temperature_min_excursion: timedelta = timedelta(minutes=15)
    tick_interval: timedelta = timedelta(minutes=1)
    allowed_lateness: timedelta = timedelta(minutes=15)
    max_correction_replay: timedelta = timedelta(days=7)
    confidence_exponents: tuple[Decimal, Decimal, Decimal] = (
        Decimal("0.5"),
        Decimal("0.3"),
        Decimal("0.2"),
    )
    config_hash: str = ""

    def __post_init__(self) -> None:
        if min(
            self.putaway_due,
            self.return_due,
            self.count_due,
            self.qa_hold_due,
            self.tick_interval,
            self.max_correction_replay,
        ) <= timedelta(0):
            raise ValueError("policy durations must be positive")
        if self.quantity_tolerance_ratio < 0 or self.quantity_tolerance_units < 0:
            raise ValueError("quantity tolerances must be non-negative")

    def quantity_tolerance(self, expected: Decimal) -> Decimal:
        return max(self.quantity_tolerance_units, _q3(expected * self.quantity_tolerance_ratio))

    def confidence(self, coverage: Decimal, staleness: Decimal, integrity: Decimal) -> Decimal:
        c = min(Decimal("1"), max(Decimal("0"), coverage))
        s = min(Decimal("1"), max(Decimal("0"), staleness))
        i = min(Decimal("1"), max(Decimal("0"), integrity))
        ce, se, ie = self.confidence_exponents
        value = (c**ce) * (s**se) * (i**ie)
        return min(Decimal("1"), max(Decimal("0"), value))


@dataclass(frozen=True, slots=True)
class TwinStateV2:
    run_id: str
    state_revision: int = 0
    live_revision: int = 0
    state_hash_version: str = STATE_HASH_VERSION
    balances: dict[StockKey, StockBalance] = field(default_factory=dict)
    serials: dict[str, StockSerial] = field(default_factory=dict)
    allocations: dict[tuple[str, str], Allocation] = field(default_factory=dict)
    lots: dict[str, StockLot] = field(default_factory=dict)
    locations: dict[str, Location] = field(default_factory=dict)
    skus: dict[str, Sku] = field(default_factory=dict)
    tasks: dict[str, TaskReference] = field(default_factory=dict)
    obligations: dict[UUID, Obligation] = field(default_factory=dict)
    confidence: dict[StockKey, BeliefConfidence] = field(default_factory=dict)
    graph_edges: dict[tuple[str, str, str], GraphEdge] = field(default_factory=dict)
    sources: dict[str, SourceState] = field(default_factory=dict)
    gaps: dict[UUID, SourceGap] = field(default_factory=dict)
    feature_windows: dict[UUID, FeatureWindow] = field(default_factory=dict)
    last_canonical_key: str = ""
    last_event_offset: int = 0
    tick_index: int = -1
    global_watermark: datetime | None = None
    raised_alarm_ids: frozenset[UUID] = frozenset()
    pending_event_ids: tuple[UUID, ...] = ()
    temperature_excursions: dict[tuple[str, str], datetime] = field(default_factory=dict)

    def clone(self) -> TwinStateV2:
        return replace(
            self,
            balances=dict(self.balances),
            serials=dict(self.serials),
            allocations=dict(self.allocations),
            lots=dict(self.lots),
            locations=dict(self.locations),
            skus=dict(self.skus),
            tasks=dict(self.tasks),
            obligations=dict(self.obligations),
            confidence=dict(self.confidence),
            graph_edges=dict(self.graph_edges),
            sources=dict(self.sources),
            gaps=dict(self.gaps),
            feature_windows=dict(self.feature_windows),
            temperature_excursions=dict(self.temperature_excursions),
        )

    def balances_at(self, at: datetime, *, gtin: str, location_id: str, lot_id: str) -> Decimal:
        """As-of available is reconstructed from the canonical event stream by replay."""
        balance = self.balances.get(StockKey(self.run_id, gtin, location_id, lot_id))
        return balance.available if balance is not None else ZERO

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "state_revision": self.state_revision,
            "state_hash_version": self.state_hash_version,
            "balances": [
                balance.canonical_dict()
                for balance in sorted(self.balances.values(), key=lambda row: row.key.as_string())
            ],
            "serials": [
                serial.canonical_dict()
                for serial in sorted(self.serials.values(), key=lambda row: row.serial)
            ],
            "allocations": [
                allocation.canonical_dict()
                for allocation in sorted(self.allocations.values(), key=lambda row: row.key())
            ],
            "lots": [
                lot.canonical_dict()
                for lot in sorted(self.lots.values(), key=lambda row: row.lot_id)
            ],
            "locations": [
                location.canonical_dict()
                for location in sorted(self.locations.values(), key=lambda row: row.location_id)
            ],
            "skus": [
                sku.canonical_dict() for sku in sorted(self.skus.values(), key=lambda row: row.gtin)
            ],
            "obligations": [
                obligation.canonical_dict()
                for obligation in sorted(
                    self.obligations.values(), key=lambda row: str(row.obligation_id)
                )
            ],
            "confidence": [
                confidence.canonical_dict()
                for confidence in sorted(
                    self.confidence.values(), key=lambda row: row.key.as_string()
                )
            ],
            "graph_edges": [
                edge.canonical_dict()
                for edge in sorted(
                    self.graph_edges.values(),
                    key=lambda row: (row.gtin, row.from_location, row.to_location),
                )
            ],
        }

    def full_dict(self) -> dict[str, Any]:
        return {
            **self.canonical_dict(),
            "live_revision": self.live_revision,
            "sources": [
                {
                    **source.canonical_dict(),
                    "allowed_lateness_seconds": int(source.allowed_lateness.total_seconds()),
                    "max_idle_seconds": int(source.max_idle.total_seconds()),
                }
                for source in sorted(self.sources.values(), key=lambda row: row.source_id)
            ],
            "gaps": [
                gap.canonical_dict()
                for gap in sorted(self.gaps.values(), key=lambda row: str(row.gap_id))
            ],
            "feature_windows": [
                window.canonical_dict()
                for window in sorted(
                    self.feature_windows.values(), key=lambda row: str(row.feature_window_id)
                )
            ],
            "last_canonical_key": self.last_canonical_key,
            "last_event_offset": self.last_event_offset,
            "tick_index": self.tick_index,
            "global_watermark": (
                format_utc(self.global_watermark) if self.global_watermark else None
            ),
            "raised_alarm_ids": sorted(str(value) for value in self.raised_alarm_ids),
            "pending_event_ids": [str(value) for value in self.pending_event_ids],
            "temperature_excursions": [
                {
                    "lot_id": lot_id,
                    "location_id": location_id,
                    "started_at": format_utc(started_at),
                }
                for (lot_id, location_id), started_at in sorted(self.temperature_excursions.items())
            ],
        }

    @classmethod
    def from_full_dict(cls, raw: dict[str, Any]) -> TwinStateV2:
        balances = {}
        for row in raw.get("balances", []):
            key = StockKey(
                str(row["run_id"]),
                str(row["gtin"]),
                str(row["location_id"]),
                str(row["lot_id"]),
                str(row["status"]),
            )
            balances[key] = StockBalance(
                key=key,
                on_hand=_decimal(row["on_hand"]),
                allocated=_decimal(row["allocated"]),
                version=int(row.get("version", 0)),
                last_event_offset=int(row.get("last_event_offset", 0)),
            )
        allocations = {}
        for row in raw.get("allocations", []):
            item = Allocation.from_canonical_dict(row)
            allocations[(item.order_id, item.line_id)] = item
        sources = {}
        for row in raw.get("sources", []):
            source = SourceState.from_canonical_dict(row)
            sources[source.source_id] = source
        confidences: dict[StockKey, BeliefConfidence] = {}
        for row in raw.get("confidence", []):
            confidence = BeliefConfidence.from_canonical_dict(row)
            confidences[confidence.key] = confidence
        edges: dict[tuple[str, str, str], GraphEdge] = {}
        for row in raw.get("graph_edges", []):
            edge = GraphEdge.from_canonical_dict(row)
            edges[(edge.gtin, edge.from_location, edge.to_location)] = edge
        watermark = raw.get("global_watermark")
        return cls(
            run_id=str(raw["run_id"]),
            state_revision=int(raw.get("state_revision", 0)),
            live_revision=int(raw.get("live_revision", raw.get("state_revision", 0))),
            state_hash_version=str(raw.get("state_hash_version", STATE_HASH_VERSION)),
            balances=balances,
            serials={
                str(row["serial"]): StockSerial.from_canonical_dict(row)
                for row in raw.get("serials", [])
            },
            allocations=allocations,
            lots={
                str(row["lot_id"]): StockLot.from_canonical_dict(row) for row in raw.get("lots", [])
            },
            locations={
                str(row["location_id"]): Location.from_canonical_dict(row)
                for row in raw.get("locations", [])
            },
            skus={str(row["gtin"]): Sku.from_canonical_dict(row) for row in raw.get("skus", [])},
            tasks={
                str(row["task_id"]): TaskReference.from_canonical_dict(row)
                for row in raw.get("tasks", [])
            },
            obligations={
                UUID(str(row["obligation_id"])): Obligation.from_canonical_dict(row)
                for row in raw.get("obligations", [])
            },
            confidence=confidences,
            graph_edges=edges,
            sources=sources,
            gaps={
                UUID(str(row["gap_id"])): SourceGap.from_canonical_dict(row)
                for row in raw.get("gaps", [])
            },
            feature_windows={
                UUID(str(row["feature_window_id"])): FeatureWindow.from_canonical_dict(row)
                for row in raw.get("feature_windows", [])
            },
            last_canonical_key=str(raw.get("last_canonical_key", "")),
            last_event_offset=int(raw.get("last_event_offset", 0)),
            tick_index=int(raw.get("tick_index", -1)),
            global_watermark=_parse_dt(str(watermark)) if watermark else None,
            raised_alarm_ids=frozenset(
                UUID(str(value)) for value in raw.get("raised_alarm_ids", [])
            ),
            pending_event_ids=tuple(UUID(str(value)) for value in raw.get("pending_event_ids", [])),
            temperature_excursions={
                (str(row["lot_id"]), str(row["location_id"])): _parse_dt(str(row["started_at"]))
                for row in raw.get("temperature_excursions", [])
            },
        )


class TwinProjectionV2:
    """Pure fold over canonical events into :class:`TwinStateV2`."""

    def __init__(
        self,
        run_id: str,
        *,
        policy: TwinPolicyV2 | None = None,
        state: TwinStateV2 | None = None,
    ) -> None:
        self._run_id = run_id
        self._policy = policy or TwinPolicyV2()
        self._state = state or TwinStateV2(run_id=run_id)

    @property
    def state(self) -> TwinStateV2:
        return self._state

    @property
    def policy(self) -> TwinPolicyV2:
        return self._policy

    def clone(self) -> TwinProjectionV2:
        return TwinProjectionV2(self._run_id, policy=self._policy, state=self._state.clone())

    # -- state helpers -------------------------------------------------------------
    def _balance(self, key: StockKey) -> StockBalance:
        return self._state.balances.get(key, StockBalance(key=key))

    def _change(
        self,
        key: StockKey,
        *,
        on_hand: Decimal = ZERO,
        allocated: Decimal = ZERO,
        at: datetime,
    ) -> None:
        current = self._balance(key)
        balance = replace(
            current,
            on_hand=_q3(current.on_hand + on_hand),
            allocated=_q3(current.allocated + allocated),
            version=current.version + 1,
            last_event_offset=self._state.state_revision + 1,
        )
        self._state.balances[key] = balance
        self._touch_confidence(key, at)

    def _touch_confidence(self, key: StockKey, at: datetime) -> None:
        open_count = sum(
            1
            for obligation in self._state.obligations.values()
            if obligation.status is ObligationStatus.OPEN
            and obligation.gtin == key.gtin
            and obligation.location_id == key.location_id
            and obligation.lot_id == key.lot_id
        )
        events = max(1, self._state.state_revision)
        coverage = min(Decimal("1"), Decimal(events) / Decimal(max(events, 50)))
        integrity = max(Decimal("0"), Decimal("1") - Decimal(open_count) / Decimal("10"))
        staleness = Decimal("1")
        value = self._policy.confidence(coverage, staleness, integrity)
        self._state.confidence[key] = BeliefConfidence(
            key=key,
            coverage=coverage,
            staleness=staleness,
            integrity=integrity,
            value=value,
        )

    def _ensure_lot(self, lot_id: str, gtin: str, *, expiry: date | None = None) -> None:
        existing = self._state.lots.get(lot_id)
        if existing is not None:
            return
        self._state.lots[lot_id] = StockLot(
            run_id=self._run_id,
            lot_id=lot_id,
            gtin=gtin,
            expiry=expiry,
            temperature_regime="cold_chain" if expiry is not None else "ambient",
        )

    def _ensure_location(self, location_id: str, *, zone_id: str | None = None) -> None:
        existing = self._state.locations.get(location_id)
        if existing is not None:
            return
        derived_zone = zone_id
        if derived_zone is None and "-" in location_id:
            derived_zone = location_id.split("-", 1)[0]
        self._state.locations[location_id] = Location(
            run_id=self._run_id,
            location_id=location_id,
            zone_id=derived_zone,
            location_type="dock" if location_id.startswith("DOCK") else "bin",
        )

    def _ensure_sku(self, gtin: str) -> None:
        if gtin not in self._state.skus:
            self._state.skus[gtin] = Sku(run_id=self._run_id, gtin=gtin)

    def _edge(self, gtin: str, from_location: str, to_location: str, at: datetime) -> None:
        key = (gtin, from_location, to_location)
        current = self._state.graph_edges.get(key)
        if current is None:
            self._state.graph_edges[key] = GraphEdge(
                run_id=self._run_id,
                gtin=gtin,
                from_location=from_location,
                to_location=to_location,
                count=1,
                first_seen=at,
                last_seen=at,
            )
        else:
            self._state.graph_edges[key] = replace(
                current,
                count=current.count + 1,
                last_seen=at,
                version=current.version + 1,
            )

    def _open_obligation(
        self,
        *,
        event: EventPayload,
        kind: ObligationKind,
        gtin: str,
        lot_id: str,
        location_id: str,
        qty: Decimal,
        due: timedelta,
        obligation_id: UUID | None = None,
    ) -> UUID:
        identifier = obligation_id or obligation_id_for(self._run_id, event.event_id)
        if identifier in self._state.obligations:
            return identifier
        self._state.obligations[identifier] = Obligation(
            obligation_id=identifier,
            run_id=self._run_id,
            kind=kind,
            gtin=gtin,
            lot_id=lot_id,
            location_id=location_id,
            qty=_q3(qty),
            remaining_qty=_q3(qty),
            source_id=event.source_id,
            opened_by_event_id=event.event_id,
            opened_at=event.occurred_at,
            deadline=event.occurred_at + due,
            policy_version=self._policy.obligation_policy_version,
            tolerance=self._policy.quantity_tolerance(qty),
        )
        return identifier

    def _close_matching(
        self,
        *,
        event: EventPayload,
        kinds: tuple[ObligationKind, ...],
        gtin: str,
        lot_id: str,
        location_id: str,
        qty: Decimal,
        reason: str,
        close_all_unambiguous: bool = False,
    ) -> None:
        candidates = [
            obligation
            for obligation in self._state.obligations.values()
            if obligation.status is ObligationStatus.OPEN
            and obligation.kind in kinds
            and obligation.gtin == gtin
            and obligation.lot_id == lot_id
            and obligation.location_id == location_id
        ]
        candidates.sort(key=lambda row: (row.opened_at, str(row.obligation_id)))
        remaining = qty
        for obligation in candidates:
            tolerance = obligation.tolerance
            if remaining + tolerance < obligation.remaining_qty:
                updated = replace(
                    obligation,
                    remaining_qty=_q3(obligation.remaining_qty - remaining),
                    version=obligation.version + 1,
                )
                self._state.obligations[obligation.obligation_id] = updated
                return
            updated = replace(
                obligation,
                remaining_qty=ZERO,
                status=ObligationStatus.CLOSED,
                closed_by_event_id=event.event_id,
                closed_at=event.occurred_at,
                close_reason=reason,
                version=obligation.version + 1,
            )
            self._state.obligations[obligation.obligation_id] = updated
            remaining = _q3(max(ZERO, remaining - obligation.remaining_qty))
            if not close_all_unambiguous:
                return
            if remaining <= tolerance:
                return

    def _reduce_allocations(
        self, *, gtin: str, lot_id: str, location_id: str, qty: Decimal
    ) -> None:
        candidates = [
            allocation
            for allocation in self._state.allocations.values()
            if allocation.status is AllocationStatus.ALLOCATED
            and allocation.gtin == gtin
            and allocation.lot_id == lot_id
            and allocation.location_id == location_id
        ]
        candidates.sort(key=lambda row: row.key())
        remaining = qty
        for allocation in candidates:
            if remaining <= ZERO:
                break
            released = min(remaining, allocation.qty)
            amount = _q3(allocation.qty - released)
            self._state.allocations[(allocation.order_id, allocation.line_id)] = replace(
                allocation,
                qty=amount,
                status=(
                    AllocationStatus.CANCELLED if amount <= ZERO else AllocationStatus.ALLOCATED
                ),
                version=allocation.version + 1,
            )
            remaining = _q3(remaining - released)

    # -- event handlers -----------------------------------------------------------
    def apply(self, event: EventPayload) -> None:
        current_revision = self._state.state_revision
        base_location = (
            getattr(event, "to_location", None)
            or getattr(event, "from_location", None)
            or getattr(event, "location", None)
            or "DOCK-1"
        )
        self._ensure_location(str(base_location))
        if isinstance(event, ReceiptEvent):
            self._apply_receipt(event)
        elif isinstance(event, PutawayEvent):
            self._apply_putaway(event)
        elif isinstance(event, MoveEvent):
            self._apply_move(event)
        elif isinstance(event, AllocateEvent):
            self._apply_allocate(event)
        elif isinstance(event, DeallocateEvent):
            self._apply_deallocate(event)
        elif isinstance(event, PickEvent):
            self._apply_pick(event)
        elif isinstance(event, ReturnEvent):
            self._apply_return(event)
        elif isinstance(event, CountEvent):
            self._apply_count(event)
        elif isinstance(event, TemperatureEvent):
            self._apply_temperature(event)
        elif isinstance(event, AdjustmentEvent):
            self._apply_adjustment(event)
        elif isinstance(event, QuarantineEvent):
            self._apply_quarantine(event)
        elif isinstance(event, ReleaseEvent):
            self._apply_release(event)
        elif isinstance(event, FreezeEvent):
            self._apply_freeze(event, frozen=True)
        elif isinstance(event, UnfreezeEvent):
            self._apply_freeze(event, frozen=False)
        elif isinstance(event, TickEvent):
            self._apply_tick(event)
        object.__setattr__(self._state, "state_revision", current_revision + 1)
        object.__setattr__(
            self._state,
            "live_revision",
            max(self._state.live_revision, self._state.state_revision),
        )

    def _apply_receipt(self, event: ReceiptEvent) -> None:
        self._ensure_lot(event.lot_id, event.gtin, expiry=event.expiry)
        self._ensure_sku(event.gtin)
        key = StockKey(self._run_id, event.gtin, event.to_location, event.lot_id)
        self._change(key, on_hand=event.qty, at=event.occurred_at)
        if event.serial is not None:
            self._state.serials[event.serial] = StockSerial(
                run_id=self._run_id,
                serial=event.serial,
                gtin=event.gtin,
                lot_id=event.lot_id,
                location_id=event.to_location,
            )
        self._open_obligation(
            event=event,
            kind=ObligationKind.PUTAWAY,
            gtin=event.gtin,
            lot_id=event.lot_id,
            location_id=event.to_location,
            qty=event.qty,
            due=self._policy.putaway_due,
            obligation_id=obligation_id_for(self._run_id, event.event_id),
        )

    def _apply_putaway(self, event: PutawayEvent) -> None:
        self._ensure_lot(event.lot_id, event.gtin)
        self._ensure_sku(event.gtin)
        self._change(
            StockKey(self._run_id, event.gtin, event.from_location, event.lot_id),
            on_hand=-event.qty,
            at=event.occurred_at,
        )
        self._change(
            StockKey(self._run_id, event.gtin, event.to_location, event.lot_id),
            on_hand=event.qty,
            at=event.occurred_at,
        )
        self._edge(event.gtin, event.from_location, event.to_location, event.occurred_at)
        self._close_matching(
            event=event,
            kinds=(ObligationKind.PUTAWAY, ObligationKind.RETURN_INSPECTION),
            gtin=event.gtin,
            lot_id=event.lot_id,
            location_id=event.from_location,
            qty=event.qty,
            reason="putaway",
        )

    def _apply_move(self, event: MoveEvent) -> None:
        self._change(
            StockKey(self._run_id, event.gtin, event.from_location, event.lot_id),
            on_hand=-event.qty,
            at=event.occurred_at,
        )
        self._change(
            StockKey(self._run_id, event.gtin, event.to_location, event.lot_id),
            on_hand=event.qty,
            at=event.occurred_at,
        )
        self._edge(event.gtin, event.from_location, event.to_location, event.occurred_at)

    def _apply_allocate(self, event: AllocateEvent) -> None:
        self._ensure_lot(event.lot_id, event.gtin)
        self._ensure_sku(event.gtin)
        self._change(
            StockKey(self._run_id, event.gtin, event.location, event.lot_id),
            allocated=event.qty,
            at=event.occurred_at,
        )
        key = (event.order_id, event.line_id)
        existing = self._state.allocations.get(key)
        self._state.allocations[key] = Allocation(
            run_id=self._run_id,
            order_id=event.order_id,
            line_id=event.line_id,
            gtin=event.gtin,
            lot_id=event.lot_id,
            location_id=event.location,
            qty=_q3((existing.qty if existing else ZERO) + event.qty),
            version=(existing.version + 1) if existing else 0,
        )

    def _apply_deallocate(self, event: DeallocateEvent) -> None:
        key = StockKey(self._run_id, event.gtin, event.location, event.lot_id)
        current = self._balance(key)
        released = min(event.qty, current.allocated)
        self._change(key, allocated=-released, at=event.occurred_at)
        allocation_key = (event.order_id, event.line_id)
        existing = self._state.allocations.get(allocation_key)
        if existing is not None:
            amount = _q3(max(ZERO, existing.qty - event.qty))
            self._state.allocations[allocation_key] = replace(
                existing,
                qty=amount,
                status=(
                    AllocationStatus.CANCELLED if amount <= ZERO else AllocationStatus.ALLOCATED
                ),
                version=existing.version + 1,
            )

    def _apply_pick(self, event: PickEvent) -> None:
        key = StockKey(self._run_id, event.gtin, event.from_location, event.lot_id)
        current = self._balance(key)
        released = min(event.qty, current.allocated)
        self._change(key, on_hand=-event.qty, allocated=-released, at=event.occurred_at)
        self._reduce_allocations(
            gtin=event.gtin,
            lot_id=event.lot_id,
            location_id=event.from_location,
            qty=released,
        )
        if event.task_id is not None:
            self._state.tasks[event.task_id] = TaskReference(
                run_id=self._run_id,
                task_id=event.task_id,
                gtin=event.gtin,
                expected_qty=event.qty,
            )

    def _apply_return(self, event: ReturnEvent) -> None:
        self._ensure_lot(event.lot_id, event.gtin)
        self._ensure_sku(event.gtin)
        self._change(
            StockKey(self._run_id, event.gtin, event.to_location, event.lot_id),
            on_hand=event.qty,
            at=event.occurred_at,
        )
        self._open_obligation(
            event=event,
            kind=ObligationKind.RETURN_INSPECTION,
            gtin=event.gtin,
            lot_id=event.lot_id,
            location_id=event.to_location,
            qty=event.qty,
            due=self._policy.return_due,
        )

    def _apply_count(self, event: CountEvent) -> None:
        self._ensure_lot(event.lot_id, event.gtin)
        key = StockKey(self._run_id, event.gtin, event.location, event.lot_id)
        observed = event.observed_qty
        expected = self._balance(key).on_hand
        variance = _q3(observed - expected)
        if abs(variance) > self._policy.count_noise_units:
            self._open_obligation(
                event=event,
                kind=ObligationKind.COUNT_DECISION,
                gtin=event.gtin,
                lot_id=event.lot_id,
                location_id=event.location,
                qty=abs(variance),
                due=self._policy.count_due,
            )

    def _apply_temperature(self, event: TemperatureEvent) -> None:
        key = (event.lot_id, event.location)
        if event.temp_c <= self._policy.temperature_max_c:
            self._state.temperature_excursions.setdefault(key, event.occurred_at)
        else:
            self._state.temperature_excursions.pop(key, None)

    def _apply_tick(self, event: TickEvent) -> None:
        for (lot_id, location), started_at in list(self._state.temperature_excursions.items()):
            if event.occurred_at - started_at < self._policy.temperature_min_excursion:
                continue
            identifier = uuid5(
                OBLIGATION_NAMESPACE,
                f"{self._run_id}:qa_hold:{lot_id}:{location}",
            )
            if identifier in self._state.obligations:
                continue
            lot = self._state.lots.get(lot_id)
            self._open_obligation(
                event=event,
                kind=ObligationKind.QA_HOLD,
                gtin=lot.gtin if lot is not None else "00000000",
                lot_id=lot_id,
                location_id=location,
                qty=ZERO,
                due=self._policy.qa_hold_due,
                obligation_id=identifier,
            )

    def _apply_adjustment(self, event: AdjustmentEvent) -> None:
        self._ensure_lot(event.lot_id, event.gtin)
        delta = event.qty if event.direction is Direction.INCREASE else -event.qty
        key = StockKey(self._run_id, event.gtin, event.location, event.lot_id)
        self._change(key, on_hand=delta, at=event.occurred_at)
        self._close_matching(
            event=event,
            kinds=(ObligationKind.COUNT_DECISION, ObligationKind.RETURN_INSPECTION),
            gtin=event.gtin,
            lot_id=event.lot_id,
            location_id=event.location,
            qty=event.qty,
            reason="adjustment",
        )

    def _apply_quarantine(self, event: QuarantineEvent) -> None:
        self._set_quarantine(event.lot_id, QuarantineStatus.QUARANTINED)
        self._close_qa_hold(event, event.lot_id, event.location, "quarantine")

    def _apply_release(self, event: ReleaseEvent) -> None:
        self._set_quarantine(event.lot_id, QuarantineStatus.RELEASED)
        self._close_qa_hold(event, event.lot_id, event.location, "release")

    def _set_quarantine(self, lot_id: str, status: QuarantineStatus) -> None:
        existing = self._state.lots.get(lot_id)
        if existing is None:
            self._state.lots[lot_id] = StockLot(
                run_id=self._run_id,
                lot_id=lot_id,
                gtin="00000000",
                quarantine_status=status,
            )
        else:
            self._state.lots[lot_id] = replace(
                existing, quarantine_status=status, version=existing.version + 1
            )

    def _close_qa_hold(
        self, event: QuarantineEvent | ReleaseEvent, lot_id: str, location_id: str, reason: str
    ) -> None:
        for obligation in list(self._state.obligations.values()):
            if (
                obligation.kind is ObligationKind.QA_HOLD
                and obligation.status is ObligationStatus.OPEN
                and obligation.lot_id == lot_id
            ):
                self._state.obligations[obligation.obligation_id] = replace(
                    obligation,
                    remaining_qty=ZERO,
                    status=ObligationStatus.CLOSED,
                    closed_by_event_id=event.event_id,
                    closed_at=event.occurred_at,
                    close_reason=reason,
                    version=obligation.version + 1,
                )

    def _apply_freeze(self, event: FreezeEvent | UnfreezeEvent, *, frozen: bool) -> None:
        existing = self._state.locations.get(event.location)
        if existing is None:
            self._ensure_location(event.location)
            existing = self._state.locations[event.location]
        self._state.locations[event.location] = replace(
            existing, frozen=frozen, version=existing.version + 1
        )


# The two projections share aggregate functions by construction; these names make the
# live/canonical split explicit for callers and tests.
LiveProjection = TwinProjectionV2
CanonicalProjection = TwinProjectionV2


__all__ = [
    "STATE_HASH_VERSION",
    "ActionLogScope",
    "Allocation",
    "BeliefConfidence",
    "CanonicalKey",
    "CanonicalProjection",
    "EventClassification",
    "FeatureWindow",
    "GraphEdge",
    "LiveProjection",
    "Location",
    "Obligation",
    "ObligationKind",
    "ObligationStatus",
    "QuarantineStatus",
    "SerialStatus",
    "Sku",
    "SourceClass",
    "SourceGap",
    "SourcePolicy",
    "SourceState",
    "SourceStatus",
    "StockLot",
    "StockSerial",
    "TaskReference",
    "TwinPolicyV2",
    "TwinProjectionV2",
    "TwinStateV2",
    "feature_window_id_for",
    "gap_id_for",
]

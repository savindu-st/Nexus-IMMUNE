"""Deterministic Phase 1 simulator: physical world plus the observed scan stream.

The simulator owns physical truth and emits the observations a WMS would produce. The two
layers are deliberately separate: a phantom receipt is scanned into the observed stream
while no physical stock arrives. Events use deterministic UUIDv5 IDs and monotonic
per-source sequences, and are emitted through the normal ingestion service, never by
writing engine tables.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from immune.domain.events import EventPayload, parse_event
from immune.domain.ids import simulated_event_id

DEFAULT_SCENARIO = Path("configs/scenarios/phantom_receipt.yaml")


@dataclass(frozen=True, slots=True)
class ScenarioItem:
    kind: str
    gtin: str
    lot_id: str
    dock: str
    bin: str
    qty: Decimal
    receipt_at_minutes: int
    putaway_at_minutes: int | None = None

    def __post_init__(self) -> None:
        if self.kind not in {"phantom_receipt", "normal_putaway"}:
            raise ValueError(f"unsupported scenario item kind: {self.kind}")
        if self.qty <= 0:
            raise ValueError("scenario item quantity must be positive")
        if self.receipt_at_minutes < 0:
            raise ValueError("receipt_at_minutes must be non-negative")
        if self.kind == "normal_putaway" and self.putaway_at_minutes is None:
            raise ValueError("normal_putaway requires putaway_at_minutes")
        if (
            self.putaway_at_minutes is not None
            and self.putaway_at_minutes < self.receipt_at_minutes
        ):
            raise ValueError("putaway cannot precede the receipt")


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    name: str
    version: int
    run_id: str
    seed: int
    start: datetime
    horizon_hours: int
    tick_minutes: int
    putaway_due_minutes: int
    quantity_tolerance_ratio: Decimal
    quantity_tolerance_units: Decimal
    source_max_idle_minutes: int
    policy_version: str
    heartbeat_minutes: int
    items: tuple[ScenarioItem, ...]

    @classmethod
    def from_path(cls, path: Path | None = None) -> ScenarioSpec:
        raw = yaml.safe_load((path or DEFAULT_SCENARIO).read_text(encoding="utf-8"))
        return cls.from_mapping(raw)

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> ScenarioSpec:
        policy = raw["policy"]
        heartbeat = int(raw["sources"]["wms.receiving"]["heartbeat_minutes"])
        items = tuple(
            ScenarioItem(
                kind=str(item["kind"]),
                gtin=str(item["gtin"]),
                lot_id=str(item["lot_id"]),
                dock=str(item["dock"]),
                bin=str(item["bin"]),
                qty=Decimal(str(item["qty"])),
                receipt_at_minutes=int(item["receipt_at_minutes"]),
                putaway_at_minutes=(
                    int(item["putaway_at_minutes"]) if "putaway_at_minutes" in item else None
                ),
            )
            for item in raw["items"]
        )
        return cls(
            name=str(raw["name"]),
            version=int(raw["version"]),
            run_id=str(raw["run_id"]),
            seed=int(raw["seed"]),
            start=_parse_datetime(str(raw["start"])),
            horizon_hours=int(raw["horizon_hours"]),
            tick_minutes=int(raw["tick_minutes"]),
            putaway_due_minutes=int(policy["putaway_due_minutes"]),
            quantity_tolerance_ratio=Decimal(str(policy["quantity_tolerance_ratio"])),
            quantity_tolerance_units=Decimal(str(policy["quantity_tolerance_units"])),
            source_max_idle_minutes=int(policy["source_max_idle_minutes"]),
            policy_version=str(policy["policy_version"]),
            heartbeat_minutes=heartbeat,
            items=items,
        )


def _parse_datetime(raw: str) -> datetime:
    value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(slots=True)
class PhysicalWorld:
    """Physical stock keyed by ``(gtin, location, lot)``; never written by the engine."""

    balances: dict[tuple[str, str, str], Decimal] = field(default_factory=dict)

    def add(self, gtin: str, location: str, lot_id: str, qty: Decimal) -> None:
        key = (gtin, location, lot_id)
        self.balances[key] = self.balances.get(key, Decimal("0.000")) + qty

    def remove(self, gtin: str, location: str, lot_id: str, qty: Decimal) -> None:
        key = (gtin, location, lot_id)
        self.balances[key] = self.balances.get(key, Decimal("0.000")) - qty

    def snapshot(self) -> tuple[dict[str, str], ...]:
        rows = [
            {
                "gtin": gtin,
                "location_id": location,
                "lot_id": lot_id,
                "qty": f"{qty.quantize(Decimal('0.001')):.3f}",
            }
            for (gtin, location, lot_id), qty in self.balances.items()
        ]
        rows.sort(key=lambda row: (row["gtin"], row["location_id"], row["lot_id"]))
        return tuple(rows)


@dataclass(frozen=True, slots=True)
class SimulatedStream:
    spec: ScenarioSpec
    events: tuple[EventPayload, ...]
    physical: PhysicalWorld

    def physical_snapshot(self) -> tuple[dict[str, str], ...]:
        return self.physical.snapshot()


@dataclass(frozen=True, slots=True)
class _RawEvent:
    occurred_at: datetime
    source_id: str
    event_class: str
    event_type: str
    payload: dict[str, Any]
    order: int


def generate(spec: ScenarioSpec) -> SimulatedStream:
    """Generate one deterministic observed stream and the matching physical world."""
    raw: list[_RawEvent] = []
    horizon = spec.start + timedelta(hours=spec.horizon_hours)
    order = 0

    minutes = 0
    while spec.start + timedelta(minutes=minutes) <= horizon:
        occurred_at = spec.start + timedelta(minutes=minutes)
        raw.append(
            _RawEvent(
                occurred_at=occurred_at,
                source_id="clock",
                event_class="clock",
                event_type="tick",
                payload={},
                order=order,
            )
        )
        order += 1
        minutes += spec.tick_minutes

    heartbeat_minutes = spec.heartbeat_minutes
    minutes = heartbeat_minutes
    while spec.start + timedelta(minutes=minutes) <= horizon:
        raw.append(
            _RawEvent(
                occurred_at=spec.start + timedelta(minutes=minutes),
                source_id="wms.receiving",
                event_class="clock",
                event_type="source_heartbeat",
                payload={},
                order=order,
            )
        )
        order += 1
        minutes += heartbeat_minutes

    physical = PhysicalWorld()
    for item in spec.items:
        receipt_at = spec.start + timedelta(minutes=item.receipt_at_minutes)
        raw.append(
            _RawEvent(
                occurred_at=receipt_at,
                source_id="wms.receiving",
                event_class="observation",
                event_type="receipt",
                payload={
                    "gtin": item.gtin,
                    "lot_id": item.lot_id,
                    "to_location": item.dock,
                    "qty": f"{item.qty:.3f}",
                    "uom": "EA",
                },
                order=order,
            )
        )
        order += 1
        if item.kind == "normal_putaway":
            assert item.putaway_at_minutes is not None
            putaway_at = spec.start + timedelta(minutes=item.putaway_at_minutes)
            raw.append(
                _RawEvent(
                    occurred_at=putaway_at,
                    source_id="wms.receiving",
                    event_class="observation",
                    event_type="putaway",
                    payload={
                        "gtin": item.gtin,
                        "lot_id": item.lot_id,
                        "from_location": item.dock,
                        "to_location": item.bin,
                        "qty": f"{item.qty:.3f}",
                        "uom": "EA",
                    },
                    order=order,
                )
            )
            order += 1
            physical.add(item.gtin, item.dock, item.lot_id, item.qty)
            physical.remove(item.gtin, item.dock, item.lot_id, item.qty)
            physical.add(item.gtin, item.bin, item.lot_id, item.qty)

    raw.sort(key=lambda row: (row.occurred_at, row.source_id, row.order))
    sequences: dict[str, int] = {}
    events: list[EventPayload] = []
    for row in raw:
        sequence = sequences.get(row.source_id, 0)
        sequences[row.source_id] = sequence + 1
        payload = {
            "event_id": str(simulated_event_id(spec.run_id, row.source_id, sequence)),
            "run_id": spec.run_id,
            "type": row.event_type,
            "event_class": row.event_class,
            "occurred_at": row.occurred_at.isoformat().replace("+00:00", "Z"),
            "source_id": row.source_id,
            "source_seq": sequence,
            "schema_version": 1,
            "supersedes_event_id": None,
            **row.payload,
        }
        events.append(parse_event(payload))
    return SimulatedStream(spec=spec, events=tuple(events), physical=physical)


def event_type_counts(events: tuple[EventPayload, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for event in events:
        key = str(event.type)
        counts[key] = counts.get(key, 0) + 1
    return counts


def source_sequences(events: tuple[EventPayload, ...]) -> dict[str, int]:
    """Maximum source sequence per source; used by the run manifest."""
    sequences: dict[str, int] = {}
    for event in events:
        current = sequences.get(event.source_id, -1)
        sequences[event.source_id] = max(current, event.source_seq)
    return sequences


def event_ids(events: tuple[EventPayload, ...]) -> tuple[UUID, ...]:
    return tuple(event.event_id for event in events)

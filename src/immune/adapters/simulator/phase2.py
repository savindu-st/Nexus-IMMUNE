"""Deterministic Phase 2 scenario: ticks are emitted by the clock module, not here.

The simulator supplies data events and heartbeats only. Arrival order deliberately differs
from canonical order so the reference run exercises lateness, out-of-order handling, a
superseding correction and a source outage.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from immune.domain.events import EventPayload, parse_event
from immune.domain.ids import simulated_event_id

DEFAULT_PHASE2_SCENARIO = Path("configs/scenarios/phase2_disorder.yaml")
RECEIVING_SOURCE = "wms.receiving"


@dataclass(frozen=True, slots=True)
class Phase2Item:
    kind: str
    gtin: str
    lot_id: str
    dock: str
    qty: Decimal
    receipt_at_minute: int
    source_seq: int
    bin: str | None = None
    putaway_at_minute: int | None = None
    putaway_source_seq: int | None = None


@dataclass(frozen=True, slots=True)
class CorrectionSpec:
    target_source_seq: int
    source_seq: int
    occurred_at_minute: int
    arrival_minute: int
    gtin: str
    lot_id: str
    from_location: str
    to_location: str
    qty: Decimal


@dataclass(frozen=True, slots=True)
class DisorderSpec:
    source_seq: int
    occurred_at_minute: int
    arrival_minute: int
    gtin: str
    lot_id: str
    from_location: str
    to_location: str
    qty: Decimal


@dataclass(frozen=True, slots=True)
class Phase2ScenarioSpec:
    name: str
    version: int
    run_id: str
    seed: int
    start: datetime
    horizon_hours: int
    tick_minutes: int
    heartbeat_minutes: int
    outage_start_minute: int | None
    outage_end_minute: int | None
    items: tuple[Phase2Item, ...]
    correction: CorrectionSpec
    out_of_order: DisorderSpec

    @classmethod
    def from_path(cls, path: Path | None = None) -> Phase2ScenarioSpec:
        raw = yaml.safe_load((path or DEFAULT_PHASE2_SCENARIO).read_text(encoding="utf-8"))
        return cls.from_mapping(raw)

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> Phase2ScenarioSpec:
        source = raw["sources"][RECEIVING_SOURCE]
        return cls(
            name=str(raw["name"]),
            version=int(raw["version"]),
            run_id=str(raw["run_id"]),
            seed=int(raw["seed"]),
            start=_parse_datetime(str(raw["start"])),
            horizon_hours=int(raw["horizon_hours"]),
            tick_minutes=int(raw["tick_minutes"]),
            heartbeat_minutes=int(source["heartbeat_minutes"]),
            outage_start_minute=(
                int(source["outage_start_minute"])
                if source.get("outage_start_minute") is not None
                else None
            ),
            outage_end_minute=(
                int(source["outage_end_minute"])
                if source.get("outage_end_minute") is not None
                else None
            ),
            items=tuple(
                Phase2Item(
                    kind=str(item["kind"]),
                    gtin=str(item["gtin"]),
                    lot_id=str(item["lot_id"]),
                    dock=str(item["dock"]),
                    qty=Decimal(str(item["qty"])),
                    receipt_at_minute=int(item["receipt_at_minute"]),
                    source_seq=int(item["source_seq"]),
                    bin=str(item["bin"]) if item.get("bin") else None,
                    putaway_at_minute=(
                        int(item["putaway_at_minute"])
                        if item.get("putaway_at_minute") is not None
                        else None
                    ),
                    putaway_source_seq=(
                        int(item["putaway_source_seq"])
                        if item.get("putaway_source_seq") is not None
                        else None
                    ),
                )
                for item in raw["items"]
            ),
            correction=CorrectionSpec(
                **{
                    **raw["correction"],
                    "qty": Decimal(str(raw["correction"]["qty"])),
                }
            ),
            out_of_order=DisorderSpec(
                **{
                    **raw["out_of_order"],
                    "qty": Decimal(str(raw["out_of_order"]["qty"])),
                }
            ),
        )


def _parse_datetime(raw: str) -> datetime:
    value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class TimedEvent:
    arrival_at: datetime
    event: EventPayload


@dataclass(frozen=True, slots=True)
class Phase2Stream:
    spec: Phase2ScenarioSpec
    events: tuple[TimedEvent, ...]
    tick_events: tuple[EventPayload, ...] = ()


def _payload(
    *,
    run_id: str,
    source_id: str,
    source_seq: int,
    occurred_at: datetime,
    event_type: str,
    event_class: str,
    fields: dict[str, Any],
) -> EventPayload:
    return parse_event(
        {
            "event_id": str(simulated_event_id(run_id, source_id, source_seq)),
            "run_id": run_id,
            "type": event_type,
            "event_class": event_class,
            "occurred_at": occurred_at.isoformat().replace("+00:00", "Z"),
            "source_id": source_id,
            "source_seq": source_seq,
            "schema_version": 1,
            "supersedes_event_id": None,
            **fields,
        }
    )


def _outage(spec: Phase2ScenarioSpec, minute: int) -> bool:
    if spec.outage_start_minute is None or spec.outage_end_minute is None:
        return False
    return spec.outage_start_minute <= minute < spec.outage_end_minute


def generate_phase2(spec: Phase2ScenarioSpec) -> Phase2Stream:
    at = lambda minutes: spec.start + timedelta(minutes=minutes)  # noqa: E731
    raw: list[TimedEvent] = []
    for item in spec.items:
        fields: dict[str, Any] = {
            "gtin": item.gtin,
            "lot_id": item.lot_id,
            "to_location": item.dock,
            "qty": f"{item.qty:.3f}",
            "uom": "EA",
        }
        raw.append(
            TimedEvent(
                arrival_at=at(item.receipt_at_minute),
                event=_payload(
                    run_id=spec.run_id,
                    source_id=RECEIVING_SOURCE,
                    source_seq=item.source_seq,
                    occurred_at=at(item.receipt_at_minute),
                    event_type="receipt",
                    event_class="observation",
                    fields=fields,
                ),
            )
        )
        if item.putaway_at_minute is not None and item.putaway_source_seq is not None:
            assert item.bin is not None
            raw.append(
                TimedEvent(
                    arrival_at=at(item.putaway_at_minute),
                    event=_payload(
                        run_id=spec.run_id,
                        source_id=RECEIVING_SOURCE,
                        source_seq=item.putaway_source_seq,
                        occurred_at=at(item.putaway_at_minute),
                        event_type="putaway",
                        event_class="observation",
                        fields={
                            "gtin": item.gtin,
                            "lot_id": item.lot_id,
                            "from_location": item.dock,
                            "to_location": item.bin,
                            "qty": f"{item.qty:.3f}",
                            "uom": "EA",
                        },
                    ),
                )
            )

    target_id = simulated_event_id(spec.run_id, RECEIVING_SOURCE, spec.correction.target_source_seq)
    correction_event = _payload(
        run_id=spec.run_id,
        source_id=RECEIVING_SOURCE,
        source_seq=spec.correction.source_seq,
        occurred_at=at(spec.correction.occurred_at_minute),
        event_type="putaway",
        event_class="observation",
        fields={
            "gtin": spec.correction.gtin,
            "lot_id": spec.correction.lot_id,
            "from_location": spec.correction.from_location,
            "to_location": spec.correction.to_location,
            "qty": f"{spec.correction.qty:.3f}",
            "uom": "EA",
        },
    )
    correction_event = correction_event.model_copy(update={"supersedes_event_id": target_id})
    raw.append(TimedEvent(arrival_at=at(spec.correction.arrival_minute), event=correction_event))
    raw.append(
        TimedEvent(
            arrival_at=at(spec.out_of_order.arrival_minute),
            event=_payload(
                run_id=spec.run_id,
                source_id=RECEIVING_SOURCE,
                source_seq=spec.out_of_order.source_seq,
                occurred_at=at(spec.out_of_order.occurred_at_minute),
                event_type="move",
                event_class="observation",
                fields={
                    "gtin": spec.out_of_order.gtin,
                    "lot_id": spec.out_of_order.lot_id,
                    "from_location": spec.out_of_order.from_location,
                    "to_location": spec.out_of_order.to_location,
                    "qty": f"{spec.out_of_order.qty:.3f}",
                    "uom": "EA",
                },
            ),
        )
    )

    minute = spec.heartbeat_minutes
    horizon = spec.horizon_hours * 60
    while minute <= horizon:
        if not _outage(spec, minute):
            raw.append(
                TimedEvent(
                    arrival_at=at(minute),
                    event=_payload(
                        run_id=spec.run_id,
                        source_id=RECEIVING_SOURCE,
                        source_seq=1000 + minute,
                        occurred_at=at(minute),
                        event_type="source_heartbeat",
                        event_class="clock",
                        fields={},
                    ),
                )
            )
        minute += spec.heartbeat_minutes
    raw.sort(key=lambda row: row.arrival_at)
    return Phase2Stream(spec=spec, events=tuple(raw))


def correction_target(spec: Phase2ScenarioSpec) -> UUID:
    return simulated_event_id(spec.run_id, RECEIVING_SOURCE, spec.correction.target_source_seq)

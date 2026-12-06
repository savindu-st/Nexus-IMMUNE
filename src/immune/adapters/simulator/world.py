"""Deterministic SimPy physical warehouse and observed scan layer (Phase 3, SIM1-SIM8).

The world owns physical truth. It writes physical and observed balance mutations and emits
producer events through the normal ingestion path; it never emits ticks and never touches
engine schemas. Missing scans change only the observed ledger, never the physical one.

Seeded randomness is Python's ``random.Random``; the event loop is SimPy. Given the same
scenario, seed, noise profile and code version, the physical history, event stream and
injection/episode inputs are identical.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import simpy

from immune.domain.evaluation import (
    BalanceField,
    BalanceMutation,
    Episode,
    EvaluationScenario,
    FailureArchetype,
    Injection,
    LegitimatePattern,
    MutationReason,
    MutationSource,
    NoiseProfile,
    PhysicalBalanceRow,
    Severity,
    TolerancePolicy,
    episodes_from_injections,
    injection_id_for,
    mutation_id_for,
)
from immune.domain.events import EventPayload, parse_event
from immune.domain.ids import simulated_event_id
from immune.domain.time import format_utc

ZONE_A = "ZONE-A"
ZONE_B = "ZONE-B"
ZONE_COLD = "ZONE-COLD"
DOCKS = ("DOCK-1", "DOCK-2")
BINS = {
    ZONE_A: tuple(f"A-{index:02d}" for index in range(1, 9)),
    ZONE_B: tuple(f"B-{index:02d}" for index in range(1, 9)),
    ZONE_COLD: tuple(f"COLD-{index:02d}" for index in range(1, 5)),
}
QUARANTINE_BIN = "QA-01"
SOURCES = ("wms.receiving", "wms.picking", "sensor.cold")
RECEIVING = "wms.receiving"
PICKING = "wms.picking"
SENSOR = "sensor.cold"
HEARTBEAT_MINUTES = 10
_QUANTITY = Decimal("0.001")


@dataclass(frozen=True, slots=True)
class WorldSpec:
    start: datetime
    tick_minutes: int
    horizon_hours: int


@dataclass(frozen=True, slots=True)
class TimedWorldEvent:
    arrival_at: datetime
    event: EventPayload


@dataclass(frozen=True, slots=True)
class WorldStream:
    spec: WorldSpec
    events: tuple[TimedWorldEvent, ...]
    scenario: EvaluationScenario
    noise: NoiseProfile


@dataclass(frozen=True, slots=True)
class WorldResult:
    stream: WorldStream
    initial_balances: tuple[PhysicalBalanceRow, ...]
    physical_balances: tuple[PhysicalBalanceRow, ...]
    mutations: tuple[BalanceMutation, ...]
    injections: tuple[Injection, ...]
    zones: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class _Operation:
    at_minute: int
    kind: str
    payload: Mapping[str, Any]


def _q(value: Decimal) -> Decimal:
    return value.quantize(_QUANTITY)


def _hmac_ref(run_id: str, kind: str, value: int | str) -> str:
    digest = hashlib.sha256(f"{run_id}:{kind}:{value}".encode()).hexdigest()
    return f"hmac-sha256:{digest}"


def gtin_for(index: int) -> str:
    return f"{4_000_000_000_000 + index:013d}"


def lot_for(index: int) -> str:
    return f"LOT-{index:05d}"


def zone_for_index(index: int) -> str:
    if index % 5 == 0:
        return ZONE_COLD
    return ZONE_A if index % 2 == 0 else ZONE_B


def bin_for_index(index: int) -> str:
    zone = zone_for_index(index)
    options = BINS[zone]
    return options[index % len(options)]


def zone_of_location(location_id: str) -> str:
    if location_id.startswith("A-"):
        return ZONE_A
    if location_id.startswith("B-"):
        return ZONE_B
    if location_id.startswith("COLD-"):
        return ZONE_COLD
    if location_id.startswith("QA-"):
        return ZONE_A
    return location_id


class WarehouseWorld:
    """One deterministic warehouse run. Use :func:`build_world` rather than this class."""

    def __init__(
        self,
        scenario: EvaluationScenario,
        noise: NoiseProfile,
        *,
        rng: random.Random | None = None,
    ) -> None:
        self._scenario = scenario
        self._noise = noise
        self._env: Any = simpy.Environment()
        self._rng = rng or random.Random(scenario.seed)
        self._events: list[TimedWorldEvent] = []
        self._mutations: list[BalanceMutation] = []
        self._injections: list[Injection] = []
        self._physical: dict[tuple[str, str, str], Decimal] = {}
        self._observed: dict[tuple[str, str, str], Decimal] = {}
        self._allocated: dict[tuple[str, str, str], Decimal] = {}
        self._seq: dict[str, int] = {source: 0 for source in SOURCES}
        self._ordinal = 0
        self._expiry: dict[str, date] = {}
        self._initial: dict[tuple[str, str, str], Decimal] = {}
        self._outages: dict[str, list[tuple[int, int]]] = {source: [] for source in SOURCES}
        self._outage_for_event: dict[str, tuple[int, int]] = {}
        self._schedule: list[_Operation] = []
        self._injections_by_archetype: dict[FailureArchetype, int] = {}
        self._seed_stock()

    # -- setup --------------------------------------------------------------------
    def _seed_opening_events(self) -> None:
        """Tell the twin about stock that existed before the run.

        The physical and observed ledgers already start at these balances, so opening
        events carry no mutations: they exist only so the engine's event-sourced twin has
        the opening position. Each receipt is immediately put away, which closes the
        putaway obligation without creating a case.
        """
        opening_at = self._scenario.start
        putaway_at = opening_at + timedelta(minutes=1)
        for index, ((gtin, location, lot), qty) in enumerate(sorted(self._initial.items())):
            if qty <= 0:
                continue
            dock = DOCKS[index % len(DOCKS)]
            expiry = self._expiry.get(lot)
            self._append_event(
                opening_at,
                self._event(
                    source=RECEIVING,
                    event_type="receipt",
                    event_class="observation",
                    occurred_at=opening_at,
                    fields={
                        "gtin": gtin,
                        "lot_id": lot,
                        "to_location": dock,
                        "qty": f"{qty:.3f}",
                        "uom": "EA",
                        **({"expiry": expiry.isoformat()} if expiry else {}),
                    },
                ),
            )
            self._append_event(
                putaway_at,
                self._event(
                    source=RECEIVING,
                    event_type="putaway",
                    event_class="observation",
                    occurred_at=putaway_at,
                    fields={
                        "gtin": gtin,
                        "lot_id": lot,
                        "from_location": dock,
                        "to_location": location,
                        "qty": f"{qty:.3f}",
                        "uom": "EA",
                    },
                ),
            )

    def _seed_stock(self) -> None:
        for index in range(self._scenario.demand.sku_count):
            gtin = gtin_for(index)
            lot = lot_for(index)
            zone = zone_for_index(index)
            location = bin_for_index(index)
            qty = _q(Decimal(20 + (index * 7) % 80))
            self._physical[(gtin, location, lot)] = qty
            self._observed[(gtin, location, lot)] = qty
            self._allocated[(gtin, location, lot)] = Decimal("0.000")
            self._initial[(gtin, location, lot)] = qty
            if zone == ZONE_COLD:
                self._expiry[lot] = self._scenario.start.date() + timedelta(days=90 + index % 30)
            else:
                self._expiry[lot] = self._scenario.start.date() + timedelta(days=365 + index % 60)

    def _build_schedule(self) -> None:
        horizon = self._scenario.days * 24 * 60
        for day in range(self._scenario.days):
            day_start = day * 24 * 60
            self._schedule_day(day, day_start)
        for source in SOURCES:
            minute = HEARTBEAT_MINUTES
            while minute < horizon:
                self._schedule.append(_Operation(minute, "heartbeat", {"source": source}))
                minute += HEARTBEAT_MINUTES
        self._schedule_outages()
        self._schedule_injections()
        self._schedule.sort(key=lambda row: (row.at_minute, row.kind, str(row.payload)))
        self._schedule = [
            operation for operation in self._schedule if operation.at_minute < horizon
        ]

    def _schedule_day(self, day: int, day_start: int) -> None:
        demand = self._scenario.demand
        patterns = set(self._scenario.legitimate_patterns)
        for index in range(demand.receipts_per_day):
            minute = day_start + 360 + index * (720 // max(1, demand.receipts_per_day))
            sku = self._rng.randrange(demand.sku_count)
            self._schedule.append(
                _Operation(
                    minute,
                    "receipt",
                    {
                        "sku": sku,
                        "qty": Decimal(10 + self._rng.randrange(25)),
                        "dock": DOCKS[index % len(DOCKS)],
                        "slow": LegitimatePattern.SLOW_PUTAWAY in patterns and index % 5 == 0,
                    },
                )
            )
        for index in range(demand.orders_per_day):
            minute = day_start + 420 + index * (600 // max(1, demand.orders_per_day))
            sku = self._rng.randrange(demand.sku_count)
            self._schedule.append(
                _Operation(
                    minute,
                    "pick",
                    {
                        "sku": sku,
                        "qty": Decimal(1 + self._rng.randrange(8)),
                        "order": index,
                    },
                )
            )
        for index in range(demand.moves_per_day):
            minute = day_start + 540 + index * (480 // max(1, demand.moves_per_day))
            sku = self._rng.randrange(demand.sku_count)
            self._schedule.append(
                _Operation(
                    minute,
                    "move",
                    {
                        "sku": sku,
                        "qty": Decimal(1 + self._rng.randrange(5)),
                        "bulk": LegitimatePattern.BULK_MOVE in patterns,
                    },
                )
            )
        for index in range(demand.temperature_readings_per_day):
            minute = day_start + 120 + index * (960 // max(1, demand.temperature_readings_per_day))
            self._schedule.append(_Operation(minute, "temperature", {"reading": index}))
        if day > 0:
            self._schedule.append(_Operation(day_start + 30, "cycle_count", {"day": day}))

    def _schedule_outages(self) -> None:
        duration = self._noise.outage_duration_minutes
        if duration <= 0:
            return
        for day in range(self._scenario.days):
            for source in SOURCES:
                if self._rng.random() >= float(self._noise.outage_rate):
                    continue
                start = day * 24 * 60 + 120 + self._rng.randrange(600)
                self._outages[source].append((start, start + duration))

    def _schedule_injections(self) -> None:
        if not self._scenario.archetypes or self._scenario.injections_per_archetype == 0:
            return
        horizon = self._scenario.days * 24 * 60
        for archetype in self._scenario.archetypes:
            for _ordinal in range(self._scenario.injections_per_archetype):
                self._injections_by_archetype[archetype] = (
                    self._injections_by_archetype.get(archetype, 0) + 1
                )
                index = self._injections_by_archetype[archetype] - 1
                fraction = (self._rng.random() * 0.7) + 0.15
                minute = int(horizon * fraction)
                minute = max(20, min(horizon - 30, minute))
                self._schedule.append(
                    _Operation(
                        minute,
                        "injection",
                        {
                            "archetype": archetype,
                            "ordinal": index,
                        },
                    )
                )

    # -- event loop ---------------------------------------------------------------
    def run(self) -> WorldResult:
        self._build_schedule()
        self._seed_opening_events()
        self._env.process(self._driver())
        self._env.run(until=self._scenario.days * 24 * 60)
        self._finalize_events()
        self._events.sort(
            key=lambda row: (
                row.arrival_at,
                row.event.source_id,
                row.event.source_seq,
                str(row.event.event_id),
            )
        )
        return WorldResult(
            stream=WorldStream(
                spec=WorldSpec(
                    start=self._scenario.start,
                    tick_minutes=self._scenario.tick_minutes,
                    horizon_hours=self._scenario.horizon_hours,
                ),
                events=tuple(self._events),
                scenario=self._scenario,
                noise=self._noise,
            ),
            initial_balances=self._rows(self._initial),
            physical_balances=self._rows(self._physical),
            mutations=tuple(self._mutations),
            injections=tuple(sorted(self._injections, key=lambda row: row.injection_id)),
            zones={location: zone_of_location(location) for location in self._all_locations()},
        )

    def _finalize_events(self) -> None:
        """Renumber source sequences in occurrence order.

        Physical actions schedule scans forward in time (a putaway follows its receipt),
        so assigning a sequence when the action is created can put a later-created event
        ahead of one that occurs earlier. Renumbering after the run makes ``source_seq``
        monotonic with occurrence time, which is what a real source records. The event
        stream still exercises duplicate delivery because duplicate entries share an ID.
        """
        unique: dict[UUID, EventPayload] = {}
        for timed in self._events:
            unique.setdefault(timed.event.event_id, timed.event)
        by_source: dict[str, list[tuple[datetime, UUID, EventPayload]]] = {}
        for event_id, event in unique.items():
            by_source.setdefault(event.source_id, []).append((event.occurred_at, event_id, event))
        assigned: dict[UUID, EventPayload] = {}
        for source, rows in by_source.items():
            rows.sort(key=lambda row: (row[0], str(row[1])))
            for index, (_occurred_at, old_id, event) in enumerate(rows, start=1):
                assigned[old_id] = event.model_copy(
                    update={
                        "source_seq": index,
                        "event_id": simulated_event_id(self._scenario.run_id, source, index),
                    }
                )
        for old_id, event in list(assigned.items()):
            target = event.supersedes_event_id
            if target is not None and target in assigned:
                assigned[old_id] = event.model_copy(
                    update={"supersedes_event_id": assigned[target].event_id}
                )
        self._events = [
            TimedWorldEvent(
                arrival_at=timed.arrival_at,
                event=assigned.get(timed.event.event_id, timed.event),
            )
            for timed in self._events
        ]

    def _driver(self) -> Any:
        now = 0
        for operation in self._schedule:
            if operation.at_minute > now:
                yield self._env.timeout(operation.at_minute - now)
                now = operation.at_minute
            self._apply_operation(operation)
        remaining = self._scenario.days * 24 * 60 - now
        if remaining > 0:
            yield self._env.timeout(remaining)

    def _apply_operation(self, operation: _Operation) -> None:
        kind = operation.kind
        payload = operation.payload
        at = self._scenario.start + timedelta(minutes=operation.at_minute)
        if kind == "receipt":
            self._op_receipt(
                at,
                int(payload["sku"]),
                Decimal(payload["qty"]),
                str(payload["dock"]),
                bool(payload["slow"]),
            )
        elif kind == "pick":
            self._op_pick(at, int(payload["sku"]), Decimal(payload["qty"]), int(payload["order"]))
        elif kind == "move":
            self._op_move(at, int(payload["sku"]), Decimal(payload["qty"]), bool(payload["bulk"]))
        elif kind == "temperature":
            self._op_temperature(at, int(payload["reading"]))
        elif kind == "cycle_count":
            self._op_cycle_count(at, int(payload["day"]))
        elif kind == "heartbeat":
            self._op_heartbeat(at, str(payload["source"]))
        elif kind == "injection":
            self._op_injection(
                at, FailureArchetype(str(payload["archetype"])), int(payload["ordinal"])
            )
        else:  # pragma: no cover - schedule is internal
            raise ValueError(f"unknown simulator operation: {kind}")

    # -- event helpers ------------------------------------------------------------
    def _next_seq(self, source: str, occurred_at: datetime) -> int:
        """Source sequence ordered by occurrence minute.

        A real source increments its sequence as it records an event, not when the event
        is physically created. Ordering by the occurrence minute keeps the observed stream
        monotonic when the scan delay is uniform and still lets a deliberately late event
        arrive out of order.
        """
        minute = int((occurred_at - self._scenario.start).total_seconds() // 60)
        self._seq[source] += 1
        return minute * 100_000 + (self._seq[source] % 100_000)

    def _in_outage(self, source: str, at: datetime) -> bool:
        minute = int((at - self._scenario.start).total_seconds() // 60)
        return any(start <= minute < end for start, end in self._outages[source])

    def _outage_end(self, source: str, at: datetime) -> datetime | None:
        minute = int((at - self._scenario.start).total_seconds() // 60)
        for start, end in self._outages[source]:
            if start <= minute < end:
                return self._scenario.start + timedelta(minutes=end)
        return None

    def _event(
        self,
        *,
        source: str,
        event_type: str,
        event_class: str,
        occurred_at: datetime,
        fields: Mapping[str, Any],
        supersedes: str | None = None,
    ) -> EventPayload:
        seq = self._next_seq(source, occurred_at)
        payload: dict[str, Any] = {
            "event_id": str(simulated_event_id(self._scenario.run_id, source, seq)),
            "run_id": self._scenario.run_id,
            "type": event_type,
            "event_class": event_class,
            "occurred_at": format_utc(occurred_at),
            "source_id": source,
            "source_seq": seq,
            "schema_version": 1,
            "supersedes_event_id": supersedes,
            **fields,
        }
        return parse_event(payload)

    def _record_mutation(
        self,
        *,
        source: MutationSource,
        occurred_at: datetime,
        gtin: str,
        location_id: str,
        lot_id: str,
        field: BalanceField,
        delta: Decimal,
        reason: MutationReason,
        injection_id: Any = None,
        serial: str | None = None,
    ) -> None:
        self._ordinal += 1
        delta = _q(delta)
        mutation = BalanceMutation(
            mutation_id=mutation_id_for(
                self._scenario.run_id,
                source,
                occurred_at,
                f"{gtin}:{location_id}:{lot_id}:{field.value}",
                self._ordinal,
            ),
            run_id=self._scenario.run_id,
            source=source,
            occurred_at=occurred_at,
            gtin=gtin,
            location_id=location_id,
            lot_id=lot_id,
            field=field,
            delta=delta,
            reason=reason,
            injection_id=injection_id,
            serial=serial,
        )
        self._mutations.append(mutation)
        key = (gtin, location_id, lot_id)
        if field is BalanceField.ON_HAND:
            book = self._physical if source is MutationSource.PHYSICAL else self._observed
            book[key] = _q(book.get(key, Decimal("0.000")) + delta)
        else:
            if source is MutationSource.OBSERVED:
                self._allocated[key] = _q(self._allocated.get(key, Decimal("0.000")) + delta)

    def _emit(
        self,
        *,
        source: str,
        event_type: str,
        occurred_at: datetime,
        fields: Mapping[str, Any],
        physical: tuple[tuple[str, str, str, Decimal, MutationReason], ...] = (),
        observed: tuple[tuple[str, str, str, Decimal, MutationReason], ...] = (),
        field: BalanceField = BalanceField.ON_HAND,
        injection_id: Any = None,
        serial: str | None = None,
        can_miss: bool = True,
        delay_minutes: int | None = None,
        event_class: str = "observation",
    ) -> EventPayload | None:
        for location_id, lot_id, gtin, delta, reason in physical:
            self._record_mutation(
                source=MutationSource.PHYSICAL,
                occurred_at=occurred_at,
                gtin=gtin,
                location_id=location_id,
                lot_id=lot_id,
                field=field,
                delta=delta,
                reason=reason,
                injection_id=injection_id,
                serial=serial,
            )
        if can_miss and self._rng.random() < float(self._noise.scan_miss_rate):
            return None
        record_at = occurred_at + timedelta(
            minutes=self._noise.scan_delay_minutes if delay_minutes is None else delay_minutes
        )
        if self._outage_end(source, record_at) is not None:
            # The source is down: the observed record never receives this scan. The
            # physical action above still happened.
            return None
        event = self._event(
            source=source,
            event_type=event_type,
            event_class=event_class,
            occurred_at=occurred_at,
            fields=fields,
        )
        for location_id, lot_id, gtin, delta, reason in observed:
            self._record_mutation(
                source=MutationSource.OBSERVED,
                occurred_at=record_at,
                gtin=gtin,
                location_id=location_id,
                lot_id=lot_id,
                field=field,
                delta=delta,
                reason=reason,
                injection_id=injection_id,
                serial=serial,
            )
        self._append_event(record_at, event)
        if self._rng.random() < float(self._noise.duplicate_rate):
            self._append_event(record_at + timedelta(minutes=1), event)
        return event

    def _append_event(self, arrival_at: datetime, event: EventPayload) -> None:
        horizon = self._scenario.run_end
        if arrival_at <= horizon:
            self._events.append(TimedWorldEvent(arrival_at=arrival_at, event=event))

    def _maybe_correction(
        self, original: EventPayload | None, *, observed_split: tuple[str, str]
    ) -> None:
        if original is None or self._rng.random() >= float(self._noise.correction_rate):
            return
        corrected_at = original.occurred_at + timedelta(minutes=12)
        corrected = self._event(
            source=original.source_id,
            event_type=original.type.value,
            event_class="observation",
            occurred_at=corrected_at,
            fields={
                key: value
                for key, value in original.model_dump(mode="python", exclude_none=True).items()
                if key
                not in {
                    "event_id",
                    "run_id",
                    "type",
                    "event_class",
                    "occurred_at",
                    "source_id",
                    "source_seq",
                    "schema_version",
                    "supersedes_event_id",
                }
            },
            supersedes=str(original.event_id),
        )
        self._append_event(corrected_at + timedelta(minutes=8), corrected)

    # -- operations ---------------------------------------------------------------
    def _op_receipt(self, at: datetime, sku: int, qty: Decimal, dock: str, slow: bool) -> None:
        gtin = gtin_for(sku)
        lot = lot_for(sku)
        expiry = self._expiry[lot]
        event = self._emit(
            source=RECEIVING,
            event_type="receipt",
            occurred_at=at,
            fields={
                "gtin": gtin,
                "lot_id": lot,
                "to_location": dock,
                "qty": f"{qty:.3f}",
                "uom": "EA",
                "expiry": expiry.isoformat(),
            },
            physical=((dock, lot, gtin, qty, MutationReason.RECEIPT),),
            observed=((dock, lot, gtin, qty, MutationReason.RECEIPT),),
        )
        if event is None:
            # The physical receipt exists even though the scan was lost. The observed
            # record never sees it; a later putaway scan closes nothing and the twin has
            # no obligation to flag. This is the honest missing-scan case.
            putaway_at = at + timedelta(minutes=55 if slow else 25)
            self._emit_putaway(putaway_at, gtin, lot, dock, bin_for_index(sku), qty, None)
            return
        putaway_at = at + timedelta(minutes=55 if slow else 25)
        putaway = self._emit_putaway(
            putaway_at, gtin, lot, dock, bin_for_index(sku), qty, event.event_id
        )
        self._maybe_correction(putaway, observed_split=(dock, bin_for_index(sku)))

    def _emit_putaway(
        self,
        at: datetime,
        gtin: str,
        lot: str,
        dock: str,
        target: str,
        qty: Decimal,
        parent_event_id: Any,
    ) -> EventPayload | None:
        del parent_event_id
        observer = target
        if self._rng.random() < float(self._noise.wrong_scan_rate):
            choices = [
                bin_name for bin_name in BINS[zone_of_location(target)] if bin_name != target
            ]
            if choices:
                observer = choices[self._rng.randrange(len(choices))]
        return self._emit(
            source=RECEIVING,
            event_type="putaway",
            occurred_at=at,
            fields={
                "gtin": gtin,
                "lot_id": lot,
                "from_location": dock,
                "to_location": observer,
                "qty": f"{qty:.3f}",
                "uom": "EA",
            },
            physical=(
                (dock, lot, gtin, -qty, MutationReason.PUTAWAY),
                (target, lot, gtin, qty, MutationReason.PUTAWAY),
            ),
            observed=(
                (dock, lot, gtin, -qty, MutationReason.PUTAWAY),
                (observer, lot, gtin, qty, MutationReason.PUTAWAY),
            ),
        )

    def _op_pick(self, at: datetime, sku: int, qty: Decimal, order: int) -> None:
        gtin = gtin_for(sku)
        lot = lot_for(sku)
        location = bin_for_index(sku)
        if self._physical.get((gtin, location, lot), Decimal("0.000")) < qty:
            return
        order_ref = _hmac_ref(self._scenario.run_id, "order", order)
        line_ref = _hmac_ref(self._scenario.run_id, "line", order)
        task_ref = _hmac_ref(self._scenario.run_id, "task", order)
        self._emit(
            source=PICKING,
            event_type="allocate",
            occurred_at=at,
            fields={
                "gtin": gtin,
                "lot_id": lot,
                "location": location,
                "order_id": order_ref,
                "line_id": line_ref,
                "qty": f"{qty:.3f}",
                "uom": "EA",
            },
            observed=((location, lot, gtin, qty, MutationReason.ALLOCATE),),
            field=BalanceField.ALLOCATED,
        )
        pick_at = at + timedelta(minutes=3)
        self._emit(
            source=PICKING,
            event_type="pick",
            occurred_at=pick_at,
            fields={
                "gtin": gtin,
                "lot_id": lot,
                "from_location": location,
                "qty": f"{qty:.3f}",
                "uom": "EA",
                "task_id": task_ref,
            },
            physical=((location, lot, gtin, -qty, MutationReason.PICK),),
            observed=((location, lot, gtin, -qty, MutationReason.PICK),),
            field=BalanceField.ON_HAND,
        )
        self._record_mutation(
            source=MutationSource.OBSERVED,
            occurred_at=pick_at,
            gtin=gtin,
            location_id=location,
            lot_id=lot,
            field=BalanceField.ALLOCATED,
            delta=-qty,
            reason=MutationReason.DEALLOCATE,
        )

    def _op_move(self, at: datetime, sku: int, qty: Decimal, bulk: bool) -> None:
        del bulk
        gtin = gtin_for(sku)
        lot = lot_for(sku)
        source_bin = bin_for_index(sku)
        options = [name for name in BINS[zone_of_location(source_bin)] if name != source_bin]
        if not options or self._physical.get((gtin, source_bin, lot), Decimal("0.000")) < qty:
            return
        target = options[self._rng.randrange(len(options))]
        self._emit(
            source=RECEIVING,
            event_type="move",
            occurred_at=at,
            fields={
                "gtin": gtin,
                "lot_id": lot,
                "from_location": source_bin,
                "to_location": target,
                "qty": f"{qty:.3f}",
                "uom": "EA",
                "task_id": _hmac_ref(self._scenario.run_id, "move", sku),
            },
            physical=(
                (source_bin, lot, gtin, -qty, MutationReason.MOVE),
                (target, lot, gtin, qty, MutationReason.MOVE),
            ),
            observed=(
                (source_bin, lot, gtin, -qty, MutationReason.MOVE),
                (target, lot, gtin, qty, MutationReason.MOVE),
            ),
        )

    def _op_temperature(self, at: datetime, reading: int) -> None:
        cold = [index for index in range(self._scenario.demand.sku_count) if index % 5 == 0]
        if not cold:
            return
        sku = cold[reading % len(cold)]
        gtin = gtin_for(sku)
        lot = lot_for(sku)
        location = bin_for_index(sku)
        temp = Decimal("3.00") + Decimal(reading % 3) * Decimal("0.50")
        self._emit_sensor(at, gtin, lot, location, temp)

    def _emit_sensor(
        self,
        at: datetime,
        gtin: str,
        lot: str,
        location: str,
        temp: Decimal,
        *,
        injection_id: Any = None,
    ) -> None:
        self._emit(
            source=SENSOR,
            event_type="temperature",
            occurred_at=at,
            fields={
                "gtin": gtin,
                "lot_id": lot,
                "location": location,
                "temp_c": f"{temp:.2f}",
            },
            can_miss=True,
            delay_minutes=self._noise.sensor_latency_minutes,
            injection_id=injection_id,
        )

    def _op_cycle_count(self, at: datetime, day: int) -> None:
        sku = (day * 3) % self._scenario.demand.sku_count
        gtin = gtin_for(sku)
        lot = lot_for(sku)
        location = bin_for_index(sku)
        physical = self._physical.get((gtin, location, lot), Decimal("0.000"))
        observed = _q(physical + Decimal(self._rng.randrange(-1, 2)))
        self._emit(
            source=RECEIVING,
            event_type="count",
            occurred_at=at,
            fields={
                "gtin": gtin,
                "lot_id": lot,
                "location": location,
                "observed_qty": f"{max(Decimal('0.000'), observed):.3f}",
                "uom": "EA",
            },
            observed=(
                (
                    location,
                    lot,
                    gtin,
                    _q(observed - physical),
                    MutationReason.COUNT_CORRECTION,
                ),
            ),
            field=BalanceField.ON_HAND,
        )

    def _op_heartbeat(self, at: datetime, source: str) -> None:
        if self._in_outage(source, at):
            return
        delay = (
            self._noise.sensor_latency_minutes
            if source == SENSOR
            else self._noise.scan_delay_minutes
        )
        self._append_event(
            at + timedelta(minutes=delay),
            self._event(
                source=source,
                event_type="source_heartbeat",
                event_class="clock",
                occurred_at=at,
                fields={},
            ),
        )

    # -- injections ---------------------------------------------------------------
    def _op_injection(self, at: datetime, archetype: FailureArchetype, ordinal: int) -> None:
        sku = (ordinal * 7 + list(FailureArchetype).index(archetype) * 3) % max(
            1, self._scenario.demand.sku_count
        )
        gtin = gtin_for(sku)
        lot = lot_for(sku)
        location = bin_for_index(sku)
        qty = Decimal(6 + (ordinal * 4) % 18)
        injection_id = injection_id_for(self._scenario.run_id, archetype, ordinal)
        duration = timedelta(hours=6)
        ended_at: datetime | None = at + duration
        if archetype is FailureArchetype.RECURRING_SHRINK:
            ended_at = self._scenario.run_end
        value_cents = int(qty * self._scenario.demand.unit_value_cents)
        dock = DOCKS[ordinal % len(DOCKS)]
        alternatives = [name for name in BINS[zone_of_location(location)] if name != location]
        target = alternatives[ordinal % len(alternatives)] if alternatives else location
        wrong = alternatives[(ordinal + 1) % len(alternatives)] if alternatives else target
        substitute = (sku + 1) % max(1, self._scenario.demand.sku_count)
        sub_gtin = gtin_for(substitute)
        sub_lot = lot_for(substitute)
        sub_location = bin_for_index(substitute)
        case_location = location
        if archetype is FailureArchetype.PHANTOM_RECEIPT:
            case_location = dock
        elif archetype is FailureArchetype.WRONG_LOCATION_PUTAWAY:
            case_location = wrong
        elif archetype is FailureArchetype.DUPLICATE_SERIAL:
            case_location = dock
        elif archetype is FailureArchetype.SKU_SUBSTITUTION:
            case_location = sub_location
        physical_expiry: date | None = None
        observed_expiry: date | None = None
        if archetype is FailureArchetype.EXPIRY_DRIFT:
            physical_expiry = self._scenario.start.date() + timedelta(days=3)
            observed_expiry = self._scenario.start.date() + timedelta(days=240)
        parameters = {
            "qty": f"{qty:.3f}",
            "zone": zone_of_location(location),
        }
        if physical_expiry is not None and observed_expiry is not None:
            parameters["physical_expiry"] = physical_expiry.isoformat()
            parameters["observed_expiry"] = observed_expiry.isoformat()
        if archetype is FailureArchetype.RECURRING_SHRINK:
            parameters["shrink_units"] = "6.000"
        injection = Injection(
            injection_id=injection_id,
            run_id=self._scenario.run_id,
            archetype=archetype,
            gtin=sub_gtin if archetype is FailureArchetype.SKU_SUBSTITUTION else gtin,
            location_key=case_location,
            lot_id=sub_lot if archetype is FailureArchetype.SKU_SUBSTITUTION else lot,
            started_at=at,
            ended_at=ended_at,
            severity=self._severity(value_cents),
            value_at_risk_cents=value_cents,
            parameters=parameters,
            serial=f"SER-{archetype.value.upper()}-{ordinal:03d}"
            if archetype is FailureArchetype.DUPLICATE_SERIAL
            else None,
            tolerance_version="tolerances.v1",
        )
        self._injections.append(injection)
        if archetype is FailureArchetype.PHANTOM_RECEIPT:
            self._emit(
                source=RECEIVING,
                event_type="receipt",
                occurred_at=at,
                fields={
                    "gtin": gtin,
                    "lot_id": lot,
                    "to_location": dock,
                    "qty": f"{qty:.3f}",
                    "uom": "EA",
                    "expiry": self._expiry[lot].isoformat(),
                },
                observed=((dock, lot, gtin, qty, MutationReason.PHANTOM),),
                injection_id=injection_id,
                can_miss=False,
            )
        elif archetype is FailureArchetype.WRONG_LOCATION_PUTAWAY:
            source_bin = location
            available = self._physical.get((gtin, source_bin, lot), Decimal("0.000"))
            moved = min(qty, available)
            if moved > 0:
                self._emit(
                    source=RECEIVING,
                    event_type="putaway",
                    occurred_at=at,
                    fields={
                        "gtin": gtin,
                        "lot_id": lot,
                        "from_location": source_bin,
                        "to_location": wrong,
                        "qty": f"{moved:.3f}",
                        "uom": "EA",
                    },
                    physical=(
                        (source_bin, lot, gtin, -moved, MutationReason.PUTAWAY),
                        (target, lot, gtin, moved, MutationReason.PUTAWAY),
                    ),
                    observed=(
                        (source_bin, lot, gtin, -moved, MutationReason.PUTAWAY),
                        (wrong, lot, gtin, moved, MutationReason.PUTAWAY),
                    ),
                    injection_id=injection_id,
                    can_miss=False,
                )
        elif archetype is FailureArchetype.NEGATIVE_AVAILABLE:
            available = self._physical.get((gtin, location, lot), Decimal("0.000"))
            alloc_qty = max(qty + Decimal("50.000"), available + Decimal("50.000"))
            self._emit(
                source=PICKING,
                event_type="allocate",
                occurred_at=at,
                fields={
                    "gtin": gtin,
                    "lot_id": lot,
                    "location": location,
                    "order_id": _hmac_ref(self._scenario.run_id, "order", f"neg-{ordinal}"),
                    "line_id": _hmac_ref(self._scenario.run_id, "line", f"neg-{ordinal}"),
                    "qty": f"{alloc_qty:.3f}",
                    "uom": "EA",
                },
                observed=(
                    (
                        location,
                        lot,
                        gtin,
                        alloc_qty,
                        MutationReason.ALLOCATE,
                    ),
                ),
                field=BalanceField.ALLOCATED,
                injection_id=injection_id,
                can_miss=False,
            )
        elif archetype is FailureArchetype.DUPLICATE_SERIAL:
            serial = f"SER-DUP-{ordinal:03d}"
            dock = DOCKS[ordinal % len(DOCKS)]
            fields = {
                "gtin": gtin,
                "lot_id": lot,
                "to_location": dock,
                "qty": f"{qty:.3f}",
                "uom": "EA",
                "serial": serial,
            }
            first = self._emit(
                source=RECEIVING,
                event_type="receipt",
                occurred_at=at,
                fields=fields,
                physical=((dock, lot, gtin, qty, MutationReason.RECEIPT),),
                observed=((dock, lot, gtin, qty, MutationReason.RECEIPT),),
                injection_id=injection_id,
                can_miss=False,
                serial=serial,
            )
            del first
            self._emit(
                source=RECEIVING,
                event_type="receipt",
                occurred_at=at + timedelta(minutes=2),
                fields=fields,
                observed=((dock, lot, gtin, qty, MutationReason.RECEIPT),),
                injection_id=injection_id,
                can_miss=False,
                serial=serial,
            )
        elif archetype is FailureArchetype.SKU_SUBSTITUTION:
            substitute = (sku + 1) % max(1, self._scenario.demand.sku_count)
            sub_gtin = gtin_for(substitute)
            sub_lot = lot_for(substitute)
            sub_location = bin_for_index(substitute)
            available = self._physical.get((sub_gtin, sub_location, sub_lot), Decimal("0.000"))
            picked = min(qty, available)
            if picked > 0:
                self._emit(
                    source=PICKING,
                    event_type="pick",
                    occurred_at=at,
                    fields={
                        "gtin": sub_gtin,
                        "lot_id": sub_lot,
                        "from_location": sub_location,
                        "qty": f"{picked:.3f}",
                        "uom": "EA",
                        "task_id": _hmac_ref(self._scenario.run_id, "task", f"sub-{ordinal}"),
                    },
                    physical=((sub_location, sub_lot, sub_gtin, -picked, MutationReason.PICK),),
                    observed=((sub_location, sub_lot, sub_gtin, -picked, MutationReason.PICK),),
                    injection_id=injection_id,
                    can_miss=False,
                )
        elif archetype is FailureArchetype.COLD_CHAIN:
            self._emit_sensor(
                at,
                gtin,
                lot,
                location,
                Decimal("12.50"),
                injection_id=injection_id,
            )
            self._emit_sensor(
                at + timedelta(minutes=45),
                gtin,
                lot,
                location,
                Decimal("11.00"),
                injection_id=injection_id,
            )
        elif archetype is FailureArchetype.EXPIRY_DRIFT:
            dock = DOCKS[ordinal % len(DOCKS)]
            assert physical_expiry is not None and observed_expiry is not None
            self._emit(
                source=RECEIVING,
                event_type="receipt",
                occurred_at=at,
                fields={
                    "gtin": gtin,
                    "lot_id": lot,
                    "to_location": dock,
                    "qty": f"{qty:.3f}",
                    "uom": "EA",
                    "expiry": observed_expiry.isoformat(),
                },
                physical=((dock, lot, gtin, qty, MutationReason.RECEIPT),),
                observed=((dock, lot, gtin, qty, MutationReason.RECEIPT),),
                injection_id=injection_id,
                can_miss=False,
            )
            self._expiry[lot] = physical_expiry
            self._emit(
                source=RECEIVING,
                event_type="putaway",
                occurred_at=at + timedelta(minutes=20),
                fields={
                    "gtin": gtin,
                    "lot_id": lot,
                    "from_location": dock,
                    "to_location": location,
                    "qty": f"{qty:.3f}",
                    "uom": "EA",
                },
                physical=(
                    (dock, lot, gtin, -qty, MutationReason.PUTAWAY),
                    (location, lot, gtin, qty, MutationReason.PUTAWAY),
                ),
                observed=(
                    (dock, lot, gtin, -qty, MutationReason.PUTAWAY),
                    (location, lot, gtin, qty, MutationReason.PUTAWAY),
                ),
                injection_id=injection_id,
                can_miss=False,
            )
            # A WMS expiry correction arrives after the physical expiry has passed. The
            # event contract has no expiry-correction type, so this is a tiny corrected
            # receipt/putaway pair carrying the physical expiry. It is the observable
            # signal that the recorded expiry was wrong; the domain never sees truth.
            correction_at = min(
                at + timedelta(hours=2),
                self._scenario.run_end - timedelta(minutes=2),
            )
            if correction_at > at:
                self._emit(
                    source=RECEIVING,
                    event_type="receipt",
                    occurred_at=correction_at,
                    fields={
                        "gtin": gtin,
                        "lot_id": lot,
                        "to_location": dock,
                        "qty": "0.001",
                        "uom": "EA",
                        "expiry": physical_expiry.isoformat(),
                    },
                    physical=((dock, lot, gtin, Decimal("0.001"), MutationReason.RECEIPT),),
                    observed=((dock, lot, gtin, Decimal("0.001"), MutationReason.RECEIPT),),
                    injection_id=injection_id,
                    can_miss=False,
                )
                self._emit(
                    source=RECEIVING,
                    event_type="putaway",
                    occurred_at=correction_at + timedelta(minutes=1),
                    fields={
                        "gtin": gtin,
                        "lot_id": lot,
                        "from_location": dock,
                        "to_location": location,
                        "qty": "0.001",
                        "uom": "EA",
                    },
                    physical=(
                        (dock, lot, gtin, -Decimal("0.001"), MutationReason.PUTAWAY),
                        (location, lot, gtin, Decimal("0.001"), MutationReason.PUTAWAY),
                    ),
                    observed=(
                        (dock, lot, gtin, -Decimal("0.001"), MutationReason.PUTAWAY),
                        (location, lot, gtin, Decimal("0.001"), MutationReason.PUTAWAY),
                    ),
                    injection_id=injection_id,
                    can_miss=False,
                )
        elif archetype is FailureArchetype.RECURRING_SHRINK:
            shrink_end = ended_at or self._scenario.run_end
            step = max(1, int((shrink_end - at).total_seconds() // 60) // 6)
            for index in range(6):
                self._record_mutation(
                    source=MutationSource.PHYSICAL,
                    occurred_at=at + timedelta(minutes=index * step),
                    gtin=gtin,
                    location_id=location,
                    lot_id=lot,
                    field=BalanceField.ON_HAND,
                    delta=-Decimal("1.000"),
                    reason=MutationReason.SHRINK,
                    injection_id=injection_id,
                )
            count_at = min(at + timedelta(hours=1), self._scenario.run_end - timedelta(minutes=1))
            if count_at > at:
                physical_qty = max(
                    Decimal("0.000"), self._physical.get((gtin, location, lot), Decimal("0.000"))
                )
                observed_qty = self._observed.get((gtin, location, lot), Decimal("0.000"))
                self._emit(
                    source=RECEIVING,
                    event_type="count",
                    occurred_at=count_at,
                    fields={
                        "gtin": gtin,
                        "lot_id": lot,
                        "location": location,
                        "observed_qty": f"{physical_qty:.3f}",
                        "uom": "EA",
                    },
                    observed=(
                        (
                            location,
                            lot,
                            gtin,
                            _q(physical_qty - observed_qty),
                            MutationReason.COUNT_CORRECTION,
                        ),
                    ),
                    injection_id=injection_id,
                    can_miss=False,
                )

    @staticmethod
    def _severity(value_cents: int) -> Severity:
        if value_cents >= 50_000:
            return Severity.HIGH
        if value_cents >= 10_000:
            return Severity.MEDIUM
        return Severity.LOW

    # -- rows ---------------------------------------------------------------------
    def _rows(self, book: Mapping[tuple[str, str, str], Decimal]) -> tuple[PhysicalBalanceRow, ...]:
        rows: list[PhysicalBalanceRow] = []
        for (gtin, location, lot), qty in sorted(book.items()):
            allocated = self._allocated.get((gtin, location, lot), Decimal("0.000"))
            rows.append(
                PhysicalBalanceRow(
                    run_id=self._scenario.run_id,
                    gtin=gtin,
                    location_id=location,
                    lot_id=lot,
                    qty=_q(qty),
                    allocated=max(Decimal("0.000"), _q(allocated)),
                )
            )
        return tuple(rows)

    def _all_locations(self) -> tuple[str, ...]:
        locations = set(DOCKS) | {QUARANTINE_BIN}
        for zone_bins in BINS.values():
            locations.update(zone_bins)
        return tuple(sorted(locations))


def build_world(scenario: EvaluationScenario, noise: NoiseProfile) -> WorldResult:
    return WarehouseWorld(scenario, noise).run()


def injection_episodes(
    injections: tuple[Injection, ...],
    tolerances: TolerancePolicy,
    *,
    run_end: datetime,
) -> tuple[Episode, ...]:
    """Compatibility wrapper around the pure domain episode constructor."""
    return episodes_from_injections(injections, tolerances, run_end=run_end)


__all__ = [
    "BINS",
    "DOCKS",
    "PICKING",
    "RECEIVING",
    "SENSOR",
    "SOURCES",
    "TimedWorldEvent",
    "WarehouseWorld",
    "WorldResult",
    "WorldSpec",
    "WorldStream",
    "bin_for_index",
    "build_world",
    "gtin_for",
    "injection_episodes",
    "lot_for",
    "zone_for_index",
    "zone_of_location",
]

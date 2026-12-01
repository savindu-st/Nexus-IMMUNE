"""Minimal twin projection for the Phase 1 vertical slice.

The projection is deliberately small: it implements the quantity semantics for receipts,
putaways and the other observation types that a Phase 1 scenario can emit, plus the putaway
obligation opened by a receipt. Everything is a pure, ordered fold over events:

* state is immutable between events; ``TwinProjection`` replaces it atomically;
* no wall-clock read ever happens here (the caller supplies ``occurred_at``);
* quantities are ``Decimal`` with three places, never floats;
* obligations are matched with the versioned policy in :class:`TwinPolicy`.

Phase 2 replaces this with the full event-time twin, watermarks and normalized tables. The
Phase 1 projection is still the reference implementation used by the in-memory adapter.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from immune.domain.events import (
    AllocateEvent,
    DeallocateEvent,
    EventPayload,
    MoveEvent,
    PickEvent,
    PutawayEvent,
    ReceiptEvent,
    ReturnEvent,
    SourceHeartbeatEvent,
)
from immune.domain.ids import obligation_id_for
from immune.domain.time import ensure_utc, format_utc

ZERO = Decimal("0.000")
QUANTITY = Decimal("0.001")


class ObligationStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class ObligationKind(StrEnum):
    PUTAWAY = "putaway"


def _q3(value: Decimal) -> Decimal:
    return value.quantize(QUANTITY)


def _decimal_string(value: Decimal) -> str:
    return f"{_q3(value):.3f}"


@dataclass(frozen=True, slots=True)
class TwinPolicy:
    """Versioned policy values used by the Phase 1 projection.

    Defaults are intentionally conservative and are recorded on every obligation and
    evidence card, so a later policy change cannot silently reinterpret an old decision.
    """

    putaway_due: timedelta = timedelta(hours=1)
    quantity_tolerance_ratio: Decimal = Decimal("0.02")
    quantity_tolerance_units: Decimal = Decimal("1.000")
    source_max_idle: timedelta = timedelta(hours=2)
    policy_version: str = "policy.phase1.v1"

    def __post_init__(self) -> None:
        if self.putaway_due <= timedelta(0):
            raise ValueError("putaway_due must be positive")
        if self.source_max_idle <= timedelta(0):
            raise ValueError("source_max_idle must be positive")
        if self.quantity_tolerance_ratio < 0 or self.quantity_tolerance_units < 0:
            raise ValueError("quantity tolerances must be non-negative")

    def quantity_tolerance(self, expected: Decimal) -> Decimal:
        return max(self.quantity_tolerance_units, _q3(expected * self.quantity_tolerance_ratio))


@dataclass(frozen=True, slots=True)
class StockKey:
    """Aggregate key for a stock balance (architecture §3.7 / §5.3)."""

    run_id: str
    gtin: str
    location_id: str
    lot_id: str
    status: str = "available"

    def as_string(self) -> str:
        return "|".join((self.run_id, self.gtin, self.location_id, self.lot_id, self.status))


@dataclass(frozen=True, slots=True)
class StockBalance:
    key: StockKey
    on_hand: Decimal = ZERO
    allocated: Decimal = ZERO
    version: int = 0
    last_event_offset: int = 0

    @property
    def available(self) -> Decimal:
        return _q3(self.on_hand - self.allocated)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.key.run_id,
            "gtin": self.key.gtin,
            "location_id": self.key.location_id,
            "lot_id": self.key.lot_id,
            "status": self.key.status,
            "on_hand": _decimal_string(self.on_hand),
            "allocated": _decimal_string(self.allocated),
            "available": _decimal_string(self.available),
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class PutawayObligation:
    """An expected putaway that has not happened (architecture §5.2)."""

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
            "qty": _decimal_string(self.qty),
            "remaining_qty": _decimal_string(self.remaining_qty),
            "source_id": self.source_id,
            "opened_by_event_id": str(self.opened_by_event_id),
            "opened_at": format_utc(self.opened_at),
            "deadline": format_utc(self.deadline),
            "policy_version": self.policy_version,
            "status": self.status.value,
            "closed_by_event_id": (
                str(self.closed_by_event_id) if self.closed_by_event_id else None
            ),
            "closed_at": format_utc(self.closed_at) if self.closed_at else None,
            "close_reason": self.close_reason,
            "version": self.version,
        }

    @classmethod
    def from_canonical_dict(cls, raw: Mapping[str, Any]) -> PutawayObligation:
        closed_by = raw.get("closed_by_event_id")
        closed_at = raw.get("closed_at")
        return cls(
            obligation_id=UUID(str(raw["obligation_id"])),
            run_id=str(raw["run_id"]),
            kind=ObligationKind(str(raw["kind"])),
            gtin=str(raw["gtin"]),
            lot_id=str(raw["lot_id"]),
            location_id=str(raw["location_id"]),
            qty=Decimal(str(raw["qty"])),
            remaining_qty=Decimal(str(raw["remaining_qty"])),
            source_id=str(raw["source_id"]),
            opened_by_event_id=UUID(str(raw["opened_by_event_id"])),
            opened_at=_parse_datetime(str(raw["opened_at"])),
            deadline=_parse_datetime(str(raw["deadline"])),
            policy_version=str(raw["policy_version"]),
            status=ObligationStatus(str(raw["status"])),
            closed_by_event_id=UUID(str(closed_by)) if closed_by else None,
            closed_at=_parse_datetime(str(closed_at)) if closed_at else None,
            close_reason=raw.get("close_reason"),
            version=int(raw["version"]),
        )


@dataclass(frozen=True, slots=True)
class SourceHealth:
    """Last-seen health for one logical source (architecture §4.6)."""

    source_id: str
    last_seen: datetime
    max_idle: timedelta
    event_count: int = 0

    def is_healthy(self, at: datetime) -> bool:
        return ensure_utc(at) <= self.last_seen + self.max_idle

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "last_seen": format_utc(self.last_seen),
            "max_idle_seconds": int(self.max_idle.total_seconds()),
            "event_count": self.event_count,
        }


def _parse_datetime(raw: str) -> datetime:
    return ensure_utc(datetime.fromisoformat(raw.replace("Z", "+00:00")))


@dataclass(frozen=True, slots=True)
class TwinState:
    run_id: str
    state_revision: int = 0
    balances: Mapping[StockKey, StockBalance] = field(default_factory=dict)
    obligations: Mapping[UUID, PutawayObligation] = field(default_factory=dict)
    sources: Mapping[str, SourceHealth] = field(default_factory=dict)
    raised_alarm_ids: frozenset[UUID] = frozenset()
    last_event_offset: int = 0

    def overdue_open_obligations(self, at: datetime) -> tuple[PutawayObligation, ...]:
        overdue = [
            obligation for obligation in self.obligations.values() if obligation.is_overdue(at)
        ]
        overdue.sort(key=lambda obligation: (obligation.deadline, str(obligation.obligation_id)))
        return tuple(overdue)

    def open_obligations(self) -> tuple[PutawayObligation, ...]:
        rows = [
            obligation
            for obligation in self.obligations.values()
            if obligation.status is ObligationStatus.OPEN
        ]
        rows.sort(key=lambda obligation: (obligation.deadline, str(obligation.obligation_id)))
        return tuple(rows)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "state_revision": self.state_revision,
            "balances": [
                balance.canonical_dict()
                for balance in sorted(self.balances.values(), key=lambda row: row.key.as_string())
            ],
            "obligations": [
                obligation.canonical_dict()
                for obligation in sorted(
                    self.obligations.values(), key=lambda row: str(row.obligation_id)
                )
            ],
            "sources": [
                source.canonical_dict()
                for source in sorted(self.sources.values(), key=lambda row: row.source_id)
            ],
            "raised_alarm_ids": sorted(str(alarm_id) for alarm_id in self.raised_alarm_ids),
        }

    @classmethod
    def from_canonical_dict(cls, raw: Mapping[str, Any]) -> TwinState:
        balances: dict[StockKey, StockBalance] = {}
        for row in raw.get("balances", []):
            key = StockKey(
                run_id=str(row["run_id"]),
                gtin=str(row["gtin"]),
                location_id=str(row["location_id"]),
                lot_id=str(row["lot_id"]),
                status=str(row["status"]),
            )
            balances[key] = StockBalance(
                key=key,
                on_hand=Decimal(str(row["on_hand"])),
                allocated=Decimal(str(row["allocated"])),
                version=int(row["version"]),
            )
        obligations = {
            UUID(str(row["obligation_id"])): PutawayObligation.from_canonical_dict(row)
            for row in raw.get("obligations", [])
        }
        sources = {
            str(row["source_id"]): SourceHealth(
                source_id=str(row["source_id"]),
                last_seen=_parse_datetime(str(row["last_seen"])),
                max_idle=timedelta(seconds=int(row["max_idle_seconds"])),
                event_count=int(row.get("event_count", 0)),
            )
            for row in raw.get("sources", [])
        }
        return cls(
            run_id=str(raw["run_id"]),
            state_revision=int(raw["state_revision"]),
            balances=balances,
            obligations=obligations,
            sources=sources,
            raised_alarm_ids=frozenset(
                UUID(str(value)) for value in raw.get("raised_alarm_ids", [])
            ),
        )


class TwinProjection:
    """Ordered fold of producer events into :class:`TwinState`."""

    def __init__(
        self,
        run_id: str,
        *,
        policy: TwinPolicy | None = None,
        state: TwinState | None = None,
    ) -> None:
        self._policy = policy or TwinPolicy()
        self._state = state or TwinState(run_id=run_id)

    @property
    def state(self) -> TwinState:
        return self._state

    @property
    def policy(self) -> TwinPolicy:
        return self._policy

    def clone(self) -> TwinProjection:
        return TwinProjection(self._state.run_id, policy=self._policy, state=self._state)

    def apply(self, event: EventPayload, *, offset: int) -> None:
        """Apply one event in canonical append order.

        Events at or below the stored offset were already applied; replay is idempotent at
        the event boundary. Payload semantics follow architecture §5.2 for the types this
        slice implements; types outside the slice are recorded as seen and otherwise
        ignored.
        """
        if offset <= self._state.last_event_offset:
            return
        if isinstance(event, ReceiptEvent):
            self._apply_receipt(event, offset)
        elif isinstance(event, PutawayEvent):
            self._apply_putaway(event, offset)
        elif isinstance(event, MoveEvent):
            self._move(event.from_location, event.to_location, event, event.qty, offset)
        elif isinstance(event, AllocateEvent):
            self._apply_allocate(event, offset)
        elif isinstance(event, DeallocateEvent):
            self._apply_deallocate(event, offset)
        elif isinstance(event, PickEvent):
            self._apply_pick(event, offset)
        elif isinstance(event, ReturnEvent):
            self._apply_receipt_like_return(event, offset)
        if isinstance(event, SourceHeartbeatEvent) or event.event_class.value == "observation":
            self._observe_source(event.source_id, event.occurred_at)
        self._state = replace(
            self._state,
            state_revision=self._state.state_revision + 1,
            last_event_offset=offset,
        )

    def mark_alarms_raised(self, alarm_ids: tuple[UUID, ...]) -> None:
        self._state = replace(
            self._state,
            raised_alarm_ids=self._state.raised_alarm_ids.union(alarm_ids),
        )

    # -- balances -----------------------------------------------------------------

    def _balance(self, key: StockKey) -> StockBalance:
        return self._state.balances.get(
            key,
            StockBalance(key=key, on_hand=ZERO, allocated=ZERO, version=0, last_event_offset=0),
        )

    def _put_balance(self, balance: StockBalance) -> None:
        balances = dict(self._state.balances)
        balances[balance.key] = balance
        self._state = replace(self._state, balances=balances)

    def _change(
        self,
        key: StockKey,
        *,
        on_hand_delta: Decimal = ZERO,
        allocated_delta: Decimal = ZERO,
        offset: int,
    ) -> StockBalance:
        current = self._balance(key)
        updated = replace(
            current,
            on_hand=_q3(current.on_hand + on_hand_delta),
            allocated=_q3(current.allocated + allocated_delta),
            version=current.version + 1,
            last_event_offset=offset,
        )
        self._put_balance(updated)
        return updated

    def _move(
        self,
        from_location: str,
        to_location: str,
        event: PutawayEvent | MoveEvent,
        qty: Decimal,
        offset: int,
    ) -> None:
        gtin = event.gtin
        lot_id = event.lot_id
        self._change(
            StockKey(event.run_id, gtin, from_location, lot_id),
            on_hand_delta=-qty,
            offset=offset,
        )
        self._change(
            StockKey(event.run_id, gtin, to_location, lot_id),
            on_hand_delta=qty,
            offset=offset,
        )

    # -- event handlers -----------------------------------------------------------

    def _observe_source(self, source_id: str, occurred_at: datetime) -> None:
        current = self._state.sources.get(source_id)
        sources = dict(self._state.sources)
        sources[source_id] = SourceHealth(
            source_id=source_id,
            last_seen=occurred_at,
            max_idle=self._policy.source_max_idle,
            event_count=(current.event_count if current else 0) + 1,
        )
        self._state = replace(self._state, sources=sources)

    def _apply_receipt(self, event: ReceiptEvent, offset: int) -> None:
        key = StockKey(event.run_id, event.gtin, event.to_location, event.lot_id)
        self._change(key, on_hand_delta=event.qty, offset=offset)
        obligation_id = obligation_id_for(event.run_id, event.event_id)
        if obligation_id in self._state.obligations:
            return
        obligation = PutawayObligation(
            obligation_id=obligation_id,
            run_id=event.run_id,
            kind=ObligationKind.PUTAWAY,
            gtin=event.gtin,
            lot_id=event.lot_id,
            location_id=event.to_location,
            qty=event.qty,
            remaining_qty=event.qty,
            source_id=event.source_id,
            opened_by_event_id=event.event_id,
            opened_at=event.occurred_at,
            deadline=event.occurred_at + self._policy.putaway_due,
            policy_version=self._policy.policy_version,
        )
        obligations = dict(self._state.obligations)
        obligations[obligation_id] = obligation
        self._state = replace(self._state, obligations=obligations)

    def _apply_putaway(self, event: PutawayEvent, offset: int) -> None:
        self._move(event.from_location, event.to_location, event, event.qty, offset)
        candidates = [
            obligation
            for obligation in self._state.obligations.values()
            if obligation.status is ObligationStatus.OPEN
            and obligation.run_id == event.run_id
            and obligation.gtin == event.gtin
            and obligation.lot_id == event.lot_id
            and obligation.location_id == event.from_location
        ]
        if not candidates:
            return
        candidates.sort(
            key=lambda obligation: (obligation.opened_at, str(obligation.obligation_id))
        )
        obligation = candidates[0]
        tolerance = self._policy.quantity_tolerance(obligation.remaining_qty)
        if event.qty + tolerance < obligation.remaining_qty:
            updated = replace(
                obligation,
                remaining_qty=_q3(obligation.remaining_qty - event.qty),
                version=obligation.version + 1,
            )
        else:
            updated = replace(
                obligation,
                remaining_qty=ZERO,
                status=ObligationStatus.CLOSED,
                closed_by_event_id=event.event_id,
                closed_at=event.occurred_at,
                close_reason="putaway",
                version=obligation.version + 1,
            )
        obligations = dict(self._state.obligations)
        obligations[updated.obligation_id] = updated
        self._state = replace(self._state, obligations=obligations)

    def _apply_allocate(self, event: AllocateEvent, offset: int) -> None:
        key = StockKey(event.run_id, event.gtin, event.location, event.lot_id)
        self._change(key, allocated_delta=event.qty, offset=offset)

    def _apply_deallocate(self, event: DeallocateEvent, offset: int) -> None:
        key = StockKey(event.run_id, event.gtin, event.location, event.lot_id)
        current = self._balance(key)
        released = min(event.qty, current.allocated)
        self._change(key, allocated_delta=-released, offset=offset)

    def _apply_pick(self, event: PickEvent, offset: int) -> None:
        key = StockKey(event.run_id, event.gtin, event.from_location, event.lot_id)
        current = self._balance(key)
        released = min(event.qty, current.allocated)
        self._change(
            key,
            on_hand_delta=-event.qty,
            allocated_delta=-released,
            offset=offset,
        )

    def _apply_receipt_like_return(self, event: ReturnEvent, offset: int) -> None:
        key = StockKey(event.run_id, event.gtin, event.to_location, event.lot_id)
        self._change(key, on_hand_delta=event.qty, offset=offset)

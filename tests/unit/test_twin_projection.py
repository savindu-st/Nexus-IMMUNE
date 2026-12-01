from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from immune.domain.events import EventPayload, parse_event
from immune.domain.ids import simulated_event_id
from immune.domain.innate import overdue_putaway_alarms
from immune.domain.twin import (
    ObligationStatus,
    StockKey,
    TwinPolicy,
    TwinProjection,
    TwinState,
)

pytestmark = pytest.mark.unit

RUN = "run-test-a"
SOURCE = "wms.receiving"
START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)


def _stamp(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


def _base(seq: int, at: datetime, event_type: str, event_class: str) -> dict[str, object]:
    return {
        "event_id": str(simulated_event_id(RUN, SOURCE, seq)),
        "run_id": RUN,
        "type": event_type,
        "event_class": event_class,
        "occurred_at": _stamp(at),
        "source_id": SOURCE,
        "source_seq": seq,
        "schema_version": 1,
        "supersedes_event_id": None,
    }


def receipt(
    seq: int, at: datetime, *, qty: str = "12.000", gtin: str = "01234567890123"
) -> EventPayload:
    return parse_event(
        {
            **_base(seq, at, "receipt", "observation"),
            "gtin": gtin,
            "lot_id": "LOT-8842",
            "to_location": "DOCK-1",
            "qty": qty,
            "uom": "EA",
        }
    )


def putaway(
    seq: int,
    at: datetime,
    *,
    qty: str = "12.000",
    gtin: str = "01234567890123",
    from_location: str = "DOCK-1",
    to_location: str = "BIN-A-01",
) -> EventPayload:
    return parse_event(
        {
            **_base(seq, at, "putaway", "observation"),
            "gtin": gtin,
            "lot_id": "LOT-8842",
            "from_location": from_location,
            "to_location": to_location,
            "qty": qty,
            "uom": "EA",
        }
    )


def allocate(seq: int, at: datetime, *, qty: str = "4.000") -> EventPayload:
    return parse_event(
        {
            **_base(seq, at, "allocate", "observation"),
            "gtin": "01234567890123",
            "lot_id": "LOT-8842",
            "location": "BIN-A-01",
            "order_id": "hmac-sha256:" + "a" * 64,
            "line_id": "hmac-sha256:" + "b" * 64,
            "qty": qty,
            "uom": "EA",
        }
    )


def tick(index: int, at: datetime) -> EventPayload:
    return parse_event(
        {
            "event_id": str(simulated_event_id(RUN, "clock", index)),
            "run_id": RUN,
            "type": "tick",
            "event_class": "clock",
            "occurred_at": _stamp(at),
            "source_id": "clock",
            "source_seq": index,
            "schema_version": 1,
            "supersedes_event_id": None,
        }
    )


def heartbeat(seq: int, at: datetime) -> EventPayload:
    return parse_event({**_base(seq, at, "source_heartbeat", "clock")})


def test_receipt_projects_dock_stock_and_opens_putaway_obligation() -> None:
    projection = TwinProjection(RUN)
    projection.apply(receipt(1, START + timedelta(minutes=15)), offset=1)
    state = projection.state

    key = StockKey(RUN, "01234567890123", "DOCK-1", "LOT-8842")
    balance = state.balances[key]
    assert balance.on_hand == Decimal("12.000")
    assert balance.available == Decimal("12.000")
    assert balance.version == 1

    obligations = state.open_obligations()
    assert len(obligations) == 1
    obligation = obligations[0]
    assert obligation.status is ObligationStatus.OPEN
    assert obligation.deadline == START + timedelta(minutes=15) + timedelta(hours=1)
    assert obligation.source_id == SOURCE


def test_putaway_moves_stock_and_closes_the_obligation() -> None:
    projection = TwinProjection(RUN)
    projection.apply(receipt(1, START), offset=1)
    projection.apply(putaway(2, START + timedelta(minutes=20)), offset=2)

    dock = projection.state.balances[StockKey(RUN, "01234567890123", "DOCK-1", "LOT-8842")]
    bin_row = projection.state.balances[StockKey(RUN, "01234567890123", "BIN-A-01", "LOT-8842")]
    assert dock.on_hand == Decimal("0.000")
    assert bin_row.on_hand == Decimal("12.000")
    assert projection.state.open_obligations() == ()
    closed = next(iter(projection.state.obligations.values()))
    assert closed.status is ObligationStatus.CLOSED
    assert closed.close_reason == "putaway"


def test_partial_putaway_keeps_the_remainder_open() -> None:
    projection = TwinProjection(RUN)
    projection.apply(receipt(1, START, qty="12.000"), offset=1)
    projection.apply(putaway(2, START + timedelta(minutes=20), qty="5.000"), offset=2)

    obligation = next(iter(projection.state.obligations.values()))
    assert obligation.status is ObligationStatus.OPEN
    assert obligation.remaining_qty == Decimal("7.000")
    dock = projection.state.balances[StockKey(RUN, "01234567890123", "DOCK-1", "LOT-8842")]
    assert dock.on_hand == Decimal("7.000")


def test_putaway_within_tolerance_closes_the_obligation() -> None:
    projection = TwinProjection(RUN)
    projection.apply(receipt(1, START, qty="100.000"), offset=1)
    projection.apply(putaway(2, START + timedelta(minutes=20), qty="99.000"), offset=2)
    obligation = next(iter(projection.state.obligations.values()))
    assert obligation.status is ObligationStatus.CLOSED


def test_overdue_alarm_requires_deadline_and_a_healthy_source() -> None:
    projection = TwinProjection(RUN, policy=TwinPolicy(putaway_due=timedelta(minutes=60)))
    projection.apply(receipt(1, START), offset=1)
    projection.apply(heartbeat(2, START + timedelta(minutes=30)), offset=2)

    early = overdue_putaway_alarms(
        projection.state,
        at=START + timedelta(minutes=59),
        fired_by_event_id=tick(59, START + timedelta(minutes=59)).event_id,
    )
    assert early == ()

    firing_tick = tick(61, START + timedelta(minutes=61))
    projection.apply(firing_tick, offset=3)
    alarms = overdue_putaway_alarms(
        projection.state,
        at=START + timedelta(minutes=61),
        fired_by_event_id=firing_tick.event_id,
    )
    assert len(alarms) == 1
    assert alarms[0].reason_code.value == "phantom_receipt"
    assert alarms[0].provisional is True
    assert alarms[0].case_key.endswith("|phantom_receipt")


def test_unhealthy_source_suppresses_the_alarm() -> None:
    projection = TwinProjection(
        RUN,
        policy=TwinPolicy(putaway_due=timedelta(minutes=60), source_max_idle=timedelta(minutes=30)),
    )
    projection.apply(receipt(1, START), offset=1)
    alarms = overdue_putaway_alarms(
        projection.state,
        at=START + timedelta(minutes=61),
        fired_by_event_id=tick(61, START + timedelta(minutes=61)).event_id,
    )
    assert alarms == ()


def test_available_accounts_for_allocations() -> None:
    projection = TwinProjection(RUN)
    projection.apply(receipt(1, START), offset=1)
    projection.apply(putaway(2, START + timedelta(minutes=5)), offset=2)
    projection.apply(allocate(3, START + timedelta(minutes=6), qty="4.000"), offset=3)
    row = projection.state.balances[StockKey(RUN, "01234567890123", "BIN-A-01", "LOT-8842")]
    assert row.on_hand == Decimal("12.000")
    assert row.allocated == Decimal("4.000")
    assert row.available == Decimal("8.000")


def test_reapplying_a_committed_offset_is_idempotent() -> None:
    projection = TwinProjection(RUN)
    event = receipt(1, START)
    projection.apply(event, offset=1)
    first = projection.state.canonical_dict()
    projection.apply(event, offset=1)
    assert projection.state.canonical_dict() == first


def test_state_canonical_round_trip() -> None:
    projection = TwinProjection(RUN)
    projection.apply(receipt(1, START), offset=1)
    projection.apply(heartbeat(2, START + timedelta(minutes=30)), offset=2)
    state = projection.state
    restored = TwinState.from_canonical_dict(state.canonical_dict())
    assert restored.canonical_dict() == state.canonical_dict()

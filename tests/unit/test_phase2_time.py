from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from immune.application.clock import CLOCK_SOURCE_ID, plan_ticks
from immune.application.event_time import EventTimeEngine
from immune.domain.events import parse_event
from immune.domain.ids import simulated_event_id
from immune.domain.time import format_utc
from immune.domain.twin_v2 import (
    SourceClass,
    SourcePolicy,
    SourceState,
    SourceStatus,
    StockKey,
    TwinPolicyV2,
    TwinProjectionV2,
    TwinStateV2,
)

pytestmark = pytest.mark.unit
START = datetime(2026, 2, 2, 8, 0, tzinfo=UTC)


def _event(
    event_type: str,
    source_seq: int,
    occurred_at: datetime,
    *,
    event_class: str = "observation",
    source_id: str = "wms.receiving",
    **fields: object,
) -> object:
    return parse_event(
        {
            "event_id": str(simulated_event_id("run-p2-unit", source_id, source_seq)),
            "run_id": "run-p2-unit",
            "type": event_type,
            "event_class": event_class,
            "occurred_at": format_utc(occurred_at),
            "source_id": source_id,
            "source_seq": source_seq,
            "schema_version": 1,
            "supersedes_event_id": None,
            **fields,
        }
    )


def test_plan_ticks_is_gap_free_and_aligned() -> None:
    start = START
    assert [
        tick.index
        for tick in plan_ticks(
            last_index=-1,
            now=start + timedelta(minutes=3),
            start=start,
            interval=timedelta(minutes=1),
        )
    ] == [0, 1, 2, 3]
    assert [
        tick.index
        for tick in plan_ticks(
            last_index=2,
            now=start + timedelta(minutes=4),
            start=start,
            interval=timedelta(minutes=1),
        )
    ] == [3, 4]
    assert (
        plan_ticks(
            last_index=4,
            now=start + timedelta(minutes=4),
            start=start,
            interval=timedelta(minutes=1),
        )
        == ()
    )


def test_plan_ticks_across_a_day_boundary() -> None:
    start = datetime(2026, 2, 2, 23, 58, tzinfo=UTC)
    ticks = plan_ticks(
        last_index=-1,
        now=datetime(2026, 2, 3, 0, 2, tzinfo=UTC),
        start=start,
        interval=timedelta(minutes=1),
    )
    assert [tick.index for tick in ticks] == [0, 1, 2, 3, 4]
    assert ticks[-1].occurred_at == datetime(2026, 2, 3, 0, 2, tzinfo=UTC)


def test_tick_source_identity_is_owned_by_the_clock_module() -> None:
    from immune.application.clock import ClockService

    class Sink:
        def __init__(self) -> None:
            self.events = []

        def append(self, event: object) -> object:
            self.events.append(event)
            from immune.application.ports import AppendResult

            return AppendResult(event_id=event.event_id, offset=len(self.events), duplicate=False)

        def append_batch(self, events: object) -> object:
            return [self.append(event) for event in events]  # type: ignore[attr-defined]

    sink = Sink()
    service = ClockService(run_id="run-p2-unit", sink=sink, start=START)  # type: ignore[arg-type]
    service.emit_until(START + timedelta(minutes=2))
    assert all(event.source_id == CLOCK_SOURCE_ID for event in sink.events)
    assert [event.source_seq for event in sink.events] == [0, 1, 2]


def _engine(policy: TwinPolicyV2 | None = None) -> EventTimeEngine:
    return EventTimeEngine(
        "run-p2-unit",
        policy=policy or TwinPolicyV2(),
        source_registry={
            "wms.receiving": SourcePolicy(
                source_id="wms.receiving",
                source_class=SourceClass.SCANNER,
                allowed_lateness=timedelta(minutes=15),
                max_idle=timedelta(minutes=30),
                heartbeat=timedelta(minutes=10),
            ),
            "clock": SourcePolicy(
                source_id="clock",
                source_class=SourceClass.CLOCK,
                allowed_lateness=timedelta(0),
                max_idle=timedelta(minutes=2),
                heartbeat=timedelta(minutes=1),
            ),
        },
    )


def test_source_health_transitions_slow_and_gap() -> None:
    slow = SourceState(
        source_id="wms.receiving",
        source_class=SourceClass.SCANNER,
        allowed_lateness=timedelta(minutes=15),
        max_idle=timedelta(minutes=30),
        heartbeat=timedelta(minutes=10),
        last_seen=START,
    )
    assert slow.evaluate(START + timedelta(minutes=20)) is SourceStatus.SLOW
    assert slow.evaluate(START + timedelta(minutes=31)) is SourceStatus.DATA_GAP

    engine = _engine()
    payload = _event(
        "receipt",
        1,
        START,
        gtin="01234567890123",
        lot_id="LOT-1",
        to_location="DOCK-1",
        qty="5.000",
        uom="EA",
    )
    from immune.application.canonical import event_hash
    from immune.application.ports import EventRecord

    record = EventRecord(
        event=payload,
        offset=1,
        ingested_at=START,
        canonical_hash=event_hash(payload),  # type: ignore[arg-type]
    )
    engine.process(record)
    assert engine.state.sources["wms.receiving"].last_seen == START
    assert engine.state.sources["wms.receiving"].event_count == 1
    tick_at = START + timedelta(minutes=31)
    tick = _event("tick", 31, tick_at, event_class="clock", source_id="clock")
    from immune.application.canonical import event_hash as digest

    engine.process(
        EventRecord(event=tick, offset=2, ingested_at=tick_at, canonical_hash=digest(tick))  # type: ignore[arg-type]
    )
    source = engine.state.sources["wms.receiving"]
    assert source.status is SourceStatus.DATA_GAP
    assert any(gap.closed_at is None for gap in engine.state.gaps.values())
    assert engine.global_watermark() == tick_at


def test_putaway_matching_partial_close_and_available() -> None:
    projection = TwinProjectionV2("run-p2-unit", state=TwinStateV2("run-p2-unit"))
    receipt = _event(
        "receipt",
        1,
        START,
        gtin="01234567890123",
        lot_id="LOT-1",
        to_location="DOCK-1",
        qty="10.000",
        uom="EA",
    )
    projection.apply(receipt)  # type: ignore[arg-type]
    key = StockKey("run-p2-unit", "01234567890123", "DOCK-1", "LOT-1")
    assert projection.state.balances[key].on_hand == Decimal("10.000")
    obligation = next(iter(projection.state.obligations.values()))
    assert obligation.remaining_qty == Decimal("10.000")
    partial = _event(
        "putaway",
        2,
        START + timedelta(minutes=5),
        gtin="01234567890123",
        lot_id="LOT-1",
        from_location="DOCK-1",
        to_location="BIN-A-01",
        qty="4.000",
        uom="EA",
    )
    projection.apply(partial)  # type: ignore[arg-type]
    obligation = projection.state.obligations[obligation.obligation_id]
    assert obligation.remaining_qty == Decimal("6.000")
    assert obligation.status.value == "open"
    final = _event(
        "putaway",
        3,
        START + timedelta(minutes=6),
        gtin="01234567890123",
        lot_id="LOT-1",
        from_location="DOCK-1",
        to_location="BIN-A-01",
        qty="6.000",
        uom="EA",
    )
    projection.apply(final)  # type: ignore[arg-type]
    assert projection.state.obligations[obligation.obligation_id].status.value == "closed"
    assert projection.state.balances[key].available == Decimal("0.000")


def test_as_of_allocation_sequence_and_deallocation_cancels() -> None:
    projection = TwinProjectionV2("run-p2-unit", state=TwinStateV2("run-p2-unit"))
    receipt = _event(
        "receipt",
        1,
        START,
        gtin="01234567890123",
        lot_id="LOT-1",
        to_location="BIN-A-01",
        qty="10.000",
        uom="EA",
    )
    projection.apply(receipt)  # type: ignore[arg-type]
    allocation = _event(
        "allocate",
        2,
        START + timedelta(minutes=1),
        gtin="01234567890123",
        lot_id="LOT-1",
        location="BIN-A-01",
        order_id="hmac-sha256:" + "a" * 64,
        line_id="hmac-sha256:" + "b" * 64,
        qty="3.000",
        uom="EA",
    )
    projection.apply(allocation)  # type: ignore[arg-type]
    key = StockKey("run-p2-unit", "01234567890123", "BIN-A-01", "LOT-1")
    assert projection.state.balances[key].available == Decimal("7.000")
    deallocate = _event(
        "deallocate",
        3,
        START + timedelta(minutes=2),
        gtin="01234567890123",
        lot_id="LOT-1",
        location="BIN-A-01",
        order_id="hmac-sha256:" + "a" * 64,
        line_id="hmac-sha256:" + "b" * 64,
        qty="1.000",
        uom="EA",
    )
    projection.apply(deallocate)  # type: ignore[arg-type]
    assert projection.state.balances[key].available == Decimal("8.000")
    key_allocation = ("hmac-sha256:" + "a" * 64, "hmac-sha256:" + "b" * 64)
    assert projection.state.allocations[key_allocation].status.value == "allocated"


def test_notification_safety_poll_reports_missed_notifications() -> None:
    from immune.adapters.db.notifications import PostgresPhase2Listener

    assert PostgresPhase2Listener.safety_poll(source_head=10, committed_cursor=10) == (
        False,
        True,
    )
    assert PostgresPhase2Listener.safety_poll(source_head=11, committed_cursor=10) == (
        True,
        True,
    )


def test_confidence_is_clamped_and_hashed_as_decimal_strings() -> None:
    projection = TwinProjectionV2("run-p2-unit", state=TwinStateV2("run-p2-unit"))
    receipt = _event(
        "receipt",
        1,
        START,
        gtin="01234567890123",
        lot_id="LOT-1",
        to_location="DOCK-1",
        qty="1.000",
        uom="EA",
    )
    projection.apply(receipt)  # type: ignore[arg-type]
    confidence = next(iter(projection.state.confidence.values()))
    for value in (
        confidence.coverage,
        confidence.staleness,
        confidence.integrity,
        confidence.value,
    ):
        assert Decimal("0") <= value <= Decimal("1")
    assert isinstance(confidence.canonical_dict()["value"], str)


@pytest.mark.phase7
def test_correction_beyond_the_replay_bound_is_flagged() -> None:
    from immune.application.canonical import event_hash
    from immune.application.ports import EventRecord

    policy = TwinPolicyV2(max_correction_replay=timedelta(days=1))
    engine = _engine(policy)
    original = _event(
        "receipt",
        1,
        START,
        gtin="01234567890123",
        lot_id="LOT-1",
        to_location="DOCK-1",
        qty="5.000",
        uom="EA",
    )
    engine.process(
        EventRecord(
            event=original,  # type: ignore[arg-type]
            offset=1,
            ingested_at=START,
            canonical_hash=event_hash(original),  # type: ignore[arg-type]
        )
    )
    corrected_at = START + timedelta(days=8)
    correction = _event(
        "receipt",
        2,
        corrected_at,
        gtin="01234567890123",
        lot_id="LOT-1",
        to_location="DOCK-1",
        qty="6.000",
        uom="EA",
        supersedes_event_id=str(original.event_id),  # type: ignore[attr-defined]
    )
    engine.process(
        EventRecord(
            event=correction,  # type: ignore[arg-type]
            offset=2,
            ingested_at=corrected_at,
            canonical_hash=event_hash(correction),  # type: ignore[arg-type]
        )
    )
    assert engine.corrections[-1].reason == "supersedes"
    assert engine.corrections[-1].bound_exceeded is True
    assert engine.corrections[-1].replay_length == 2

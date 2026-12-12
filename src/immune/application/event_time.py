"""Canonical event-time engine for Phase 2.

The engine owns live and canonical projections, per-source watermarks, source health,
corrections, promotion/supersession and versioned feature windows. It is deterministic:
every decision is derived from the event log and the injected policy; no wall clock is read.
"""

from __future__ import annotations

import hashlib
import heapq
import itertools
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid5

from immune.application.canonical import canonical_json, state_hash
from immune.application.cases_v2 import Phase2CaseService
from immune.application.ports import CorrectionRecord, EventRecord
from immune.domain.cases import ArchetypeFamily, EvidenceReason
from immune.domain.events import (
    AllocateEvent,
    DeallocateEvent,
    EventPayload,
    EventType,
    MoveEvent,
    PickEvent,
    PutawayEvent,
    TickEvent,
)
from immune.domain.ids import alarm_id_for
from immune.domain.innate import Alarm
from immune.domain.time import ensure_utc, format_utc
from immune.domain.twin import ZERO, StockKey
from immune.domain.twin_v2 import (
    CORRECTION_NAMESPACE,
    CanonicalKey,
    EventClassification,
    FeatureWindow,
    ObligationKind,
    ObligationStatus,
    SourceClass,
    SourceGap,
    SourcePolicy,
    SourceState,
    SourceStatus,
    TwinPolicyV2,
    TwinProjectionV2,
    TwinStateV2,
    feature_window_id_for,
    gap_id_for,
)

QUANTITY = Decimal("0.001")


def _q(value: Decimal) -> Decimal:
    return value.quantize(QUANTITY)


def _dec(value: Decimal) -> str:
    return f"{_q(value):.3f}"


def correction_id_for(run_id: str, trigger_event_id: UUID) -> UUID:
    return uuid5(CORRECTION_NAMESPACE, f"{run_id}:{trigger_event_id}")


def _source_status_at(state: SourceState, at: datetime) -> SourceStatus:
    return state.evaluate(at)


class EventTimeEngine:
    def __init__(
        self,
        run_id: str,
        *,
        policy: TwinPolicyV2,
        source_registry: Mapping[str, SourcePolicy] | None = None,
        case_service: Phase2CaseService | None = None,
        canonical_order: bool = False,
    ) -> None:
        self._run_id = run_id
        self._canonical_order = canonical_order
        self._policy = policy
        self._registry = dict(source_registry or {})
        self._case_service = case_service
        self._state = TwinStateV2(run_id=run_id)
        self._canonical = TwinProjectionV2(run_id, policy=policy, state=self._state)
        self._live = TwinProjectionV2(run_id, policy=policy, state=self._state.clone())
        self._records: dict[UUID, EventRecord] = {}
        self._pending: dict[UUID, EventRecord] = {}
        self._last_seq: dict[str, int] = {}
        self.corrections: list[CorrectionRecord] = []
        self._raised: set[UUID] = set()
        self._feature_versions: dict[str, int] = {}
        self._force_window_entities: set[str] = set()
        self.classifications: dict[UUID, EventClassification] = {}
        self.finalization_lags_ms: list[float] = []
        # Deadline heap for open putaway obligations. Entries are lazily validated on
        # pop, so a closed or rebuilt obligation costs no scan. Ties preserve the
        # previous (deadline, obligation_id) order.
        self._deadline_heap: list[tuple[datetime, str, UUID]] = []
        self._deadline_state: TwinStateV2 | None = None
        self._deadline_synced = 0
        self._register_sources()

    # -- lifecycle ----------------------------------------------------------------
    def _register_sources(self) -> None:
        for source_id, policy in self._registry.items():
            if source_id not in self._state.sources:
                self._state.sources[source_id] = SourceState(
                    source_id=source_id,
                    source_class=policy.source_class,
                    allowed_lateness=policy.allowed_lateness,
                    max_idle=policy.max_idle,
                    heartbeat=policy.heartbeat,
                )

    def restore(self, state: TwinStateV2) -> None:
        self._state = state
        self._canonical = TwinProjectionV2(self._run_id, policy=self._policy, state=self._state)
        self._live = TwinProjectionV2(self._run_id, policy=self._policy, state=self._state.clone())
        self._raised = set(state.raised_alarm_ids)
        self._register_sources()

    def restore_pending(self, records: Sequence[EventRecord]) -> None:
        wanted = set(self._state.pending_event_ids)
        for record in records:
            self._records[record.event.event_id] = record
            self._last_seq[record.event.source_id] = max(
                self._last_seq.get(record.event.source_id, -1), record.event.source_seq
            )
            if record.event.event_id in wanted:
                self._pending[record.event.event_id] = record
        if self._pending:
            self._rebuild_live()
        object.__setattr__(
            self._state,
            "pending_event_ids",
            tuple(record.event.event_id for record in self._pending.values()),
        )

    @property
    def state(self) -> TwinStateV2:
        return self._state

    @property
    def live_state(self) -> TwinStateV2:
        return self._live.state

    @property
    def records(self) -> tuple[EventRecord, ...]:
        return tuple(self._records.values())

    @property
    def pending_event_ids(self) -> tuple[UUID, ...]:
        return tuple(self._pending)

    def preload(self, records: Iterable[EventRecord]) -> None:
        """Load historical records without applying them (restart support)."""
        for record in records:
            self._records[record.event.event_id] = record
            self._last_seq[record.event.source_id] = max(
                self._last_seq.get(record.event.source_id, -1), record.event.source_seq
            )

    # -- source health and watermark ---------------------------------------------
    def _update_source(self, event: EventPayload) -> None:
        source = self._state.sources.get(event.source_id)
        if source is None:
            policy = self._registry.get(event.source_id)
            if policy is None:
                policy = SourcePolicy(
                    source_id=event.source_id,
                    source_class=SourceClass.SCANNER,
                    allowed_lateness=self._policy.allowed_lateness,
                    max_idle=timedelta(minutes=30),
                    heartbeat=timedelta(minutes=10),
                )
            source = SourceState(
                source_id=event.source_id,
                source_class=policy.source_class,
                allowed_lateness=policy.allowed_lateness,
                max_idle=policy.max_idle,
                heartbeat=policy.heartbeat,
            )
        last_seen = source.last_seen
        if last_seen is None or event.occurred_at > last_seen:
            last_seen = event.occurred_at
        max_occurred = source.max_occurred_at
        if max_occurred is None or event.occurred_at > max_occurred:
            max_occurred = event.occurred_at
        status = source.status
        if event.type is EventType.TICK:
            status = SourceStatus.HEALTHY
        self._state.sources[event.source_id] = replace(
            source,
            last_seen=last_seen,
            max_occurred_at=max_occurred,
            status=status,
            event_count=source.event_count + 1,
            version=source.version + 1,
        )

    def _evaluate_sources(self, at: datetime) -> None:
        for source_id, source in list(self._state.sources.items()):
            previous = source.status
            status = _source_status_at(source, at)
            if previous is SourceStatus.DATA_GAP and status is not SourceStatus.DATA_GAP:
                self._close_gap(source_id, at)
            if (
                status is SourceStatus.DATA_GAP
                and previous is not SourceStatus.DATA_GAP
                and (source.last_seen is not None)
            ):
                gap_id = gap_id_for(self._run_id, source_id, at)
                self._state.gaps[gap_id] = SourceGap(
                    gap_id=gap_id,
                    run_id=self._run_id,
                    source_id=source_id,
                    opened_at=at,
                    last_seen=source.last_seen,
                )
            self._state.sources[source_id] = replace(source, status=status)

    def _close_gap(self, source_id: str, at: datetime) -> None:
        for gap_id, gap in list(self._state.gaps.items()):
            if gap.source_id == source_id and gap.closed_at is None:
                self._state.gaps[gap_id] = replace(gap, closed_at=at)

    def global_watermark(self) -> datetime | None:
        values: list[datetime] = []
        for source in self._state.sources.values():
            if not source.active or source.status is SourceStatus.DATA_GAP:
                continue
            watermark = source.source_watermark
            if watermark is not None:
                values.append(watermark)
        if not values:
            return None
        watermark = min(values)
        object.__setattr__(self._state, "global_watermark", watermark)
        return watermark

    # -- event processing ---------------------------------------------------------
    def process(self, record: EventRecord) -> None:
        event = record.event
        if event.event_id in self._records:
            return
        self._records[event.event_id] = record
        source_seq = self._last_seq.get(event.source_id, -1)
        self._last_seq[event.source_id] = max(source_seq, event.source_seq)
        self._update_source(event)
        watermark = self.global_watermark()
        classification = EventClassification(
            late=(
                not self._canonical_order
                and watermark is not None
                and event.occurred_at <= watermark
            ),
            out_of_order=(not self._canonical_order and event.source_seq < source_seq),
            correction=event.supersedes_event_id is not None,
            superseded_event_id=event.supersedes_event_id,
        )
        self.classifications[event.event_id] = classification
        object.__setattr__(
            self._state, "last_event_offset", max(self._state.last_event_offset, record.offset)
        )

        if event.type is EventType.TICK:
            assert isinstance(event, TickEvent)
            object.__setattr__(
                self._state, "tick_index", max(self._state.tick_index, event.source_seq)
            )
            self._evaluate_sources(event.occurred_at)
            self._pending[event.event_id] = record
            self._apply_live(record)
            self._advance(event.occurred_at)
            self._check_alarms_and_cases(event)
            self._sync_pending_field()
            return

        if classification.correction or classification.late:
            before = state_hash(self._state.canonical_dict()).hex()
            before_key = self._state.last_canonical_key
            self._rebuild_canonical(trigger=event)
            if watermark is not None and event.occurred_at > watermark:
                self._pending[event.event_id] = record
            self._rebuild_live()
            self._record_correction(event, classification, before, before_key)
            self.apply_correction_hooks()
            self.build_feature_windows()
            self._sync_pending_field()
            return

        if classification.out_of_order:
            self._pending[event.event_id] = record
            self._rebuild_live()
            self._sync_pending_field()
            return

        self._pending[event.event_id] = record
        self._apply_live(record)
        self._advance(event.occurred_at)
        self._sync_pending_field()

    def _apply_live(self, record: EventRecord) -> None:
        event = record.event
        live_key = CanonicalKey.from_event(event)
        current_live_key = self._live.state.last_canonical_key
        if not current_live_key or live_key.as_string() >= current_live_key:
            self._live.apply(event)
            object.__setattr__(self._live.state, "last_canonical_key", live_key.as_string())
        else:
            self._rebuild_live()

    def _sync_pending_field(self) -> None:
        object.__setattr__(
            self._state,
            "pending_event_ids",
            tuple(record.event.event_id for record in self._pending.values()),
        )
        object.__setattr__(
            self._state,
            "live_revision",
            max(self._state.live_revision, self._live.state.live_revision),
        )

    def _advance(self, at: datetime) -> None:
        watermark = self.global_watermark()
        if watermark is None:
            return
        due = sorted(self._pending.values(), key=lambda row: CanonicalKey.from_event(row.event))
        finalized = 0
        for record in due:
            if record.event.occurred_at > watermark:
                break
            self._canonical.apply(record.event)
            object.__setattr__(
                self._state, "last_canonical_key", CanonicalKey.from_event(record.event).as_string()
            )
            self._pending.pop(record.event.event_id, None)
            self.finalization_lags_ms.append(
                max(0.0, (at - record.event.occurred_at).total_seconds() * 1000.0)
            )
            finalized += 1
        if finalized:
            object.__setattr__(
                self._state,
                "last_event_offset",
                max(
                    self._state.last_event_offset,
                    max(record.offset for record in due[:finalized]),
                ),
            )
        self._maybe_promote(at)

    def _effective_records(self, *, until: datetime | None) -> list[EventRecord]:
        available = [
            record
            for record in self._records.values()
            if until is None or record.event.occurred_at <= until
        ]
        superseded = {
            record.event.supersedes_event_id
            for record in available
            if record.event.supersedes_event_id is not None
        }
        effective = [record for record in available if record.event.event_id not in superseded]
        effective.sort(key=lambda row: CanonicalKey.from_event(row.event))
        return effective

    def _rebuild_canonical(self, *, trigger: EventPayload | None = None) -> str:
        watermark = self.global_watermark()
        base = TwinStateV2(
            run_id=self._run_id,
            state_hash_version=self._state.state_hash_version,
            sources=self._state.sources,
            gaps=self._state.gaps,
            feature_windows=self._state.feature_windows,
            tick_index=self._state.tick_index,
            global_watermark=watermark,
            raised_alarm_ids=frozenset(self._raised),
            last_event_offset=self._state.last_event_offset,
            temperature_excursions=self._state.temperature_excursions,
        )
        projection = TwinProjectionV2(self._run_id, policy=self._policy, state=base)
        for record in self._effective_records(until=watermark):
            projection.apply(record.event)
            object.__setattr__(
                base, "last_canonical_key", CanonicalKey.from_event(record.event).as_string()
            )
        self._canonical = projection
        self._state = base
        if watermark is not None:
            for event_id, record in list(self._pending.items()):
                if record.event.occurred_at <= watermark:
                    self._pending.pop(event_id, None)
        if trigger is not None:
            affected = {window.entity_key for window in self._state.feature_windows.values()}
            self._force_window_entities.update(affected)
        return state_hash(self._state.canonical_dict()).hex()

    def _rebuild_live(self) -> None:
        base = TwinStateV2(
            run_id=self._run_id,
            state_hash_version=self._state.state_hash_version,
            sources=self._state.sources,
            gaps=self._state.gaps,
            feature_windows=self._state.feature_windows,
            tick_index=self._state.tick_index,
            global_watermark=self._state.global_watermark,
            raised_alarm_ids=frozenset(self._raised),
            temperature_excursions=self._state.temperature_excursions,
        )
        projection = TwinProjectionV2(self._run_id, policy=self._policy, state=base)
        for record in self._effective_records(until=None):
            projection.apply(record.event)
            object.__setattr__(
                base, "last_canonical_key", CanonicalKey.from_event(record.event).as_string()
            )
        self._live = projection
        object.__setattr__(base, "live_revision", base.state_revision)
        object.__setattr__(base, "last_event_offset", self._state.last_event_offset)

    def _record_correction(
        self,
        event: EventPayload,
        classification: EventClassification,
        old_hash: str,
        replay_from_key: str,
    ) -> CorrectionRecord:
        new_hash = state_hash(self._state.canonical_dict()).hex()
        diff = {
            "trigger_event_id": str(event.event_id),
            "superseded_event_id": (
                str(event.supersedes_event_id) if event.supersedes_event_id else None
            ),
            "old_state_hash": old_hash,
            "new_state_hash": new_hash,
        }
        diff_hash = hashlib.sha256(canonical_json(diff)).hexdigest()
        earliest = event.occurred_at
        if event.supersedes_event_id is not None:
            target = self._records.get(event.supersedes_event_id)
            if target is not None:
                earliest = min(earliest, target.event.occurred_at)
        bound_exceeded = (event.occurred_at - earliest) > self._policy.max_correction_replay
        correction = CorrectionRecord(
            correction_id=correction_id_for(self._run_id, event.event_id),
            run_id=self._run_id,
            trigger_event_id=event.event_id,
            superseded_event_id=event.supersedes_event_id,
            reason="supersedes" if classification.correction else "late",
            replay_from_key=replay_from_key,
            replay_to_key=self._state.last_canonical_key,
            old_state_hash=old_hash,
            new_state_hash=new_hash,
            diff_hash=diff_hash,
            replay_length=len(self._records),
            bound_exceeded=bound_exceeded,
            plan_revision_required=False,
            reconciliation_required=self._has_control_for(event),
            occurred_at=event.occurred_at,
        )
        self.corrections.append(correction)
        return correction

    def _has_control_for(self, event: EventPayload) -> bool:
        control_types = {
            EventType.ADJUSTMENT,
            EventType.QUARANTINE,
            EventType.RELEASE,
            EventType.FREEZE,
            EventType.UNFREEZE,
        }
        return any(
            record.event.type in control_types and record.event.occurred_at <= event.occurred_at
            for record in self._records.values()
        )

    # -- alarms, promotion and supersession --------------------------------------
    def _sync_deadline_heap(self, state: TwinStateV2) -> None:
        """Add newly opened putaway obligations to the deadline heap.

        The heap is rebuilt only when the observed state object changes (restore or a
        correction replay), otherwise new obligations are appended by insertion order.
        """
        if self._deadline_state is not state:
            self._deadline_heap = [
                (obligation.deadline, str(obligation.obligation_id), obligation.obligation_id)
                for obligation in state.obligations.values()
                if obligation.kind is ObligationKind.PUTAWAY
                and obligation.status is ObligationStatus.OPEN
            ]
            heapq.heapify(self._deadline_heap)
            self._deadline_state = state
            self._deadline_synced = len(state.obligations)
            return
        total = len(state.obligations)
        if total < self._deadline_synced:
            self._deadline_synced = total
            return
        if total == self._deadline_synced:
            return
        for obligation_id in itertools.islice(state.obligations, self._deadline_synced, None):
            obligation = state.obligations[obligation_id]
            if (
                obligation.kind is ObligationKind.PUTAWAY
                and obligation.status is ObligationStatus.OPEN
            ):
                heapq.heappush(
                    self._deadline_heap,
                    (obligation.deadline, str(obligation.obligation_id), obligation.obligation_id),
                )
        self._deadline_synced = total

    def _check_alarms_and_cases(self, tick: TickEvent) -> None:
        if self._case_service is None:
            return
        state = self._state if self._canonical_order else self._live.state
        self._sync_deadline_heap(state)
        blocked: list[tuple[datetime, str, UUID]] = []
        while self._deadline_heap and self._deadline_heap[0][0] <= tick.occurred_at:
            deadline, obligation_key, obligation_id = heapq.heappop(self._deadline_heap)
            obligation = state.obligations.get(obligation_id)
            if (
                obligation is None
                or obligation.kind is not ObligationKind.PUTAWAY
                or obligation.status is not ObligationStatus.OPEN
                or obligation.deadline != deadline
            ):
                continue
            source = state.sources.get(obligation.source_id)
            if source is None or source.status is SourceStatus.DATA_GAP:
                # Keep the obligation due; a later tick after recovery must still alarm.
                blocked.append((deadline, obligation_key, obligation_id))
                continue
            alarm_id = alarm_id_for(
                self._run_id, obligation.obligation_id, EvidenceReason.PHANTOM_RECEIPT.value
            )
            if alarm_id in self._raised:
                continue
            alarm = Alarm(
                alarm_id=alarm_id,
                run_id=self._run_id,
                gtin=obligation.gtin,
                location_key=obligation.location_id,
                archetype_family=ArchetypeFamily.PHANTOM_RECEIPT,
                reason_code=EvidenceReason.PHANTOM_RECEIPT,
                obligation_id=obligation.obligation_id,
                opened_at=obligation.opened_at,
                deadline=obligation.deadline,
                fired_at=tick.occurred_at,
                fired_by_event_id=tick.event_id,
                state_revision=state.state_revision,
            )
            self._case_service.handle(alarm, state)
            self._raised.add(alarm_id)
        for entry in blocked:
            heapq.heappush(self._deadline_heap, entry)

    def _maybe_promote(self, at: datetime) -> None:
        if self._case_service is None:
            return
        for case in self._case_service.list_cases(self._run_id):
            if not case.provisional_basis or case.status == "SUPERSEDED":
                continue
            evidence = self._case_service.initial_evidence(case.case_id)
            if evidence is None:
                continue
            obligation = self._state.obligations.get(evidence.obligation_id)
            if obligation is None:
                continue
            source = self._state.sources.get(obligation.source_id)
            if (
                obligation.status is ObligationStatus.OPEN
                and obligation.is_overdue(at)
                and (source is None or source.status is not SourceStatus.DATA_GAP)
            ):
                self._case_service.promote(case, self._state, at=at)

    # -- feature windows ----------------------------------------------------------
    def replay_canonical_hash(self) -> str:
        """Hash a full deterministic replay of the effective canonical stream."""
        watermark = self.global_watermark()
        projection = TwinProjectionV2(
            self._run_id,
            policy=self._policy,
            state=TwinStateV2(run_id=self._run_id),
        )
        for record in self._effective_records(until=watermark):
            projection.apply(record.event)
        return state_hash(projection.state.canonical_dict()).hex()

    def available_at(self, at: datetime, *, gtin: str, location_id: str, lot_id: str) -> Decimal:
        """Reconstruct available stock from canonical events at the requested event time."""
        projection = TwinProjectionV2(
            self._run_id,
            policy=self._policy,
            state=TwinStateV2(run_id=self._run_id),
        )
        for record in self._effective_records(until=ensure_utc(at)):
            projection.apply(record.event)
        key = StockKey(self._run_id, gtin, location_id, lot_id)
        balance = projection.state.balances.get(key)
        return balance.available if balance is not None else ZERO

    def build_feature_windows(self) -> tuple[FeatureWindow, ...]:
        watermark = self._state.global_watermark
        if watermark is None:
            return ()
        rows = self._effective_records(until=watermark)
        buckets: dict[tuple[str, datetime], dict[str, Any]] = {}
        for record in rows:
            event = record.event
            if event.type in {
                EventType.TICK,
                EventType.SOURCE_HEARTBEAT,
                EventType.APPROVAL,
                EventType.REJECTION,
                EventType.OUTCOME,
            }:
                continue
            gtin = getattr(event, "gtin", None)
            location = (
                getattr(event, "location", None)
                or getattr(event, "to_location", None)
                or getattr(event, "from_location", None)
            )
            if not gtin or not location:
                continue
            start = event.occurred_at.replace(minute=0, second=0, microsecond=0)
            key = (f"{gtin}|{location}", start)
            row = buckets.setdefault(
                key,
                {
                    "counts": {},
                    "qty_in": Decimal("0.000"),
                    "qty_out": Decimal("0.000"),
                    "allocation_qty": Decimal("0.000"),
                    "last_key": CanonicalKey.from_event(event).as_string(),
                },
            )
            row["counts"][event.type.value] = row["counts"].get(event.type.value, 0) + 1
            if isinstance(event, (AllocateEvent, DeallocateEvent)):
                row["allocation_qty"] += event.qty
            elif isinstance(event, (PickEvent,)):
                row["qty_out"] += event.qty
            elif hasattr(event, "to_location"):
                row["qty_in"] += getattr(event, "qty", Decimal("0.000"))
            elif isinstance(event, (MoveEvent, PutawayEvent)):
                row["qty_out"] += event.qty
            if CanonicalKey.from_event(event).as_string() > str(row["last_key"]):
                row["last_key"] = CanonicalKey.from_event(event).as_string()
        built: list[FeatureWindow] = []
        for (entity, start), payload in sorted(buckets.items(), key=lambda item: item[0]):
            end = start + timedelta(hours=1)
            if end > watermark:
                continue
            identity = f"{self._run_id}|{entity}|hourly|{format_utc(start)}|{format_utc(end)}"
            existing_versions = [
                window.feature_version
                for window in self._state.feature_windows.values()
                if window.entity_key == entity
                and window.window_type == "hourly"
                and window.window_start == start
                and window.window_end == end
            ]
            if existing_versions and entity not in self._force_window_entities:
                self._feature_versions[identity] = max(existing_versions)
                continue
            version = (max(existing_versions) + 1) if existing_versions else 1
            confidence = next(
                (
                    row.value
                    for key, row in self._state.confidence.items()
                    if f"{key.gtin}|{key.location_id}" == entity
                ),
                Decimal("1.000000"),
            )
            features: dict[str, int | str] = {
                **{f"count.{name}": int(value) for name, value in payload["counts"].items()},
                "qty_in": _dec(payload["qty_in"]),
                "qty_out": _dec(payload["qty_out"]),
                "allocation_qty": _dec(payload["allocation_qty"]),
                "graph_degree": sum(
                    1
                    for edge in self._state.graph_edges.values()
                    if edge.gtin == entity.split("|")[0]
                ),
                "confidence": f"{confidence:.6f}",
            }
            window = FeatureWindow(
                feature_window_id=feature_window_id_for(
                    self._run_id, entity, "hourly", start, end, version
                ),
                run_id=self._run_id,
                entity_key=entity,
                window_type="hourly",
                window_start=start,
                window_end=end,
                feature_version=version,
                state_revision=self._state.state_revision,
                features=features,
                canonical_key=str(payload["last_key"]),
            )
            existing = self._state.feature_windows.get(window.feature_window_id)
            if existing is None:
                self._state.feature_windows[window.feature_window_id] = window
            built.append(window)
        self._feature_versions.update(
            {
                f"{window.run_id}|{window.entity_key}|{window.window_type}|"
                f"{format_utc(window.window_start)}|"
                f"{format_utc(window.window_end)}": window.feature_version
                for window in built
            }
        )
        self._force_window_entities.clear()
        return tuple(built)

    def apply_correction_hooks(self) -> None:
        """Promote or supersede cases after a correction has rebuilt canonical state."""
        if self._case_service is None:
            return
        correction = self.corrections[-1] if self.corrections else None
        for case in self._case_service.list_cases(self._run_id):
            if (
                correction is not None
                and correction.reconciliation_required
                and not case.reconciliation_required
            ):
                case = self._case_service.mark_reconciliation(case)
            if case.status == "SUPERSEDED":
                continue
            evidence = self._case_service.initial_evidence(case.case_id)
            if evidence is None:
                continue
            obligation = self._state.obligations.get(evidence.obligation_id)
            source = (
                self._state.sources.get(obligation.source_id) if obligation is not None else None
            )
            if obligation is None or obligation.status in {
                ObligationStatus.CLOSED,
                ObligationStatus.CANCELLED,
            }:
                correction_id = (
                    self.corrections[-1].correction_id if self.corrections else UUID(int=0)
                )
                if case.provisional_basis:
                    self._case_service.supersede(
                        case,
                        self._state,
                        correction_id=correction_id,
                        at=obligation.closed_at
                        if obligation and obligation.closed_at
                        else (self._state.global_watermark or evidence.observed_at),
                    )
            elif (
                case.provisional_basis
                and obligation.is_overdue(evidence.observed_at)
                and source is not None
                and source.status is not SourceStatus.DATA_GAP
            ):
                self._case_service.promote(
                    case, self._state, at=self._state.global_watermark or evidence.observed_at
                )


__all__ = ["EventTimeEngine", "correction_id_for"]

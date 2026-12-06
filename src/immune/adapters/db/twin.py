"""PostgreSQL Phase 2 runtime store: normalized twin, corrections, windows and recovery."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text

from immune.application.canonical import canonical_json, state_hash, to_jsonable
from immune.application.ports import CorrectionRecord, RunMetrics
from immune.domain.twin_v2 import FeatureWindow, TwinStateV2


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.astimezone(UTC)


class PostgresTwinRuntimeRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save_run(
        self,
        *,
        run_id: str,
        consumer_id: str,
        last_offset: int,
        state: Mapping[str, Any],
        state_hash: bytes,
        canonical_key: str,
        watermarks: Mapping[str, Any],
        corrections: Sequence[CorrectionRecord],
        feature_windows: Sequence[FeatureWindow],
        metrics: RunMetrics,
    ) -> None:
        if len(state_hash) != 32:
            raise ValueError("state_hash must be 32 bytes")
        twin = TwinStateV2.from_full_dict(dict(state))
        payload = json.dumps(to_jsonable(dict(state)), sort_keys=True, separators=(",", ":"))
        with self._engine.begin() as connection:
            connection.execute(
                text("INSERT INTO ingestion.run (run_id) VALUES (:run_id) ON CONFLICT DO NOTHING"),
                {"run_id": run_id},
            )
            connection.execute(
                text(
                    """
                    INSERT INTO twin.run_state (
                        run_id, state_revision, live_revision, state_hash_version,
                        last_canonical_key, global_watermark, tick_index, updated_at
                    ) VALUES (
                        :run_id, :state_revision, :live_revision, :state_hash_version,
                        :canonical_key, CAST(:watermark AS timestamptz), :tick_index, now()
                    )
                    ON CONFLICT (run_id) DO UPDATE SET
                        state_revision = EXCLUDED.state_revision,
                        live_revision = EXCLUDED.live_revision,
                        state_hash_version = EXCLUDED.state_hash_version,
                        last_canonical_key = EXCLUDED.last_canonical_key,
                        global_watermark = EXCLUDED.global_watermark,
                        tick_index = EXCLUDED.tick_index,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": run_id,
                    "state_revision": twin.state_revision,
                    "live_revision": twin.live_revision,
                    "state_hash_version": twin.state_hash_version,
                    "canonical_key": canonical_key or None,
                    "watermark": twin.global_watermark,
                    "tick_index": twin.tick_index,
                },
            )
            self._write_balances(connection, twin)
            self._write_serials(connection, twin)
            self._write_allocations(connection, twin)
            self._write_lots(connection, twin)
            self._write_locations(connection, twin)
            self._write_skus(connection, twin)
            self._write_tasks(connection, twin)
            self._write_obligations(connection, twin)
            self._write_confidence(connection, twin)
            self._write_edges(connection, twin)
            self._write_sources(connection, twin)
            self._write_sources_gaps(connection, twin)
            self._write_windows(connection, feature_windows)
            self._write_corrections(connection, run_id, corrections)
            self._write_snapshot(connection, run_id, twin, state_hash, canonical_key, last_offset)
            self._write_cursor(connection, consumer_id, run_id, last_offset)
            self._write_metrics(connection, metrics)
            connection.execute(
                text(
                    """
                    INSERT INTO twin.aggregate_state (
                        run_id, aggregate_type, aggregate_key, version, state,
                        state_hash, last_event_offset, updated_at
                    ) VALUES (
                        :run_id, 'phase2_twin', :run_id, :version, CAST(:state AS jsonb),
                        :state_hash, :last_offset, now()
                    )
                    ON CONFLICT (run_id, aggregate_type, aggregate_key) DO UPDATE SET
                        version = EXCLUDED.version,
                        state = EXCLUDED.state,
                        state_hash = EXCLUDED.state_hash,
                        last_event_offset = EXCLUDED.last_event_offset,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": run_id,
                    "version": twin.state_revision,
                    "state": payload,
                    "state_hash": state_hash,
                    "last_offset": last_offset,
                },
            )
            # Emitted inside the transaction: listeners receive it only after commit. The
            # worker still keeps a safety poll because notifications can be lost.
            connection.execute(
                text("SELECT pg_notify('immune_phase2_events', :payload)"),
                {
                    "payload": json.dumps(
                        {"run_id": run_id, "offset": last_offset},
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                },
            )

    # -- normalized rows ----------------------------------------------------------
    def _write_balances(self, connection: Any, twin: TwinStateV2) -> None:
        for balance in twin.balances.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.stock_balance (
                        run_id, gtin, location_id, lot_id, status, on_hand, allocated,
                        version, updated_at
                    ) VALUES (
                        :run_id, :gtin, :location_id, :lot_id, :status, :on_hand,
                        :allocated, :version, now()
                    )
                    ON CONFLICT (run_id, gtin, location_id, lot_id, status) DO UPDATE SET
                        on_hand = EXCLUDED.on_hand,
                        allocated = EXCLUDED.allocated,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "gtin": balance.key.gtin,
                    "location_id": balance.key.location_id,
                    "lot_id": balance.key.lot_id,
                    "status": balance.key.status,
                    "on_hand": balance.on_hand,
                    "allocated": balance.allocated,
                    "version": balance.version,
                },
            )

    def _write_serials(self, connection: Any, twin: TwinStateV2) -> None:
        for serial in twin.serials.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.stock_serial (
                        run_id, serial, gtin, lot_id, location_id, status, version, updated_at
                    ) VALUES (
                        :run_id, :serial, :gtin, :lot_id, :location_id, :status, :version, now()
                    )
                    ON CONFLICT (run_id, serial) DO UPDATE SET
                        location_id = EXCLUDED.location_id,
                        status = EXCLUDED.status,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "serial": serial.serial,
                    "gtin": serial.gtin,
                    "lot_id": serial.lot_id,
                    "location_id": serial.location_id,
                    "status": serial.status.value,
                    "version": serial.version,
                },
            )

    def _write_allocations(self, connection: Any, twin: TwinStateV2) -> None:
        for allocation in twin.allocations.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.allocation (
                        run_id, order_id, line_id, gtin, lot_id, location_id, qty,
                        status, version, updated_at
                    ) VALUES (
                        :run_id, :order_id, :line_id, :gtin, :lot_id, :location_id, :qty,
                        :status, :version, now()
                    )
                    ON CONFLICT (run_id, order_id, line_id) DO UPDATE SET
                        qty = EXCLUDED.qty,
                        status = EXCLUDED.status,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "order_id": allocation.order_id,
                    "line_id": allocation.line_id,
                    "gtin": allocation.gtin,
                    "lot_id": allocation.lot_id,
                    "location_id": allocation.location_id,
                    "qty": allocation.qty,
                    "status": allocation.status.value,
                    "version": allocation.version,
                },
            )

    def _write_lots(self, connection: Any, twin: TwinStateV2) -> None:
        for lot in twin.lots.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.stock_lot (
                        run_id, lot_id, gtin, expiry, temperature_regime,
                        quarantine_status, version, updated_at
                    ) VALUES (
                        :run_id, :lot_id, :gtin, :expiry, :regime, :status, :version, now()
                    )
                    ON CONFLICT (run_id, lot_id) DO UPDATE SET
                        temperature_regime = EXCLUDED.temperature_regime,
                        quarantine_status = EXCLUDED.quarantine_status,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "lot_id": lot.lot_id,
                    "gtin": lot.gtin,
                    "expiry": lot.expiry,
                    "regime": lot.temperature_regime,
                    "status": lot.quarantine_status.value,
                    "version": lot.version,
                },
            )

    def _write_locations(self, connection: Any, twin: TwinStateV2) -> None:
        for location in twin.locations.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.location (
                        run_id, location_id, zone_id, parent_id, location_type,
                        criticality, frozen, version, updated_at
                    ) VALUES (
                        :run_id, :location_id, :zone_id, :parent_id, :location_type,
                        :criticality, :frozen, :version, now()
                    )
                    ON CONFLICT (run_id, location_id) DO UPDATE SET
                        frozen = EXCLUDED.frozen,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "location_id": location.location_id,
                    "zone_id": location.zone_id,
                    "parent_id": location.parent_id,
                    "location_type": location.location_type,
                    "criticality": location.criticality,
                    "frozen": location.frozen,
                    "version": location.version,
                },
            )

    def _write_skus(self, connection: Any, twin: TwinStateV2) -> None:
        for sku in twin.skus.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.sku (
                        run_id, gtin, family, abc_class, unit_cost_cents, version, updated_at
                    ) VALUES (
                        :run_id, :gtin, :family, :abc, :cost, :version, now()
                    )
                    ON CONFLICT (run_id, gtin) DO UPDATE SET
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "gtin": sku.gtin,
                    "family": sku.family,
                    "abc": sku.abc_class,
                    "cost": sku.unit_cost_cents,
                    "version": sku.version,
                },
            )

    def _write_tasks(self, connection: Any, twin: TwinStateV2) -> None:
        for task in twin.tasks.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.task_reference (
                        run_id, task_id, gtin, expected_qty, version, updated_at
                    ) VALUES (:run_id, :task_id, :gtin, :qty, :version, now())
                    ON CONFLICT (run_id, task_id) DO UPDATE SET
                        expected_qty = EXCLUDED.expected_qty,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "task_id": task.task_id,
                    "gtin": task.gtin,
                    "qty": task.expected_qty,
                    "version": task.version,
                },
            )

    def _write_obligations(self, connection: Any, twin: TwinStateV2) -> None:
        for obligation in twin.obligations.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.obligation (
                        obligation_id, run_id, kind, gtin, lot_id, location_id, qty,
                        remaining_qty, tolerance, source_id, opened_by_event_id, opened_at,
                        deadline, policy_version, status, closed_by_event_id, closed_at,
                        close_reason, version, updated_at
                    ) VALUES (
                        :id, :run_id, :kind, :gtin, :lot_id, :location_id, :qty,
                        :remaining, :tolerance, :source_id, :opened_by, :opened_at,
                        :deadline, :policy, :status, :closed_by, :closed_at,
                        :reason, :version, now()
                    )
                    ON CONFLICT (obligation_id) DO UPDATE SET
                        remaining_qty = EXCLUDED.remaining_qty,
                        status = EXCLUDED.status,
                        closed_by_event_id = EXCLUDED.closed_by_event_id,
                        closed_at = EXCLUDED.closed_at,
                        close_reason = EXCLUDED.close_reason,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "id": obligation.obligation_id,
                    "run_id": twin.run_id,
                    "kind": obligation.kind.value,
                    "gtin": obligation.gtin,
                    "lot_id": obligation.lot_id,
                    "location_id": obligation.location_id,
                    "qty": obligation.qty,
                    "remaining": obligation.remaining_qty,
                    "tolerance": obligation.tolerance,
                    "source_id": obligation.source_id,
                    "opened_by": obligation.opened_by_event_id,
                    "opened_at": obligation.opened_at,
                    "deadline": obligation.deadline,
                    "policy": obligation.policy_version,
                    "status": obligation.status.value,
                    "closed_by": obligation.closed_by_event_id,
                    "closed_at": obligation.closed_at,
                    "reason": obligation.close_reason,
                    "version": obligation.version,
                },
            )
            connection.execute(
                text(
                    """
                    INSERT INTO twin.obligation_event (
                        obligation_id, run_id, event_id, status, qty, reason_code, occurred_at
                    ) VALUES (
                        :id, :run_id, :event_id, 'open', :qty, NULL, :opened_at
                    )
                    ON CONFLICT (obligation_id, event_id, status) DO NOTHING
                    """
                ),
                {
                    "id": obligation.obligation_id,
                    "run_id": twin.run_id,
                    "event_id": obligation.opened_by_event_id,
                    "qty": obligation.qty,
                    "opened_at": obligation.opened_at,
                },
            )
            if obligation.status.value != "open":
                connection.execute(
                    text(
                        """
                        INSERT INTO twin.obligation_event (
                            obligation_id, run_id, event_id, status, qty, reason_code, occurred_at
                        ) VALUES (
                            :id, :run_id, :event_id, :status, :qty, :reason, :closed_at
                        )
                        ON CONFLICT (obligation_id, event_id, status) DO NOTHING
                        """
                    ),
                    {
                        "id": obligation.obligation_id,
                        "run_id": twin.run_id,
                        "event_id": obligation.closed_by_event_id or obligation.opened_by_event_id,
                        "status": obligation.status.value,
                        "qty": obligation.remaining_qty,
                        "reason": obligation.close_reason,
                        "closed_at": obligation.closed_at,
                    },
                )

    def _write_confidence(self, connection: Any, twin: TwinStateV2) -> None:
        for confidence in twin.confidence.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.confidence (
                        run_id, gtin, location_id, lot_id, status, coverage, staleness,
                        integrity, value, feature_version, version, updated_at
                    ) VALUES (
                        :run_id, :gtin, :location_id, :lot_id, :status, :coverage,
                        :staleness, :integrity, :value, :feature_version, 0, now()
                    )
                    ON CONFLICT (run_id, gtin, location_id, lot_id, status) DO UPDATE SET
                        coverage = EXCLUDED.coverage,
                        staleness = EXCLUDED.staleness,
                        integrity = EXCLUDED.integrity,
                        value = EXCLUDED.value,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "gtin": confidence.key.gtin,
                    "location_id": confidence.key.location_id,
                    "lot_id": confidence.key.lot_id,
                    "status": confidence.key.status,
                    "coverage": confidence.coverage,
                    "staleness": confidence.staleness,
                    "integrity": confidence.integrity,
                    "value": confidence.value,
                    "feature_version": confidence.feature_version,
                },
            )

    def _write_edges(self, connection: Any, twin: TwinStateV2) -> None:
        for edge in twin.graph_edges.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.graph_edge (
                        run_id, gtin, from_location, to_location, count, first_seen,
                        last_seen, version, updated_at
                    ) VALUES (
                        :run_id, :gtin, :from_location, :to_location, :count,
                        :first_seen, :last_seen, :version, now()
                    )
                    ON CONFLICT (run_id, gtin, from_location, to_location) DO UPDATE SET
                        count = EXCLUDED.count,
                        last_seen = EXCLUDED.last_seen,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "gtin": edge.gtin,
                    "from_location": edge.from_location,
                    "to_location": edge.to_location,
                    "count": edge.count,
                    "first_seen": edge.first_seen,
                    "last_seen": edge.last_seen,
                    "version": edge.version,
                },
            )

    def _write_sources(self, connection: Any, twin: TwinStateV2) -> None:
        for source in twin.sources.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.source_registry (
                        run_id, source_id, source_class, allowed_lateness_seconds,
                        max_idle_seconds, heartbeat_seconds, policy_version
                    ) VALUES (
                        :run_id, :source_id, :source_class, :lateness, :idle, :heartbeat,
                        'sources.v1'
                    )
                    ON CONFLICT (run_id, source_id) DO UPDATE SET
                        policy_version = EXCLUDED.policy_version
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "source_id": source.source_id,
                    "source_class": source.source_class.value,
                    "lateness": int(source.allowed_lateness.total_seconds()),
                    "idle": int(source.max_idle.total_seconds()),
                    "heartbeat": int(source.heartbeat.total_seconds()),
                },
            )
            connection.execute(
                text(
                    """
                    INSERT INTO twin.source_health (
                        run_id, source_id, status, last_seen, max_occurred_at,
                        source_watermark, event_count, version, updated_at
                    ) VALUES (
                        :run_id, :source_id, :status, :last_seen, :max_occurred,
                        :watermark, :events, :version, now()
                    )
                    ON CONFLICT (run_id, source_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        last_seen = EXCLUDED.last_seen,
                        max_occurred_at = EXCLUDED.max_occurred_at,
                        source_watermark = EXCLUDED.source_watermark,
                        event_count = EXCLUDED.event_count,
                        version = EXCLUDED.version,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "source_id": source.source_id,
                    "status": source.status.value,
                    "last_seen": source.last_seen,
                    "max_occurred": source.max_occurred_at,
                    "watermark": source.source_watermark,
                    "events": source.event_count,
                    "version": source.version,
                },
            )

    def _write_sources_gaps(self, connection: Any, twin: TwinStateV2) -> None:
        for gap in twin.gaps.values():
            connection.execute(
                text(
                    """
                    INSERT INTO twin.source_gap (
                        run_id, gap_id, source_id, opened_at, last_seen, reason_code, closed_at
                    ) VALUES (
                        :run_id, :gap_id, :source_id, :opened_at, :last_seen,
                        :reason, :closed_at
                    )
                    ON CONFLICT (run_id, gap_id) DO UPDATE SET
                        closed_at = EXCLUDED.closed_at
                    """
                ),
                {
                    "run_id": twin.run_id,
                    "gap_id": gap.gap_id,
                    "source_id": gap.source_id,
                    "opened_at": gap.opened_at,
                    "last_seen": gap.last_seen,
                    "reason": gap.reason_code,
                    "closed_at": gap.closed_at,
                },
            )

    def _write_windows(self, connection: Any, windows: Sequence[FeatureWindow]) -> None:
        for window in windows:
            connection.execute(
                text(
                    """
                    INSERT INTO twin.feature_window (
                        run_id, feature_window_id, entity_key, window_type, window_start,
                        window_end, feature_version, state_revision, features, feature_hash,
                        canonical_key
                    ) VALUES (
                        :run_id, :id, :entity, :window_type, :start, :end, :version,
                        :revision, CAST(:features AS jsonb), :hash, :canonical_key
                    )
                    ON CONFLICT (run_id, feature_window_id) DO NOTHING
                    """
                ),
                {
                    "run_id": window.run_id,
                    "id": window.feature_window_id,
                    "entity": window.entity_key,
                    "window_type": window.window_type,
                    "start": window.window_start,
                    "end": window.window_end,
                    "version": window.feature_version,
                    "revision": window.state_revision,
                    "features": json.dumps(window.features, sort_keys=True),
                    "hash": state_hash(window.canonical_dict()),
                    "canonical_key": window.canonical_key,
                },
            )

    def _write_corrections(
        self, connection: Any, run_id: str, corrections: Sequence[CorrectionRecord]
    ) -> None:
        for correction in corrections:
            connection.execute(
                text(
                    """
                    INSERT INTO twin.correction (
                        correction_id, run_id, trigger_event_id, superseded_event_id, reason,
                        replay_from_key, replay_to_key, old_state_hash, new_state_hash,
                        diff_hash, replay_length, bound_exceeded, plan_revision_required,
                        reconciliation_required, occurred_at
                    ) VALUES (
                        :id, :run_id, :trigger, :superseded, :reason, :from_key, :to_key,
                        :old_hash, :new_hash, :diff_hash, :length, :bound, :plan, :recon,
                        :occurred_at
                    )
                    ON CONFLICT (correction_id) DO NOTHING
                    """
                ),
                {
                    "id": correction.correction_id,
                    "run_id": run_id,
                    "trigger": correction.trigger_event_id,
                    "superseded": correction.superseded_event_id,
                    "reason": correction.reason,
                    "from_key": correction.replay_from_key,
                    "to_key": correction.replay_to_key,
                    "old_hash": bytes.fromhex(correction.old_state_hash),
                    "new_hash": bytes.fromhex(correction.new_state_hash),
                    "diff_hash": bytes.fromhex(correction.diff_hash),
                    "length": correction.replay_length,
                    "bound": correction.bound_exceeded,
                    "plan": correction.plan_revision_required,
                    "recon": correction.reconciliation_required,
                    "occurred_at": correction.occurred_at,
                },
            )

    def _write_snapshot(
        self,
        connection: Any,
        run_id: str,
        twin: TwinStateV2,
        state_hash_value: bytes,
        canonical_key: str,
        last_offset: int,
    ) -> None:
        connection.execute(
            text(
                """
                INSERT INTO ingestion.state_snapshot (
                    run_id, aggregate_type, aggregate_key, aggregate_version,
                    last_event_offset, state_bytes, state_hash, state_hash_version,
                    last_canonical_key, canonical_occurred_at
                ) VALUES (
                    :run_id, 'phase2_twin', :run_id, :version, :offset, :state,
                    :hash, :hash_version, :canonical_key, :canonical_at
                )
                ON CONFLICT (run_id, aggregate_type, aggregate_key, aggregate_version)
                DO NOTHING
                """
            ),
            {
                "run_id": run_id,
                "version": last_offset,
                "offset": last_offset,
                "state": canonical_json(twin.full_dict()),
                "hash": state_hash_value,
                "hash_version": twin.state_hash_version,
                "canonical_key": canonical_key or None,
                "canonical_at": twin.global_watermark,
            },
        )

    def _write_cursor(
        self, connection: Any, consumer_id: str, run_id: str, last_offset: int
    ) -> None:
        connection.execute(
            text(
                """
                INSERT INTO ops.worker_cursor (consumer_id, run_id, last_offset, updated_at)
                VALUES (:consumer_id, :run_id, :offset, now())
                ON CONFLICT (consumer_id, run_id) DO UPDATE SET
                    last_offset = GREATEST(ops.worker_cursor.last_offset, EXCLUDED.last_offset),
                    updated_at = now()
                """
            ),
            {"consumer_id": consumer_id, "run_id": run_id, "offset": last_offset},
        )

    def _write_metrics(self, connection: Any, metrics: RunMetrics) -> None:
        connection.execute(
            text(
                """
                INSERT INTO ops.run_metrics (
                    run_id, events_processed, processing_latency_p95_ms, cases_open,
                    cases_closed, events_live_updated, finalization_lag_p50_ms,
                    finalization_lag_p95_ms, watermark_age_seconds, correction_count,
                    replay_length, snapshot_age_seconds, notify_fallbacks, open_gaps,
                    dead_letter_depth, state_revision, state_hash_version, updated_at
                ) VALUES (
                    :run_id, :events_processed, :p95, :open, :closed, :live,
                    :lag50, :lag95, :watermark_age, :corrections, :replay, :snapshot_age,
                    :fallbacks, :gaps, :dlq, :revision, :hash_version, now()
                )
                ON CONFLICT (run_id) DO UPDATE SET
                    events_processed = EXCLUDED.events_processed,
                    processing_latency_p95_ms = EXCLUDED.processing_latency_p95_ms,
                    cases_open = EXCLUDED.cases_open,
                    cases_closed = EXCLUDED.cases_closed,
                    events_live_updated = EXCLUDED.events_live_updated,
                    finalization_lag_p50_ms = EXCLUDED.finalization_lag_p50_ms,
                    finalization_lag_p95_ms = EXCLUDED.finalization_lag_p95_ms,
                    watermark_age_seconds = EXCLUDED.watermark_age_seconds,
                    correction_count = EXCLUDED.correction_count,
                    replay_length = EXCLUDED.replay_length,
                    snapshot_age_seconds = EXCLUDED.snapshot_age_seconds,
                    notify_fallbacks = EXCLUDED.notify_fallbacks,
                    open_gaps = EXCLUDED.open_gaps,
                    dead_letter_depth = EXCLUDED.dead_letter_depth,
                    state_revision = EXCLUDED.state_revision,
                    state_hash_version = EXCLUDED.state_hash_version,
                    updated_at = now()
                """
            ),
            {
                "run_id": metrics.run_id,
                "events_processed": metrics.events_processed,
                "p95": metrics.processing_latency_p95_ms,
                "open": metrics.cases_open,
                "closed": metrics.cases_closed,
                "live": metrics.events_live_updated,
                "lag50": metrics.finalization_lag_p50_ms,
                "lag95": metrics.finalization_lag_p95_ms,
                "watermark_age": metrics.watermark_age_seconds,
                "corrections": metrics.correction_count,
                "replay": metrics.replay_length,
                "snapshot_age": metrics.snapshot_age_seconds,
                "fallbacks": metrics.notify_fallbacks,
                "gaps": metrics.open_gaps,
                "dlq": metrics.dead_letter_depth,
                "revision": metrics.state_revision,
                "hash_version": metrics.state_hash_version,
            },
        )

    # -- reads --------------------------------------------------------------------
    def load_run(self, run_id: str) -> Mapping[str, Any] | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT state FROM twin.aggregate_state
                        WHERE run_id = :run_id
                          AND aggregate_type = 'phase2_twin'
                          AND aggregate_key = :run_id
                        """
                    ),
                    {"run_id": run_id},
                )
                .mappings()
                .first()
            )
        return dict(row["state"]) if row is not None else None

    def load_run_metrics(self, run_id: str) -> RunMetrics | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text("SELECT * FROM ops.run_metrics WHERE run_id = :run_id"),
                    {"run_id": run_id},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return RunMetrics(
            run_id=str(row["run_id"]),
            events_processed=int(row["events_processed"]),
            processing_latency_p95_ms=float(row["processing_latency_p95_ms"]),
            cases_open=int(row["cases_open"]),
            cases_closed=int(row["cases_closed"]),
            events_live_updated=int(row.get("events_live_updated", 0)),
            finalization_lag_p50_ms=float(row.get("finalization_lag_p50_ms", 0.0)),
            finalization_lag_p95_ms=float(row.get("finalization_lag_p95_ms", 0.0)),
            watermark_age_seconds=float(row.get("watermark_age_seconds", 0.0)),
            correction_count=int(row.get("correction_count", 0)),
            replay_length=int(row.get("replay_length", 0)),
            snapshot_age_seconds=float(row.get("snapshot_age_seconds", 0.0)),
            notify_fallbacks=int(row.get("notify_fallbacks", 0)),
            open_gaps=int(row.get("open_gaps", 0)),
            dead_letter_depth=int(row.get("dead_letter_depth", 0)),
            state_revision=int(row.get("state_revision", 0)),
            state_hash_version=str(row.get("state_hash_version", "twin.v2")),
        )

    def list_corrections(
        self, run_id: str, *, after: int = 0, limit: int = 100
    ) -> Sequence[CorrectionRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM twin.correction
                        WHERE run_id = :run_id
                        ORDER BY occurred_at, correction_id
                        OFFSET :after LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "after": after, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(
            CorrectionRecord(
                correction_id=UUID(str(row["correction_id"])),
                run_id=str(row["run_id"]),
                trigger_event_id=UUID(str(row["trigger_event_id"])),
                superseded_event_id=(
                    UUID(str(row["superseded_event_id"])) if row["superseded_event_id"] else None
                ),
                reason=str(row["reason"]),
                replay_from_key=str(row["replay_from_key"]),
                replay_to_key=str(row["replay_to_key"]),
                old_state_hash=bytes(row["old_state_hash"]).hex(),
                new_state_hash=bytes(row["new_state_hash"]).hex(),
                diff_hash=bytes(row["diff_hash"]).hex(),
                replay_length=int(row["replay_length"]),
                bound_exceeded=bool(row["bound_exceeded"]),
                plan_revision_required=bool(row["plan_revision_required"]),
                reconciliation_required=bool(row["reconciliation_required"]),
                occurred_at=row["occurred_at"].astimezone(UTC),
            )
            for row in rows
        )

    def list_feature_windows(
        self, run_id: str, *, after: int = 0, limit: int = 1000
    ) -> Sequence[FeatureWindow]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM twin.feature_window
                        WHERE run_id = :run_id
                        ORDER BY window_end, feature_window_id
                        OFFSET :after LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "after": after, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(
            FeatureWindow(
                feature_window_id=UUID(str(row["feature_window_id"])),
                run_id=str(row["run_id"]),
                entity_key=str(row["entity_key"]),
                window_type=str(row["window_type"]),
                window_start=row["window_start"].astimezone(UTC),
                window_end=row["window_end"].astimezone(UTC),
                feature_version=int(row["feature_version"]),
                state_revision=int(row["state_revision"]),
                features=dict(row["features"]),
                canonical_key=str(row["canonical_key"]),
            )
            for row in rows
        )

    def save_dead_letter(
        self, *, run_id: str, event_offset: int, reason_code: str, payload_sha256: bytes
    ) -> None:
        if len(payload_sha256) != 32:
            raise ValueError("payload_sha256 must be 32 bytes")
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO ops.dead_letter (
                        run_id, event_offset, reason_code, payload_sha256
                    ) VALUES (:run_id, :offset, :reason, :hash)
                    """
                ),
                {
                    "run_id": run_id,
                    "offset": event_offset,
                    "reason": reason_code,
                    "hash": payload_sha256,
                },
            )

    def dead_letter_depth(self, run_id: str) -> int:
        with self._engine.connect() as connection:
            value: int = connection.execute(
                text(
                    """
                    SELECT count(*) FROM ops.dead_letter
                    WHERE run_id = :run_id AND resolved_at IS NULL
                    """
                ),
                {"run_id": run_id},
            ).scalar_one()
        return int(value)

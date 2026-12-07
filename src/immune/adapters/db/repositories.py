"""PostgreSQL persistence for the Phase 1 vertical slice.

Cases and evidence live in ``triage``; twin snapshots, cursors and run metrics live in
``twin`` and ``ops``. Evidence and shadow actions are append-only: the database triggers
reject update and delete even if an adapter has a bug.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from immune.application.canonical import state_hash, to_jsonable
from immune.application.ports import (
    CaseRecord,
    Cursor,
    RunMetrics,
    StateSnapshot,
    StoredState,
)
from immune.domain.cases import EvidenceCard, ShadowAction
from immune.domain.errors import (
    AggregateVersionConflict,
    CaseKeyConflict,
    CaseNotFound,
    EvidenceConflict,
)

_OPEN_STATUSES = ("OPEN", "TRIAGED", "AWAITING_APPROVAL", "ACTIONED")


def _run_id_for(aggregate_key: str) -> str:
    return aggregate_key.split("|", 1)[0]


def _as_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _case_from_row(row: Mapping[Any, Any]) -> CaseRecord:
    return CaseRecord(
        case_id=UUID(str(row["case_id"])),
        run_id=str(row["run_id"]),
        case_key=str(row["case_key"]),
        status=str(row["status"]),
        version=int(row["version"]),
        primary_archetype=row["primary_archetype"],
        resolved_location_id=row["resolved_location_id"],
        parent_case_id=(
            UUID(str(row["parent_case_id"])) if row["parent_case_id"] is not None else None
        ),
        provisional_basis=bool(row["provisional_basis"]),
        metadata=dict(row["metadata"] or {}),
        created_at=_as_utc(row["created_at"]) if row["created_at"] else None,
        first_seen=_as_utc(row["first_seen"]) if row["first_seen"] else None,
        last_seen=_as_utc(row["last_seen"]) if row["last_seen"] else None,
        approval_ref=UUID(str(row["approval_ref"])) if row["approval_ref"] else None,
        approver_role=row["approver_role"],
        evidence_version=int(row["evidence_version"]),
        canonical_state_revision=(
            int(row["canonical_state_revision"])
            if row.get("canonical_state_revision") is not None
            else None
        ),
        finalized_at=_as_utc(row["finalized_at"]) if row.get("finalized_at") else None,
        superseded_by_correction_id=(
            UUID(str(row["superseded_by_correction_id"]))
            if row.get("superseded_by_correction_id")
            else None
        ),
        plan_revision_required=bool(row.get("plan_revision_required", False)),
        reconciliation_required=bool(row.get("reconciliation_required", False)),
        lot_id=row.get("lot_id"),
        zone_id=row.get("zone_id"),
        window_start=_as_utc(row["window_start"]) if row.get("window_start") else None,
        window_end=_as_utc(row["window_end"]) if row.get("window_end") else None,
        episode_count=int(row.get("episode_count", 1)),
        closed_at=_as_utc(row["closed_at"]) if row.get("closed_at") else None,
        close_reason=row.get("close_reason"),
        cooldown_until=(_as_utc(row["cooldown_until"]) if row.get("cooldown_until") else None),
        severity=(Decimal(str(row["severity"])) if row.get("severity") is not None else None),
        priority=(Decimal(str(row["priority"])) if row.get("priority") is not None else None),
        last_plan_id=(UUID(str(row["last_plan_id"])) if row.get("last_plan_id") else None),
        action=row.get("action"),
        execution_mode=row.get("execution_mode"),
        suppression_reason=row.get("suppression_reason"),
        suppression_expires_at=(
            _as_utc(row["suppression_expires_at"]) if row.get("suppression_expires_at") else None
        ),
        approval_due_at=(_as_utc(row["approval_due_at"]) if row.get("approval_due_at") else None),
    )


def _evidence_from_row(row: Mapping[Any, Any]) -> EvidenceCard:
    payload = dict(row["payload"] or {})
    if payload:
        return EvidenceCard.from_canonical_dict(payload)
    raise EvidenceConflict("evidence payload is missing", evidence_id=str(row["evidence_id"]))


def _shadow_from_row(row: Mapping[Any, Any]) -> ShadowAction:
    payload = dict(row["payload"] or {})
    if payload:
        return ShadowAction.from_canonical_dict(payload)
    raise EvidenceConflict(
        "shadow action payload is missing", shadow_action_id=str(row["shadow_action_id"])
    )


class PostgresStateRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def load(self, aggregate_type: str, aggregate_key: str) -> StoredState | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM twin.aggregate_state
                        WHERE run_id = :run_id
                          AND aggregate_type = :aggregate_type
                          AND aggregate_key = :aggregate_key
                        """
                    ),
                    {
                        "run_id": _run_id_for(aggregate_key),
                        "aggregate_type": aggregate_type,
                        "aggregate_key": aggregate_key,
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return StoredState(
            aggregate_type=str(row["aggregate_type"]),
            aggregate_key=str(row["aggregate_key"]),
            version=int(row["version"]),
            state=dict(row["state"] or {}),
            last_event_offset=int(row["last_event_offset"]),
        )

    def save(self, state: StoredState, *, expected_version: int) -> StoredState:
        if expected_version != 0:
            existing = self.load(state.aggregate_type, state.aggregate_key)
            if existing is None:
                raise AggregateVersionConflict(
                    "cannot update an aggregate that does not exist",
                    aggregate_type=state.aggregate_type,
                    aggregate_key=state.aggregate_key,
                    expected_version=expected_version,
                    actual_version=0,
                )
        payload = json.dumps(to_jsonable(dict(state.state)), sort_keys=True, separators=(",", ":"))
        with self._engine.begin() as connection:
            row = connection.execute(
                text(
                    """
                    INSERT INTO twin.aggregate_state (
                        run_id, aggregate_type, aggregate_key, version, state,
                        state_hash, last_event_offset, updated_at
                    ) VALUES (
                        :run_id, :aggregate_type, :aggregate_key, :version,
                        CAST(:state AS jsonb), :state_hash, :last_event_offset, now()
                    )
                    ON CONFLICT (run_id, aggregate_type, aggregate_key)
                    DO UPDATE SET
                        version = EXCLUDED.version,
                        state = EXCLUDED.state,
                        state_hash = EXCLUDED.state_hash,
                        last_event_offset = EXCLUDED.last_event_offset,
                        updated_at = now()
                    WHERE twin.aggregate_state.version = :expected_version
                    RETURNING version
                    """
                ),
                {
                    "run_id": _run_id_for(state.aggregate_key),
                    "aggregate_type": state.aggregate_type,
                    "aggregate_key": state.aggregate_key,
                    "version": expected_version + 1,
                    "state": payload,
                    "state_hash": state_hash(dict(state.state)),
                    "last_event_offset": state.last_event_offset or 0,
                    "expected_version": expected_version,
                },
            ).first()
            if row is None:
                current: int | None = connection.execute(
                    text(
                        """
                        SELECT version FROM twin.aggregate_state
                        WHERE run_id = :run_id
                          AND aggregate_type = :aggregate_type
                          AND aggregate_key = :aggregate_key
                        """
                    ),
                    {
                        "run_id": _run_id_for(state.aggregate_key),
                        "aggregate_type": state.aggregate_type,
                        "aggregate_key": state.aggregate_key,
                    },
                ).scalar_one_or_none()
                raise AggregateVersionConflict(
                    "aggregate version mismatch",
                    aggregate_type=state.aggregate_type,
                    aggregate_key=state.aggregate_key,
                    expected_version=expected_version,
                    actual_version=current,
                )
        return StoredState(
            aggregate_type=state.aggregate_type,
            aggregate_key=state.aggregate_key,
            version=expected_version + 1,
            state=dict(state.state),
            last_event_offset=state.last_event_offset,
        )

    def save_snapshot(self, snapshot: StateSnapshot) -> None:
        with self._engine.begin() as connection:
            self._write_snapshot(connection, snapshot)

    def _write_snapshot(self, connection: Any, snapshot: StateSnapshot) -> None:
        connection.execute(
            text(
                """
                INSERT INTO ingestion.state_snapshot (
                    run_id, aggregate_type, aggregate_key, aggregate_version,
                    last_event_offset, state_bytes, state_hash
                ) VALUES (
                    :run_id, :aggregate_type, :aggregate_key, :aggregate_version,
                    :last_event_offset, :state_bytes, :state_hash
                )
                ON CONFLICT (run_id, aggregate_type, aggregate_key, aggregate_version)
                DO NOTHING
                """
            ),
            {
                "run_id": _run_id_for(snapshot.aggregate_key),
                "aggregate_type": snapshot.aggregate_type,
                "aggregate_key": snapshot.aggregate_key,
                "aggregate_version": snapshot.version,
                "last_event_offset": snapshot.last_event_offset,
                "state_bytes": snapshot.state_bytes,
                "state_hash": snapshot.state_hash,
            },
        )

    def commit_batch(
        self,
        snapshot: StateSnapshot,
        *,
        consumer_id: str,
        run_id: str,
        last_offset: int,
    ) -> None:
        with self._engine.begin() as connection:
            self._write_snapshot(connection, snapshot)
            self._write_cursor(connection, consumer_id, run_id, last_offset)

    def load_snapshot(self, aggregate_type: str, aggregate_key: str) -> StateSnapshot | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM ingestion.state_snapshot
                        WHERE run_id = :run_id
                          AND aggregate_type = :aggregate_type
                          AND aggregate_key = :aggregate_key
                        ORDER BY last_event_offset DESC, snapshot_id DESC
                        LIMIT 1
                        """
                    ),
                    {
                        "run_id": _run_id_for(aggregate_key),
                        "aggregate_type": aggregate_type,
                        "aggregate_key": aggregate_key,
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return StateSnapshot(
            aggregate_type=str(row["aggregate_type"]),
            aggregate_key=str(row["aggregate_key"]),
            version=int(row["aggregate_version"]),
            last_event_offset=int(row["last_event_offset"]),
            state_bytes=bytes(row["state_bytes"]),
            state_hash=bytes(row["state_hash"]),
        )

    def load_cursor(self, consumer_id: str, run_id: str) -> int:
        with self._engine.connect() as connection:
            value = connection.execute(
                text(
                    """
                    SELECT last_offset FROM ops.worker_cursor
                    WHERE consumer_id = :consumer_id AND run_id = :run_id
                    """
                ),
                {"consumer_id": consumer_id, "run_id": run_id},
            ).scalar_one_or_none()
        return int(value or 0)

    def save_cursor(self, consumer_id: str, run_id: str, last_offset: int) -> None:
        with self._engine.begin() as connection:
            self._write_cursor(connection, consumer_id, run_id, last_offset)

    def _write_cursor(
        self, connection: Any, consumer_id: str, run_id: str, last_offset: int
    ) -> None:
        connection.execute(
            text(
                """
                INSERT INTO ops.worker_cursor (consumer_id, run_id, last_offset, updated_at)
                VALUES (:consumer_id, :run_id, :last_offset, now())
                ON CONFLICT (consumer_id, run_id)
                DO UPDATE SET
                    last_offset = GREATEST(ops.worker_cursor.last_offset, EXCLUDED.last_offset),
                    updated_at = now()
                """
            ),
            {
                "consumer_id": consumer_id,
                "run_id": run_id,
                "last_offset": last_offset,
            },
        )

    def save_run_metrics(self, metrics: RunMetrics) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO ops.run_metrics (
                        run_id, events_processed, processing_latency_p95_ms,
                        cases_open, cases_closed, updated_at
                    ) VALUES (
                        :run_id, :events_processed, :p95, :cases_open, :cases_closed, now()
                    )
                    ON CONFLICT (run_id) DO UPDATE SET
                        events_processed = EXCLUDED.events_processed,
                        processing_latency_p95_ms = EXCLUDED.processing_latency_p95_ms,
                        cases_open = EXCLUDED.cases_open,
                        cases_closed = EXCLUDED.cases_closed,
                        updated_at = now()
                    """
                ),
                {
                    "run_id": metrics.run_id,
                    "events_processed": metrics.events_processed,
                    "p95": metrics.processing_latency_p95_ms,
                    "cases_open": metrics.cases_open,
                    "cases_closed": metrics.cases_closed,
                },
            )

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


class PostgresCaseRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create(self, case: CaseRecord) -> CaseRecord:
        try:
            with self._engine.begin() as connection:
                row = (
                    connection.execute(
                        text(
                            """
                            INSERT INTO triage."case" (
                                case_id, run_id, case_key, status, version,
                                primary_archetype, resolved_location_id, parent_case_id,
                                provisional_basis, metadata, created_at, first_seen, last_seen,
                                evidence_version, approval_ref, approver_role,
                                canonical_state_revision, finalized_at,
                                superseded_by_correction_id, plan_revision_required,
                                reconciliation_required, lot_id, zone_id, window_start,
                                window_end, episode_count, closed_at, close_reason,
                                cooldown_until, severity, priority, last_plan_id, action,
                                execution_mode, suppression_reason, suppression_expires_at,
                                approval_due_at
                            ) VALUES (
                                :case_id, :run_id, :case_key, :status, 0,
                                :primary_archetype, :resolved_location_id, :parent_case_id,
                                :provisional_basis, CAST(:metadata AS jsonb),
                                COALESCE(CAST(:created_at AS timestamptz), now()),
                                CAST(:first_seen AS timestamptz),
                                CAST(:last_seen AS timestamptz),
                                :evidence_version, :approval_ref, :approver_role,
                                :canonical_state_revision, CAST(:finalized_at AS timestamptz),
                                :superseded_by_correction_id, :plan_revision_required,
                                :reconciliation_required, :lot_id, :zone_id,
                                CAST(:window_start AS timestamptz),
                                CAST(:window_end AS timestamptz), :episode_count,
                                CAST(:closed_at AS timestamptz), :close_reason,
                                CAST(:cooldown_until AS timestamptz), :severity, :priority,
                                :last_plan_id, :action, :execution_mode,
                                :suppression_reason,
                                CAST(:suppression_expires_at AS timestamptz),
                                CAST(:approval_due_at AS timestamptz)
                            )
                            RETURNING *
                            """
                        ),
                        {
                            "case_id": case.case_id,
                            "run_id": case.run_id,
                            "case_key": case.case_key,
                            "status": case.status,
                            "primary_archetype": case.primary_archetype,
                            "resolved_location_id": case.resolved_location_id,
                            "parent_case_id": case.parent_case_id,
                            "provisional_basis": case.provisional_basis,
                            "metadata": json.dumps(
                                to_jsonable(dict(case.metadata)), sort_keys=True
                            ),
                            "created_at": case.created_at,
                            "first_seen": case.first_seen,
                            "last_seen": case.last_seen,
                            "evidence_version": case.evidence_version,
                            "approval_ref": case.approval_ref,
                            "approver_role": case.approver_role,
                            "canonical_state_revision": case.canonical_state_revision,
                            "finalized_at": case.finalized_at,
                            "superseded_by_correction_id": case.superseded_by_correction_id,
                            "plan_revision_required": case.plan_revision_required,
                            "reconciliation_required": case.reconciliation_required,
                            "lot_id": case.lot_id,
                            "zone_id": case.zone_id,
                            "window_start": case.window_start,
                            "window_end": case.window_end,
                            "episode_count": case.episode_count,
                            "closed_at": case.closed_at,
                            "close_reason": case.close_reason,
                            "cooldown_until": case.cooldown_until,
                            "severity": case.severity,
                            "priority": case.priority,
                            "last_plan_id": case.last_plan_id,
                            "action": case.action,
                            "execution_mode": case.execution_mode,
                            "suppression_reason": case.suppression_reason,
                            "suppression_expires_at": case.suppression_expires_at,
                            "approval_due_at": case.approval_due_at,
                        },
                    )
                    .mappings()
                    .one()
                )
        except IntegrityError as exc:
            raise CaseKeyConflict(
                "a case already exists for this case key",
                run_id=case.run_id,
                case_key=case.case_key,
            ) from exc
        return _case_from_row(row)

    def get(self, case_id: UUID) -> CaseRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text('SELECT * FROM triage."case" WHERE case_id = :case_id'),
                    {"case_id": case_id},
                )
                .mappings()
                .first()
            )
        return _case_from_row(row) if row is not None else None

    def get_by_key(self, run_id: str, case_key: str) -> CaseRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage."case"
                        WHERE run_id = :run_id AND case_key = :case_key
                        ORDER BY
                            CASE WHEN status IN
                                ('OPEN','TRIAGED','AWAITING_APPROVAL','ACTIONED')
                            THEN 0 ELSE 1 END,
                            created_at DESC,
                            case_id DESC
                        LIMIT 1
                        """
                    ),
                    {"run_id": run_id, "case_key": case_key},
                )
                .mappings()
                .first()
            )
        return _case_from_row(row) if row is not None else None

    def update(self, case: CaseRecord, *, expected_version: int) -> CaseRecord:
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        UPDATE triage."case" SET
                            status = :status,
                            version = version + 1,
                            primary_archetype = :primary_archetype,
                            resolved_location_id = :resolved_location_id,
                            parent_case_id = :parent_case_id,
                            provisional_basis = :provisional_basis,
                            metadata = CAST(:metadata AS jsonb),
                            first_seen = CAST(:first_seen AS timestamptz),
                            last_seen = CAST(:last_seen AS timestamptz),
                            evidence_version = :evidence_version,
                            approval_ref = :approval_ref,
                            approver_role = :approver_role,
                            canonical_state_revision = :canonical_state_revision,
                            finalized_at = CAST(:finalized_at AS timestamptz),
                            superseded_by_correction_id = :superseded_by_correction_id,
                            plan_revision_required = :plan_revision_required,
                            reconciliation_required = :reconciliation_required,
                            lot_id = :lot_id,
                            zone_id = :zone_id,
                            window_start = CAST(:window_start AS timestamptz),
                            window_end = CAST(:window_end AS timestamptz),
                            episode_count = :episode_count,
                            closed_at = CAST(:closed_at AS timestamptz),
                            close_reason = :close_reason,
                            cooldown_until = CAST(:cooldown_until AS timestamptz),
                            severity = :severity,
                            priority = :priority,
                            last_plan_id = :last_plan_id,
                            action = :action,
                            execution_mode = :execution_mode,
                            suppression_reason = :suppression_reason,
                            suppression_expires_at = CAST(:suppression_expires_at AS timestamptz),
                            approval_due_at = CAST(:approval_due_at AS timestamptz),
                            updated_at = now()
                        WHERE case_id = :case_id AND version = :expected_version
                        RETURNING *
                        """
                    ),
                    {
                        "case_id": case.case_id,
                        "status": case.status,
                        "primary_archetype": case.primary_archetype,
                        "resolved_location_id": case.resolved_location_id,
                        "parent_case_id": case.parent_case_id,
                        "provisional_basis": case.provisional_basis,
                        "metadata": json.dumps(to_jsonable(dict(case.metadata)), sort_keys=True),
                        "first_seen": case.first_seen,
                        "last_seen": case.last_seen,
                        "evidence_version": case.evidence_version,
                        "approval_ref": case.approval_ref,
                        "approver_role": case.approver_role,
                        "canonical_state_revision": case.canonical_state_revision,
                        "finalized_at": case.finalized_at,
                        "superseded_by_correction_id": case.superseded_by_correction_id,
                        "plan_revision_required": case.plan_revision_required,
                        "reconciliation_required": case.reconciliation_required,
                        "lot_id": case.lot_id,
                        "zone_id": case.zone_id,
                        "window_start": case.window_start,
                        "window_end": case.window_end,
                        "episode_count": case.episode_count,
                        "closed_at": case.closed_at,
                        "close_reason": case.close_reason,
                        "cooldown_until": case.cooldown_until,
                        "severity": case.severity,
                        "priority": case.priority,
                        "last_plan_id": case.last_plan_id,
                        "action": case.action,
                        "execution_mode": case.execution_mode,
                        "suppression_reason": case.suppression_reason,
                        "suppression_expires_at": case.suppression_expires_at,
                        "approval_due_at": case.approval_due_at,
                        "expected_version": expected_version,
                    },
                )
                .mappings()
                .first()
            )
            if row is not None:
                return _case_from_row(row)
            current = connection.execute(
                text('SELECT version FROM triage."case" WHERE case_id = :case_id'),
                {"case_id": case.case_id},
            ).scalar_one_or_none()
            if current is None:
                raise CaseNotFound("case does not exist", case_id=str(case.case_id))
            raise AggregateVersionConflict(
                "case version mismatch",
                case_id=str(case.case_id),
                expected_version=expected_version,
                actual_version=int(current),
            )

    def list_open(self, run_id: str, *, limit: int = 100) -> Sequence[CaseRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage."case"
                        WHERE run_id = :run_id AND status = ANY(:statuses)
                        ORDER BY created_at, case_id
                        LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "statuses": list(_OPEN_STATUSES), "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(_case_from_row(row) for row in rows)

    def list_cases(
        self,
        run_id: str,
        *,
        status: str | None = None,
        archetype_family: str | None = None,
        after: Cursor | None = None,
        limit: int = 20,
    ) -> Sequence[CaseRecord]:
        clauses = ["run_id = :run_id"]
        params: dict[str, Any] = {"run_id": run_id, "limit": limit}
        if status is not None:
            clauses.append("status = :status")
            params["status"] = status
        if archetype_family is not None:
            clauses.append("primary_archetype = :archetype")
            params["archetype"] = archetype_family
        if after is not None:
            clauses.append("(created_at, case_id) > (:after_created, :after_id)")
            params["after_created"] = after.created_at
            params["after_id"] = after.case_id
        sql = (
            'SELECT * FROM triage."case" WHERE '
            + " AND ".join(clauses)
            + " ORDER BY created_at, case_id LIMIT :limit"
        )
        with self._engine.connect() as connection:
            rows = connection.execute(text(sql), params).mappings().all()
        return tuple(_case_from_row(row) for row in rows)

    def count(self, run_id: str, *, statuses: Sequence[str] | None = None) -> int:
        with self._engine.connect() as connection:
            if statuses is None:
                value: Any = connection.execute(
                    text('SELECT count(*) FROM triage."case" WHERE run_id = :run_id'),
                    {"run_id": run_id},
                ).scalar_one()
            else:
                value = connection.execute(
                    text(
                        """
                        SELECT count(*) FROM triage."case"
                        WHERE run_id = :run_id AND status = ANY(:statuses)
                        """
                    ),
                    {"run_id": run_id, "statuses": list(statuses)},
                ).scalar_one()
        return int(value)

    def append_evidence(self, evidence: EvidenceCard) -> EvidenceCard:
        canonical = (
            evidence.canonical_dict_v2()
            if evidence.state_hash_version == "twin.v2"
            else evidence.canonical_dict()
        )
        payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO triage.evidence_card (
                            evidence_id, run_id, case_id, version, reason_code,
                            state_revision, aggregate_version, state_hash, event_ids,
                            obligation_id, payload, created_at, state_basis,
                            state_hash_version, feature_window_ids,
                            canonical_state_revision, finalized_at
                        ) VALUES (
                            :evidence_id, :run_id, :case_id, :version, :reason_code,
                            :state_revision, :aggregate_version, :state_hash,
                            :event_ids, :obligation_id, CAST(:payload AS jsonb), :created_at,
                            :state_basis, :state_hash_version, :feature_window_ids,
                            :canonical_state_revision, :finalized_at
                        )
                        """
                    ),
                    {
                        "evidence_id": evidence.evidence_id,
                        "run_id": evidence.run_id,
                        "case_id": evidence.case_id,
                        "version": evidence.version,
                        "reason_code": evidence.reason_code.value,
                        "state_revision": evidence.state_revision,
                        "aggregate_version": evidence.aggregate_version,
                        "state_hash": bytes.fromhex(evidence.state_hash),
                        "event_ids": [event_id for event_id in evidence.event_ids],
                        "obligation_id": evidence.obligation_id,
                        "payload": payload,
                        "created_at": evidence.created_at,
                        "state_basis": evidence.state_basis,
                        "state_hash_version": evidence.state_hash_version,
                        "feature_window_ids": list(evidence.feature_window_ids),
                        "canonical_state_revision": evidence.canonical_state_revision,
                        "finalized_at": evidence.finalized_at,
                    },
                )
        except IntegrityError as exc:
            raise EvidenceConflict(
                "evidence version already exists",
                case_id=str(evidence.case_id),
                version=evidence.version,
            ) from exc
        return evidence

    def has_evidence(self, case_id: UUID, version: int) -> bool:
        with self._engine.connect() as connection:
            value = connection.execute(
                text(
                    """
                    SELECT 1 FROM triage.evidence_card
                    WHERE case_id = :case_id AND version = :version
                    """
                ),
                {"case_id": case_id, "version": version},
            ).first()
        return value is not None

    def find_evidence(
        self, case_id: UUID, obligation_id: UUID, reason_code: str
    ) -> EvidenceCard | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.evidence_card
                        WHERE case_id = :case_id
                          AND obligation_id = :obligation_id
                          AND reason_code = :reason_code
                        ORDER BY version
                        LIMIT 1
                        """
                    ),
                    {
                        "case_id": case_id,
                        "obligation_id": obligation_id,
                        "reason_code": reason_code,
                    },
                )
                .mappings()
                .first()
            )
        return _evidence_from_row(row) if row is not None else None

    def list_evidence(
        self, case_id: UUID, *, after_version: int = 0, limit: int = 100
    ) -> Sequence[EvidenceCard]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.evidence_card
                        WHERE case_id = :case_id AND version > :after_version
                        ORDER BY version
                        LIMIT :limit
                        """
                    ),
                    {"case_id": case_id, "after_version": after_version, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(_evidence_from_row(row) for row in rows)

    def record_shadow_action(self, action: ShadowAction) -> ShadowAction:
        payload = json.dumps(action.canonical_dict(), sort_keys=True, separators=(",", ":"))
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO triage.shadow_action (
                        shadow_action_id, run_id, case_id, action, target_location_id,
                        reason_code, policy_version, payload, created_at
                    ) VALUES (
                        :shadow_action_id, :run_id, :case_id, :action, :target_location_id,
                        :reason_code, :policy_version, CAST(:payload AS jsonb), :created_at
                    )
                    ON CONFLICT (case_id, action) DO NOTHING
                    """
                ),
                {
                    "shadow_action_id": action.shadow_action_id,
                    "run_id": action.run_id,
                    "case_id": action.case_id,
                    "action": action.action,
                    "target_location_id": action.target_location_id,
                    "reason_code": action.reason_code.value,
                    "policy_version": action.policy_version,
                    "payload": payload,
                    "created_at": action.created_at,
                },
            )
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.shadow_action
                        WHERE case_id = :case_id AND action = :action
                        """
                    ),
                    {"case_id": action.case_id, "action": action.action},
                )
                .mappings()
                .one()
            )
        return _shadow_from_row(row)

    def list_shadow_actions(self, case_id: UUID) -> Sequence[ShadowAction]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM triage.shadow_action
                        WHERE case_id = :case_id
                        ORDER BY created_at, shadow_action_id
                        """
                    ),
                    {"case_id": case_id},
                )
                .mappings()
                .all()
            )
        return tuple(_shadow_from_row(row) for row in rows)


class PostgresReferenceStore:
    """Read-only metadata access used by readiness and diagnostics."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def schema_versions(self, run_id: str) -> Mapping[str, object]:
        with self.engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT schema_versions FROM ingestion.run WHERE run_id = %s", (run_id,)
            ).first()
        return dict(row[0]) if row else {}

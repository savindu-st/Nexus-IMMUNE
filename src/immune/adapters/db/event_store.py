"""PostgreSQL event log adapter.

The event log is the system of record. Writes are idempotent on
``(run_id, source_id, source_seq)`` and compare the canonical event hash: identical bytes
return ``duplicate=True``; changed bytes raise ``IdempotencyConflict`` before the unique
constraint can produce an opaque database error.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from immune.application.canonical import event_hash
from immune.application.ports import AppendResult, EventRecord
from immune.domain.errors import IdempotencyConflict
from immune.domain.events import EventClass, EventPayload, parse_event

_INSERT_SQL = text(
    """
    INSERT INTO ingestion.event_log (
        run_id, event_id, type, event_class, occurred_at, source_id, source_seq,
        schema_version, supersedes_event_id, device_class, task_id, order_id, line_id,
        source_ref, gtin, lot_id, serial, from_location, to_location, location,
        qty, observed_qty, direction, uom, temp_c, expiry, approval_id,
        case_id, decision_approval_id, action_level, action_type, policy_version,
        reason_code, outcome, canonical_hash
    ) VALUES (
        :run_id, :event_id, :type, :event_class, :occurred_at, :source_id, :source_seq,
        :schema_version, :supersedes_event_id, :device_class, :task_id, :order_id,
        :line_id, :source_ref, :gtin, :lot_id, :serial, :from_location, :to_location,
        :location, :qty, :observed_qty, :direction, :uom, :temp_c, :expiry,
        :approval_id, :case_id, :decision_approval_id, :action_level, :action_type,
        :policy_version, :reason_code, :outcome, :canonical_hash
    )
    ON CONFLICT (run_id, source_id, source_seq) DO NOTHING
    RETURNING event_offset
    """
)

_LOOKUP_SEQ_SQL = text(
    """
    SELECT event_offset, canonical_hash
    FROM ingestion.event_log
    WHERE run_id = :run_id AND source_id = :source_id AND source_seq = :source_seq
    """
)

_LOOKUP_ID_SQL = text(
    """
    SELECT event_offset, canonical_hash
    FROM ingestion.event_log
    WHERE run_id = :run_id AND event_id = :event_id
    """
)

_COLUMNS = (
    "run_id",
    "event_id",
    "type",
    "event_class",
    "occurred_at",
    "source_id",
    "source_seq",
    "schema_version",
    "supersedes_event_id",
    "device_class",
    "task_id",
    "order_id",
    "line_id",
    "source_ref",
    "gtin",
    "lot_id",
    "serial",
    "from_location",
    "to_location",
    "location",
    "qty",
    "observed_qty",
    "direction",
    "uom",
    "temp_c",
    "expiry",
    "approval_id",
    "case_id",
    "decision_approval_id",
    "action_level",
    "action_type",
    "policy_version",
    "reason_code",
    "outcome",
    "canonical_hash",
    "event_offset",
    "ingested_at",
    "late",
)


_EVENT_FIELDS = tuple(
    column
    for column in _COLUMNS
    if column not in {"canonical_hash", "event_offset", "ingested_at", "late"}
)
_INSERT_FIELDS = (*_EVENT_FIELDS, "canonical_hash")


def _event_columns(event: EventPayload, digest: bytes) -> dict[str, Any]:
    dumped = event.model_dump(mode="python", exclude_none=True)
    row: dict[str, Any] = {column: dumped.get(column) for column in _EVENT_FIELDS}
    if event.event_class == EventClass.DECISION:
        # Decision approvals reference an approval; they are not control bindings.
        row["decision_approval_id"] = dumped.get("approval_id")
        row["approval_id"] = None
    row["canonical_hash"] = digest
    return row


def _to_event(row: Mapping[Any, Any]) -> EventPayload:
    payload: dict[str, Any] = {}
    for column in _EVENT_FIELDS:
        if column == "decision_approval_id":
            continue
        value = row.get(column)
        if value is None:
            continue
        payload[column] = value
    payload.setdefault("supersedes_event_id", None)
    if str(payload.get("event_class")) == EventClass.DECISION.value:
        decision_approval_id = row.get("decision_approval_id")
        if decision_approval_id is not None:
            payload["approval_id"] = decision_approval_id
    if isinstance(payload.get("qty"), Decimal):
        payload["qty"] = f"{payload['qty']:.3f}"
    if isinstance(payload.get("observed_qty"), Decimal):
        payload["observed_qty"] = f"{payload['observed_qty']:.3f}"
    if isinstance(payload.get("temp_c"), Decimal):
        payload["temp_c"] = f"{payload['temp_c']:.2f}"
    if isinstance(payload.get("expiry"), date):
        payload["expiry"] = payload["expiry"].isoformat()
    if isinstance(payload.get("occurred_at"), datetime):
        # timestamptz is absolute; psycopg renders it in the session timezone. Normalize
        # to UTC before parsing the contract event.
        payload["occurred_at"] = payload["occurred_at"].astimezone(UTC)
    for key in (
        "event_id",
        "supersedes_event_id",
        "approval_id",
        "case_id",
        "decision_approval_id",
    ):
        value = payload.get(key)
        if value is not None and not isinstance(value, UUID):
            payload[key] = UUID(str(value))
    payload["type"] = str(payload["type"])
    payload["event_class"] = str(payload["event_class"])
    return parse_event(payload)


class PostgresEventStore:
    """Implements ``EventSource`` and ``EventSink`` against ``ingestion.event_log``."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def ensure_run(self, run_id: str, *, mode: str = "demo") -> None:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO ingestion.run (run_id, mode)
                    VALUES (:run_id, :mode)
                    ON CONFLICT (run_id) DO NOTHING
                    """
                ),
                {"run_id": run_id, "mode": mode},
            )

    def record_rejection(
        self,
        *,
        run_id: str,
        source_id: str | None,
        source_seq: int | None,
        reason_code: str,
        http_status: int,
        detail_code: str,
        raw_sha256: bytes,
    ) -> None:
        """Persist a rejection fingerprint; the raw payload is never stored."""
        if len(raw_sha256) != 32:
            raise ValueError("raw_sha256 must be 32 bytes")
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO ingestion.ingest_reject (
                        run_id, source_id, source_seq, reason_code, http_status,
                        detail_code, raw_sha256
                    ) VALUES (
                        :run_id, :source_id, :source_seq, :reason_code, :http_status,
                        :detail_code, :raw_sha256
                    )
                    """
                ),
                {
                    "run_id": run_id,
                    "source_id": source_id,
                    "source_seq": source_seq,
                    "reason_code": reason_code,
                    "http_status": http_status,
                    "detail_code": detail_code,
                    "raw_sha256": raw_sha256,
                },
            )

    def append(self, event: EventPayload) -> AppendResult:
        digest = event_hash(event)
        self.ensure_run(event.run_id)
        try:
            with self._engine.begin() as connection:
                existing = (
                    connection.execute(
                        _LOOKUP_SEQ_SQL,
                        {
                            "run_id": event.run_id,
                            "source_id": event.source_id,
                            "source_seq": event.source_seq,
                        },
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    return self._classify(event, existing, digest)
                inserted = connection.execute(
                    _INSERT_SQL, _event_columns(event, digest)
                ).scalar_one_or_none()
                if inserted is not None:
                    return AppendResult(
                        event_id=event.event_id, offset=int(inserted), duplicate=False
                    )
                existing = (
                    connection.execute(
                        _LOOKUP_SEQ_SQL,
                        {
                            "run_id": event.run_id,
                            "source_id": event.source_id,
                            "source_seq": event.source_seq,
                        },
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    return self._classify(event, existing, digest)
        except IntegrityError as exc:
            # A raced insert can violate the event_id uniqueness constraint.
            with self._engine.connect() as connection:
                existing = (
                    connection.execute(
                        _LOOKUP_ID_SQL,
                        {"run_id": event.run_id, "event_id": event.event_id},
                    )
                    .mappings()
                    .first()
                )
            if existing is not None:
                return self._classify(event, existing, digest)
            raise IdempotencyConflict("event insert conflicted", run_id=event.run_id) from exc
        raise IdempotencyConflict("event insert was not applied", run_id=event.run_id)

    def _classify(
        self, event: EventPayload, existing: Mapping[Any, Any], digest: bytes
    ) -> AppendResult:
        if bytes(existing["canonical_hash"]) == digest:
            return AppendResult(
                event_id=event.event_id,
                offset=int(existing["event_offset"]),
                duplicate=True,
            )
        raise IdempotencyConflict(
            "changed event reused an existing source sequence or event_id",
            run_id=event.run_id,
            source_id=event.source_id,
            source_seq=event.source_seq,
        )

    def append_batch(self, events: Sequence[EventPayload]) -> Sequence[AppendResult]:
        # One transaction per event keeps the offset contract simple in Phase 0. The
        # ingestion worker will batch state and cursor later (Phase 2).
        return [self.append(event) for event in events]

    def read_events(
        self, run_id: str, *, after_offset: int = 0, limit: int = 500
    ) -> Sequence[EventRecord]:
        sql = text(
            """
            SELECT * FROM ingestion.event_log
            WHERE run_id = :run_id AND event_offset > :after_offset
            ORDER BY event_offset
            LIMIT :limit
            """
        )
        with self._engine.connect() as connection:
            rows = connection.execute(
                sql, {"run_id": run_id, "after_offset": after_offset, "limit": limit}
            ).mappings()
            return tuple(
                EventRecord(
                    event=_to_event(row),
                    offset=int(row["event_offset"]),
                    ingested_at=row["ingested_at"].astimezone(UTC),
                    canonical_hash=bytes(row["canonical_hash"]),
                    late=bool(row["late"]),
                )
                for row in rows
            )

    def head(self, run_id: str) -> int:
        with self._engine.connect() as connection:
            value: int = connection.execute(
                text(
                    "SELECT COALESCE(MAX(event_offset), 0) FROM ingestion.event_log "
                    "WHERE run_id = :run_id"
                ),
                {"run_id": run_id},
            ).scalar_one()
        return int(value)

    def count_events(self, run_id: str) -> int:
        with self._engine.connect() as connection:
            value: int = connection.execute(
                text("SELECT count(*) FROM ingestion.event_log WHERE run_id = :run_id"),
                {"run_id": run_id},
            ).scalar_one()
        return int(value)

    def get_event(self, run_id: str, event_id: UUID) -> EventRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM ingestion.event_log "
                        "WHERE run_id = :run_id AND event_id = :event_id"
                    ),
                    {"run_id": run_id, "event_id": event_id},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return EventRecord(
            event=_to_event(row),
            offset=int(row["event_offset"]),
            ingested_at=row["ingested_at"].astimezone(UTC),
            canonical_hash=bytes(row["canonical_hash"]),
            late=bool(row["late"]),
        )

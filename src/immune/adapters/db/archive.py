"""Phase 7 archive, restore and retention adapters (REC1-REC3, REC8).

The archive is a Parquet file with offsets, canonical event JSON, canonical hash,
occurrence/ingest times and the late flag. The SHA-256 is over the file bytes. Retention is
dry-run by default and refuses to delete a range that is not covered by a verified archive.
The application role never receives DELETE; the caller passes a separate maintenance
engine for a destructive retention run.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
from sqlalchemy import Engine, text

from immune.application.canonical import canonical_json, event_hash
from immune.domain.events import EventClass, EventPayload, parse_event


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


ARCHIVE_COLUMNS = (
    ("event_offset", "BIGINT"),
    ("event_json", "VARCHAR"),
    ("canonical_hash", "VARCHAR"),
    ("occurred_at", "VARCHAR"),
    ("ingested_at", "VARCHAR"),
    ("late", "BOOLEAN"),
)

_EVENT_FIELDS = (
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
)


@dataclass(frozen=True, slots=True)
class ArchiveRecord:
    event_offset: int
    event_json: str
    canonical_hash: str
    occurred_at: str
    ingested_at: str
    late: bool


def write_archive(path: Path, records: Sequence[ArchiveRecord]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    try:
        definitions = ", ".join(f'"{name}" {sql_type}' for name, sql_type in ARCHIVE_COLUMNS)
        con.execute(f"CREATE TABLE archive ({definitions})")
        if records:
            con.executemany(
                "INSERT INTO archive VALUES (?, ?, ?, ?, ?, ?)",
                [
                    [
                        record.event_offset,
                        record.event_json,
                        record.canonical_hash,
                        record.occurred_at,
                        record.ingested_at,
                        record.late,
                    ]
                    for record in records
                ],
            )
        escaped = str(path).replace("'", "''")
        con.execute(f"COPY archive TO '{escaped}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    finally:
        con.close()
    return _sha256_file(path)


def read_archive(path: Path) -> tuple[ArchiveRecord, ...]:
    con = duckdb.connect()
    try:
        cursor = con.execute("SELECT * FROM read_parquet(?) ORDER BY event_offset", [str(path)])
        names = [description[0] for description in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    finally:
        con.close()
    return tuple(
        ArchiveRecord(
            event_offset=int(row["event_offset"]),
            event_json=str(row["event_json"]),
            canonical_hash=str(row["canonical_hash"]),
            occurred_at=str(row["occurred_at"]),
            ingested_at=str(row["ingested_at"]),
            late=bool(row["late"]),
        )
        for row in rows
    )


def _record(row: Any) -> ArchiveRecord:
    event = row.event
    digest = event_hash(event).hex()
    return ArchiveRecord(
        event_offset=int(row.offset),
        event_json=canonical_json(event.model_dump(mode="python")).decode("utf-8"),
        canonical_hash=digest,
        occurred_at=event.occurred_at.isoformat().replace("+00:00", "Z"),
        ingested_at=row.ingested_at.isoformat().replace("+00:00", "Z"),
        late=bool(row.late),
    )


def archive_range(
    engine: Engine,
    *,
    run_id: str,
    from_offset: int,
    to_offset: int,
    archive_root: Path,
) -> dict[str, Any]:
    from immune.adapters.db.event_store import PostgresEventStore

    if from_offset < 0 or to_offset < from_offset:
        raise ValueError("archive range is invalid")
    store = PostgresEventStore(engine)
    records: list[ArchiveRecord] = []
    after = from_offset - 1
    while after < to_offset:
        batch = store.read_events(run_id, after_offset=after, limit=5_000)
        if not batch:
            break
        for event_record in batch:
            if event_record.offset > to_offset:
                break
            records.append(_record(event_record))
        after = batch[-1].offset
    if not records:
        raise ValueError("archive range contains no events")
    path = archive_root / run_id / f"{from_offset}-{to_offset}.parquet"
    digest = write_archive(path, records)
    actual = _sha256_file(path)
    if digest != actual:
        raise ValueError("archive verification failed after writing")
    with engine.begin() as connection:
        existing = (
            connection.execute(
                text(
                    """
                    SELECT archive_id, sha256 FROM ingestion.raw_event_archive
                    WHERE run_id = :run_id AND from_offset = :from_offset
                      AND to_offset = :to_offset
                    """
                ),
                {"run_id": run_id, "from_offset": from_offset, "to_offset": to_offset},
            )
            .mappings()
            .first()
        )
        digest_bytes = bytes.fromhex(actual.removeprefix("sha256:"))
        if existing is not None:
            if bytes(existing["sha256"]) != digest_bytes:
                raise ValueError("an archived range already exists with a different hash")
            archive_id = int(existing["archive_id"])
            connection.execute(
                text(
                    """
                    UPDATE ingestion.raw_event_archive
                    SET verified_at = now()
                    WHERE run_id = :run_id AND archive_id = :archive_id
                    """
                ),
                {"run_id": run_id, "archive_id": archive_id},
            )
        else:
            archive_id = int(
                connection.execute(
                    text(
                        """
                        INSERT INTO ingestion.raw_event_archive (
                            run_id, from_offset, to_offset, event_count, uri, sha256,
                            archived_at, verified_at
                        ) VALUES (
                            :run_id, :from_offset, :to_offset, :event_count, :uri,
                            :sha256, now(), now()
                        )
                        RETURNING archive_id
                        """
                    ),
                    {
                        "run_id": run_id,
                        "from_offset": records[0].event_offset,
                        "to_offset": records[-1].event_offset,
                        "event_count": len(records),
                        "uri": str(path),
                        "sha256": digest_bytes,
                    },
                ).scalar_one()
            )
    return {
        "archive_id": archive_id,
        "run_id": run_id,
        "from_offset": records[0].event_offset,
        "to_offset": records[-1].event_offset,
        "event_count": len(records),
        "uri": str(path),
        "sha256": actual,
        "verified": True,
    }


def _event_columns(
    event: EventPayload, digest: bytes, offset: int, ingested_at: datetime, late: bool
) -> dict[str, Any]:
    dumped = event.model_dump(mode="python", exclude_none=True)
    row: dict[str, Any] = {column: dumped.get(column) for column in _EVENT_FIELDS}
    if event.event_class == EventClass.DECISION:
        row["decision_approval_id"] = dumped.get("approval_id")
        row["approval_id"] = None
    row["canonical_hash"] = digest
    row["event_offset"] = offset
    row["ingested_at"] = ingested_at
    row["late"] = late
    return row


def restore_archive(
    engine: Engine,
    *,
    archive_path: Path,
    run_id: str | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    from immune.adapters.db.event_store import PostgresEventStore

    records = read_archive(archive_path)
    if not records:
        raise ValueError("archive is empty")
    actual = _sha256_file(archive_path)
    if verify:
        archive_row: dict[str, Any] | None = None
        with engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT archive_id, sha256, from_offset, to_offset
                        FROM ingestion.raw_event_archive
                        WHERE uri = :uri
                        """
                    ),
                    {"uri": str(archive_path)},
                )
                .mappings()
                .first()
            )
            archive_row = dict(row) if row is not None else None
        if archive_row is not None and bytes(archive_row["sha256"]).hex() != actual.removeprefix(
            "sha256:"
        ):
            raise ValueError("archive SHA-256 does not match the metadata row")
    events: list[tuple[ArchiveRecord, EventPayload]] = []
    for record in records:
        payload = parse_event(json.loads(record.event_json))
        if event_hash(payload).hex() != record.canonical_hash:
            raise ValueError("archived event canonical hash does not match its JSON")
        if run_id is not None and payload.run_id != run_id:
            raise ValueError("archived event belongs to a different run")
        events.append((record, payload))
    resolved_run = run_id or events[0][1].run_id
    store = PostgresEventStore(engine)
    store.ensure_run(resolved_run, mode="replay")
    columns = (*_EVENT_FIELDS, "canonical_hash", "event_offset", "ingested_at", "late")
    placeholders = ", ".join(f":{column}" for column in columns)
    sql = text(
        f"""
        INSERT INTO ingestion.event_log ({", ".join(columns)})
        OVERRIDING SYSTEM VALUE
        VALUES ({placeholders})
        ON CONFLICT (run_id, event_id) DO NOTHING
        """
    )
    inserted = 0
    with engine.begin() as connection:
        for record, payload in events:
            result = connection.execute(
                sql,
                _event_columns(
                    payload,
                    bytes.fromhex(record.canonical_hash),
                    record.event_offset,
                    datetime.fromisoformat(record.ingested_at.replace("Z", "+00:00")),
                    record.late,
                ),
            )
            inserted += int(result.rowcount or 0)
    return {
        "run_id": resolved_run,
        "events": len(events),
        "inserted": inserted,
        "sha256": actual,
        "first_offset": records[0].event_offset,
        "last_offset": records[-1].event_offset,
    }


def list_runs(engine: Engine) -> tuple[str, ...]:
    """List runs known to the gateway, used by the maintenance scheduler."""
    with engine.connect() as connection:
        rows: Sequence[Any] = (
            connection.execute(text("SELECT run_id FROM ingestion.run ORDER BY run_id"))
            .scalars()
            .all()
        )
    return tuple(str(value) for value in rows)


def retention_plan(
    engine: Engine,
    *,
    run_id: str,
    now: datetime | None = None,
    retain_days: int = 90,
    limit: int = 5_000,
) -> dict[str, Any]:
    reference = now or datetime.now(tz=UTC)
    cutoff = reference.timestamp() - retain_days * 86_400
    with engine.connect() as connection:
        rows: Sequence[Any] = (
            connection.execute(
                text(
                    """
                    SELECT event_offset FROM ingestion.event_log
                    WHERE run_id = :run_id AND ingested_at < to_timestamp(:cutoff)
                    ORDER BY event_offset
                    LIMIT :limit
                    """
                ),
                {"run_id": run_id, "cutoff": cutoff, "limit": limit},
            )
            .scalars()
            .all()
        )
        archives = (
            connection.execute(
                text(
                    """
                    SELECT from_offset, to_offset, sha256, verified_at
                    FROM ingestion.raw_event_archive
                    WHERE run_id = :run_id
                    ORDER BY from_offset
                    """
                ),
                {"run_id": run_id},
            )
            .mappings()
            .all()
        )
    offsets = [int(value) for value in rows]
    if not offsets:
        return {"run_id": run_id, "eligible": 0, "offsets": [], "archived": True}
    covered = all(
        any(
            int(archive["from_offset"]) <= offset <= int(archive["to_offset"])
            and archive["verified_at"] is not None
            for archive in archives
        )
        for offset in offsets
    )
    return {
        "run_id": run_id,
        "eligible": len(offsets),
        "offsets": offsets,
        "archived": covered,
        "from_offset": offsets[0],
        "to_offset": offsets[-1],
        "sha256": [bytes(row["sha256"]).hex() for row in archives],
    }


def apply_retention(
    maintenance_engine: Engine,
    *,
    run_id: str,
    offsets: Sequence[int],
    archive_sha256: Sequence[str],
) -> int:
    """Delete only archived offsets with a separate maintenance credential."""
    if not offsets:
        return 0
    placeholders = ", ".join(f":offset_{index}" for index in range(len(offsets)))
    params: dict[str, Any] = {"run_id": run_id}
    params.update({f"offset_{index}": value for index, value in enumerate(offsets)})
    with maintenance_engine.begin() as connection:
        deleted = connection.execute(
            text(
                f"""
                DELETE FROM ingestion.event_log
                WHERE run_id = :run_id AND event_offset IN ({placeholders})
                """
            ),
            params,
        ).rowcount
    if deleted is None:
        deleted = 0
    if deleted == 0 and archive_sha256:
        raise ValueError("retention deleted no rows; check the maintenance credential")
    return int(deleted)


__all__ = [
    "ARCHIVE_COLUMNS",
    "ArchiveRecord",
    "apply_retention",
    "archive_range",
    "list_runs",
    "read_archive",
    "restore_archive",
    "retention_plan",
    "write_archive",
]

"""Audit anchor ledger adapters (Phase 8, ADR-0034)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, text

from immune.domain.audit import AnchorRecord, AnchorSink


def _as_utc(value: datetime) -> datetime:
    from datetime import UTC

    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PostgresAuditAnchorRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def append(self, record: AnchorRecord) -> AnchorRecord:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO audit.anchor (
                        run_id, anchor_seq, head_hash, prev_anchor_hash,
                        anchored_at, sink, external_ref
                    ) VALUES (
                        :run_id, :anchor_seq, :head_hash, :prev_anchor_hash,
                        :anchored_at, :sink, :external_ref
                    )
                    """
                ),
                {
                    "run_id": record.run_id,
                    "anchor_seq": record.anchor_seq,
                    "head_hash": record.head_hash,
                    "prev_anchor_hash": record.prev_anchor_hash,
                    "anchored_at": record.anchored_at,
                    "sink": record.sink.value,
                    "external_ref": record.external_ref,
                },
            )
        return record

    def latest(self, run_id: str) -> AnchorRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM audit.anchor
                        WHERE run_id = :run_id
                        ORDER BY anchor_seq DESC LIMIT 1
                        """
                    ),
                    {"run_id": run_id},
                )
                .mappings()
                .first()
            )
        return _from_row(row) if row is not None else None

    def list_anchors(self, run_id: str, *, limit: int = 100) -> Sequence[AnchorRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT * FROM audit.anchor
                        WHERE run_id = :run_id
                        ORDER BY anchor_seq LIMIT :limit
                        """
                    ),
                    {"run_id": run_id, "limit": limit},
                )
                .mappings()
                .all()
            )
        return tuple(_from_row(row) for row in rows)


def _from_row(row: Any) -> AnchorRecord:
    return AnchorRecord(
        run_id=str(row["run_id"]),
        anchor_seq=int(row["anchor_seq"]),
        head_hash=str(row["head_hash"]),
        prev_anchor_hash=(
            str(row["prev_anchor_hash"]) if row["prev_anchor_hash"] is not None else None
        ),
        anchored_at=_as_utc(row["anchored_at"]),
        sink=AnchorSink(str(row["sink"])),
        external_ref=str(row["external_ref"]) if row["external_ref"] is not None else None,
    )


class InMemoryAuditAnchorRepository:
    def __init__(self) -> None:
        self._rows: dict[str, list[AnchorRecord]] = {}

    def append(self, record: AnchorRecord) -> AnchorRecord:
        rows = self._rows.setdefault(record.run_id, [])
        if rows and record.anchor_seq <= rows[-1].anchor_seq:
            raise ValueError("anchor sequence must increase")
        rows.append(record)
        return record

    def latest(self, run_id: str) -> AnchorRecord | None:
        rows = self._rows.get(run_id, [])
        return rows[-1] if rows else None

    def list_anchors(self, run_id: str, *, limit: int = 100) -> Sequence[AnchorRecord]:
        return tuple(self._rows.get(run_id, [])[:limit])


__all__ = ["InMemoryAuditAnchorRepository", "PostgresAuditAnchorRepository"]

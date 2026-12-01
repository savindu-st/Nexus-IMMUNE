"""PostgreSQL repository skeletons.

Phase 0 only requires importable shells: state and case persistence semantics land with
the worker and triage in Phases 2 and 5. The event log adapter is fully functional because
the gateway and idempotency contract are exercised now.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from uuid import UUID

from sqlalchemy import Engine

from immune.application.ports import CaseRecord, StateSnapshot, StoredState


class _Unimplemented:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine


class PostgresStateRepository(_Unimplemented):
    def load(self, aggregate_type: str, aggregate_key: str) -> StoredState | None:
        raise NotImplementedError("state persistence is implemented in Phase 2")

    def save(self, state: StoredState, *, expected_version: int) -> StoredState:
        raise NotImplementedError("state persistence is implemented in Phase 2")

    def save_snapshot(self, snapshot: StateSnapshot) -> None:
        raise NotImplementedError("snapshot persistence is implemented in Phase 2")

    def load_snapshot(self, aggregate_type: str, aggregate_key: str) -> StateSnapshot | None:
        raise NotImplementedError("snapshot persistence is implemented in Phase 2")


class PostgresCaseRepository(_Unimplemented):
    def create(self, case: CaseRecord) -> CaseRecord:
        raise NotImplementedError("case persistence is implemented in Phase 5")

    def get(self, case_id: UUID) -> CaseRecord | None:
        raise NotImplementedError("case persistence is implemented in Phase 5")

    def update(self, case: CaseRecord, *, expected_version: int) -> CaseRecord:
        raise NotImplementedError("case persistence is implemented in Phase 5")

    def list_open(self, run_id: str, *, limit: int = 100) -> Sequence[CaseRecord]:
        raise NotImplementedError("case persistence is implemented in Phase 5")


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

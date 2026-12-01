"""In-memory state, case and artifact repositories."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from copy import deepcopy
from threading import RLock
from uuid import UUID

from immune.application.ports import (
    ArtifactRef,
    CaseRecord,
    StateSnapshot,
    StoredState,
)
from immune.domain.errors import (
    AggregateNotFound,
    AggregateVersionConflict,
    ArtifactNotFound,
    CaseNotFound,
)

OPEN_CASE_STATUSES = frozenset({"OPEN", "TRIAGED", "AWAITING_APPROVAL", "ACTIONED"})


class InMemoryStateRepository:
    def __init__(self) -> None:
        self._states: dict[tuple[str, str], StoredState] = {}
        self._snapshots: dict[tuple[str, str], StateSnapshot] = {}
        self._lock = RLock()

    def load(self, aggregate_type: str, aggregate_key: str) -> StoredState | None:
        with self._lock:
            return self._states.get((aggregate_type, aggregate_key))

    def save(self, state: StoredState, *, expected_version: int) -> StoredState:
        with self._lock:
            key = (state.aggregate_type, state.aggregate_key)
            current = self._states.get(key)
            current_version = current.version if current else 0
            if current_version != expected_version:
                raise AggregateVersionConflict(
                    "aggregate version mismatch",
                    aggregate_type=state.aggregate_type,
                    aggregate_key=state.aggregate_key,
                    expected_version=expected_version,
                    actual_version=current_version,
                )
            stored = StoredState(
                aggregate_type=state.aggregate_type,
                aggregate_key=state.aggregate_key,
                version=expected_version + 1,
                state=deepcopy(dict(state.state)),
                last_event_offset=state.last_event_offset,
            )
            self._states[key] = stored
            return stored

    def save_snapshot(self, snapshot: StateSnapshot) -> None:
        with self._lock:
            self._snapshots[(snapshot.aggregate_type, snapshot.aggregate_key)] = snapshot

    def load_snapshot(self, aggregate_type: str, aggregate_key: str) -> StateSnapshot | None:
        with self._lock:
            return self._snapshots.get((aggregate_type, aggregate_key))


class InMemoryCaseRepository:
    def __init__(self) -> None:
        self._cases: dict[UUID, CaseRecord] = {}
        self._lock = RLock()

    def create(self, case: CaseRecord) -> CaseRecord:
        with self._lock:
            stored = CaseRecord(
                case_id=case.case_id,
                run_id=case.run_id,
                case_key=case.case_key,
                status=case.status,
                version=0,
                primary_archetype=case.primary_archetype,
                resolved_location_id=case.resolved_location_id,
                parent_case_id=case.parent_case_id,
                provisional_basis=case.provisional_basis,
                metadata=deepcopy(dict(case.metadata)),
            )
            self._cases[case.case_id] = stored
            return stored

    def get(self, case_id: UUID) -> CaseRecord | None:
        with self._lock:
            return self._cases.get(case_id)

    def update(self, case: CaseRecord, *, expected_version: int) -> CaseRecord:
        with self._lock:
            current = self._cases.get(case.case_id)
            if current is None:
                raise CaseNotFound("case does not exist", case_id=str(case.case_id))
            if current.version != expected_version:
                raise AggregateVersionConflict(
                    "case version mismatch",
                    case_id=str(case.case_id),
                    expected_version=expected_version,
                    actual_version=current.version,
                )
            stored = CaseRecord(
                case_id=case.case_id,
                run_id=case.run_id,
                case_key=case.case_key,
                status=case.status,
                version=expected_version + 1,
                primary_archetype=case.primary_archetype,
                resolved_location_id=case.resolved_location_id,
                parent_case_id=case.parent_case_id,
                provisional_basis=case.provisional_basis,
                metadata=deepcopy(dict(case.metadata)),
            )
            self._cases[case.case_id] = stored
            return stored

    def list_open(self, run_id: str, *, limit: int = 100) -> Sequence[CaseRecord]:
        with self._lock:
            rows = [
                case
                for case in self._cases.values()
                if case.run_id == run_id and case.status in OPEN_CASE_STATUSES
            ]
            rows.sort(key=lambda case: str(case.case_id))
            return tuple(rows[:limit])


class InMemoryArtifactStore:
    def __init__(self) -> None:
        self._artifacts: dict[str, bytes] = {}
        self._lock = RLock()

    @staticmethod
    def _digest(data: bytes) -> str:
        return "sha256:" + hashlib.sha256(data).hexdigest()

    def put(self, data: bytes, *, media_type: str = "application/octet-stream") -> ArtifactRef:
        digest = self._digest(data)
        with self._lock:
            self._artifacts[digest] = bytes(data)
        return ArtifactRef(digest=digest, size=len(data), media_type=media_type)

    def get(self, digest: str) -> bytes:
        with self._lock:
            if digest not in self._artifacts:
                raise ArtifactNotFound("artifact not found", digest=digest)
            return self._artifacts[digest]

    def exists(self, digest: str) -> bool:
        with self._lock:
            return digest in self._artifacts


class InMemoryReferenceStore:
    """Small generic KV used by adapter-stub tests; not one of the seven ports."""

    def __init__(self) -> None:
        self._values: dict[str, Mapping[str, object]] = {}
        self._lock = RLock()

    def put(self, key: str, value: Mapping[str, object]) -> None:
        with self._lock:
            self._values[key] = dict(value)

    def get(self, key: str) -> Mapping[str, object] | None:
        with self._lock:
            value = self._values.get(key)
            return dict(value) if value is not None else None


def require_state(
    repository: InMemoryStateRepository, aggregate_type: str, key: str
) -> StoredState:
    state = repository.load(aggregate_type, key)
    if state is None:
        raise AggregateNotFound("aggregate not found", aggregate_type=aggregate_type, key=key)
    return state

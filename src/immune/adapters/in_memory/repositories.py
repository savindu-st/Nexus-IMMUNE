"""In-memory state, case, evidence and artifact repositories.

These adapters are the reference implementation for tests, golden runs and the dev profile.
They enforce the same invariants as PostgreSQL: optimistic aggregate versions, one case per
stable key, immutable append-only evidence and idempotent shadow actions.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import UTC, datetime
from threading import RLock
from uuid import UUID

from immune.application.ports import (
    ArtifactRef,
    CaseRecord,
    CorrectionRecord,
    Cursor,
    RunMetrics,
    StateSnapshot,
    StoredState,
)
from immune.domain.cases import EvidenceCard, ShadowAction
from immune.domain.errors import (
    AggregateNotFound,
    AggregateVersionConflict,
    ArtifactNotFound,
    CaseKeyConflict,
    CaseNotFound,
    EvidenceConflict,
)
from immune.domain.twin_v2 import FeatureWindow

OPEN_CASE_STATUSES = frozenset({"OPEN", "TRIAGED", "AWAITING_APPROVAL", "ACTIONED"})
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _copy_case(case: CaseRecord, *, version: int) -> CaseRecord:
    return CaseRecord(
        case_id=case.case_id,
        run_id=case.run_id,
        case_key=case.case_key,
        status=case.status,
        version=version,
        primary_archetype=case.primary_archetype,
        resolved_location_id=case.resolved_location_id,
        parent_case_id=case.parent_case_id,
        provisional_basis=case.provisional_basis,
        metadata=deepcopy(dict(case.metadata)),
        created_at=case.created_at,
        first_seen=case.first_seen,
        last_seen=case.last_seen,
        approval_ref=case.approval_ref,
        approver_role=case.approver_role,
        evidence_version=case.evidence_version,
        canonical_state_revision=case.canonical_state_revision,
        finalized_at=case.finalized_at,
        superseded_by_correction_id=case.superseded_by_correction_id,
        plan_revision_required=case.plan_revision_required,
        reconciliation_required=case.reconciliation_required,
        lot_id=case.lot_id,
        zone_id=case.zone_id,
        window_start=case.window_start,
        window_end=case.window_end,
        episode_count=case.episode_count,
        closed_at=case.closed_at,
        close_reason=case.close_reason,
        cooldown_until=case.cooldown_until,
        severity=case.severity,
        priority=case.priority,
        last_plan_id=case.last_plan_id,
        action=case.action,
        execution_mode=case.execution_mode,
        suppression_reason=case.suppression_reason,
        suppression_expires_at=case.suppression_expires_at,
        approval_due_at=case.approval_due_at,
    )


class InMemoryStateRepository:
    def __init__(self) -> None:
        self._states: dict[tuple[str, str], StoredState] = {}
        self._snapshots: dict[tuple[str, str], StateSnapshot] = {}
        self._cursors: dict[tuple[str, str], int] = {}
        self._run_metrics: dict[str, RunMetrics] = {}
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
            key = (snapshot.aggregate_type, snapshot.aggregate_key)
            current = self._snapshots.get(key)
            if current is not None and snapshot.last_event_offset < current.last_event_offset:
                raise AggregateVersionConflict(
                    "snapshot offset cannot move backwards",
                    aggregate_type=snapshot.aggregate_type,
                    aggregate_key=snapshot.aggregate_key,
                    expected_version=current.last_event_offset,
                    actual_version=snapshot.last_event_offset,
                )
            self._snapshots[key] = snapshot

    def load_snapshot(self, aggregate_type: str, aggregate_key: str) -> StateSnapshot | None:
        with self._lock:
            return self._snapshots.get((aggregate_type, aggregate_key))

    def commit_batch(
        self,
        snapshot: StateSnapshot,
        *,
        consumer_id: str,
        run_id: str,
        last_offset: int,
    ) -> None:
        with self._lock:
            self.save_snapshot(snapshot)
            self.save_cursor(consumer_id, run_id, last_offset)

    def load_cursor(self, consumer_id: str, run_id: str) -> int:
        with self._lock:
            return self._cursors.get((consumer_id, run_id), 0)

    def save_cursor(self, consumer_id: str, run_id: str, last_offset: int) -> None:
        if last_offset < 0:
            raise ValueError("last_offset must be non-negative")
        with self._lock:
            key = (consumer_id, run_id)
            self._cursors[key] = max(self._cursors.get(key, 0), last_offset)

    def save_run_metrics(self, metrics: RunMetrics) -> None:
        with self._lock:
            self._run_metrics[metrics.run_id] = metrics

    def load_run_metrics(self, run_id: str) -> RunMetrics | None:
        with self._lock:
            return self._run_metrics.get(run_id)


class InMemoryCaseRepository:
    def __init__(self) -> None:
        self._cases: dict[UUID, CaseRecord] = {}
        self._by_key: dict[tuple[str, str], list[UUID]] = {}
        self._evidence: dict[UUID, list[EvidenceCard]] = {}
        self._evidence_ids: dict[UUID, EvidenceCard] = {}
        self._shadow: dict[UUID, list[ShadowAction]] = {}
        self._shadow_keys: dict[tuple[UUID, str], ShadowAction] = {}
        self._lock = RLock()

    def create(self, case: CaseRecord) -> CaseRecord:
        with self._lock:
            existing_ids = self._by_key.get((case.run_id, case.case_key), [])
            if any(self._cases[case_id].status in OPEN_CASE_STATUSES for case_id in existing_ids):
                raise CaseKeyConflict(
                    "a case already exists for this case key",
                    run_id=case.run_id,
                    case_key=case.case_key,
                )
            stored = _copy_case(case, version=0)
            self._cases[stored.case_id] = stored
            self._by_key.setdefault((stored.run_id, stored.case_key), []).append(stored.case_id)
            return stored

    def get(self, case_id: UUID) -> CaseRecord | None:
        with self._lock:
            return self._cases.get(case_id)

    def get_by_key(self, run_id: str, case_key: str) -> CaseRecord | None:
        with self._lock:
            case_ids = self._by_key.get((run_id, case_key), [])
            rows = [self._cases[case_id] for case_id in case_ids]
            active = [row for row in rows if row.status in OPEN_CASE_STATUSES]
            if active:
                return max(active, key=lambda row: (row.created_at or _EPOCH, str(row.case_id)))
            if rows:
                return max(rows, key=lambda row: (row.created_at or _EPOCH, str(row.case_id)))
            return None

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
            stored = _copy_case(case, version=expected_version + 1)
            self._cases[stored.case_id] = stored
            return stored

    def list_open(self, run_id: str, *, limit: int = 100) -> Sequence[CaseRecord]:
        with self._lock:
            rows = [
                case
                for case in self._cases.values()
                if case.run_id == run_id and case.status in OPEN_CASE_STATUSES
            ]
            rows.sort(key=lambda case: (case.created_at or _EPOCH, str(case.case_id)))
            return tuple(rows[:limit])

    def list_cases(
        self,
        run_id: str,
        *,
        status: str | None = None,
        archetype_family: str | None = None,
        after: Cursor | None = None,
        limit: int = 20,
    ) -> Sequence[CaseRecord]:
        with self._lock:
            rows = [
                case
                for case in self._cases.values()
                if case.run_id == run_id
                and (status is None or case.status == status)
                and (archetype_family is None or case.primary_archetype == archetype_family)
            ]
            rows.sort(key=lambda case: (case.created_at or _EPOCH, str(case.case_id)))
            if after is not None:
                rows = [
                    case
                    for case in rows
                    if (case.created_at or _EPOCH, str(case.case_id))
                    > (after.created_at, str(after.case_id))
                ]
            return tuple(rows[:limit])

    def count(self, run_id: str, *, statuses: Sequence[str] | None = None) -> int:
        with self._lock:
            allowed = set(statuses) if statuses is not None else None
            return sum(
                1
                for case in self._cases.values()
                if case.run_id == run_id and (allowed is None or case.status in allowed)
            )

    def append_evidence(self, evidence: EvidenceCard) -> EvidenceCard:
        with self._lock:
            if evidence.case_id not in self._cases:
                raise CaseNotFound("case does not exist", case_id=str(evidence.case_id))
            versions = self._evidence.setdefault(evidence.case_id, [])
            if evidence.evidence_id in self._evidence_ids or any(
                row.version == evidence.version for row in versions
            ):
                raise EvidenceConflict(
                    "evidence version already exists",
                    case_id=str(evidence.case_id),
                    version=evidence.version,
                )
            versions.append(evidence)
            versions.sort(key=lambda row: row.version)
            self._evidence_ids[evidence.evidence_id] = evidence
            return evidence

    def has_evidence(self, case_id: UUID, version: int) -> bool:
        with self._lock:
            return any(row.version == version for row in self._evidence.get(case_id, []))

    def find_evidence(
        self, case_id: UUID, obligation_id: UUID, reason_code: str
    ) -> EvidenceCard | None:
        with self._lock:
            for row in self._evidence.get(case_id, []):
                if row.obligation_id == obligation_id and row.reason_code.value == reason_code:
                    return row
        return None

    def list_evidence(
        self, case_id: UUID, *, after_version: int = 0, limit: int = 100
    ) -> Sequence[EvidenceCard]:
        with self._lock:
            rows = [row for row in self._evidence.get(case_id, []) if row.version > after_version]
            return tuple(rows[:limit])

    def record_shadow_action(self, action: ShadowAction) -> ShadowAction:
        with self._lock:
            if action.case_id not in self._cases:
                raise CaseNotFound("case does not exist", case_id=str(action.case_id))
            key = (action.case_id, action.action)
            existing = self._shadow_keys.get(key)
            if existing is not None:
                return existing
            self._shadow_keys[key] = action
            rows = self._shadow.setdefault(action.case_id, [])
            rows.append(action)
            rows.sort(key=lambda row: (row.created_at, str(row.shadow_action_id)))
            return action

    def list_shadow_actions(self, case_id: UUID) -> Sequence[ShadowAction]:
        with self._lock:
            return tuple(self._shadow.get(case_id, []))


class InMemoryTwinRuntimeRepository:
    """In-memory Phase 2 runtime store; same semantics as the PostgreSQL adapter."""

    def __init__(self) -> None:
        self._runs: dict[str, dict[str, object]] = {}
        self._corrections: dict[str, list[CorrectionRecord]] = {}
        self._windows: dict[str, list[FeatureWindow]] = {}
        self._dead_letters: dict[str, list[dict[str, object]]] = {}
        self._metrics: dict[str, RunMetrics] = {}
        self._lock = RLock()

    def save_run(
        self,
        *,
        run_id: str,
        consumer_id: str,
        last_offset: int,
        state: Mapping[str, object],
        state_hash: bytes,
        canonical_key: str,
        watermarks: Mapping[str, object],
        corrections: Sequence[CorrectionRecord],
        feature_windows: Sequence[FeatureWindow],
        metrics: RunMetrics,
    ) -> None:
        if len(state_hash) != 32:
            raise ValueError("state_hash must be 32 bytes")
        with self._lock:
            stored = deepcopy(dict(state))
            stored["_watermarks"] = deepcopy(dict(watermarks))
            stored["_consumer_id"] = consumer_id
            stored["_last_offset"] = last_offset
            stored["_canonical_key"] = canonical_key
            self._runs[run_id] = stored
            for correction in corrections:
                correction_rows = self._corrections.setdefault(run_id, [])
                if all(row.correction_id != correction.correction_id for row in correction_rows):
                    correction_rows.append(correction)
            for window in feature_windows:
                window_rows = self._windows.setdefault(run_id, [])
                if all(row.feature_window_id != window.feature_window_id for row in window_rows):
                    window_rows.append(window)
            self._metrics[run_id] = metrics

    def load_run(self, run_id: str) -> Mapping[str, object] | None:
        with self._lock:
            value = self._runs.get(run_id)
            return deepcopy(value) if value is not None else None

    def load_run_metrics(self, run_id: str) -> RunMetrics | None:
        with self._lock:
            return self._metrics.get(run_id)

    def list_corrections(
        self, run_id: str, *, after: int = 0, limit: int = 100
    ) -> Sequence[CorrectionRecord]:
        with self._lock:
            return tuple(self._corrections.get(run_id, [])[after : after + limit])

    def list_feature_windows(
        self, run_id: str, *, after: int = 0, limit: int = 1000
    ) -> Sequence[FeatureWindow]:
        with self._lock:
            rows = sorted(
                self._windows.get(run_id, []),
                key=lambda row: (row.window_end, str(row.feature_window_id)),
            )
            return tuple(rows[after : after + limit])

    def save_dead_letter(
        self, *, run_id: str, event_offset: int, reason_code: str, payload_sha256: bytes
    ) -> None:
        if len(payload_sha256) != 32:
            raise ValueError("payload_sha256 must be 32 bytes")
        with self._lock:
            self._dead_letters.setdefault(run_id, []).append(
                {
                    "event_offset": event_offset,
                    "reason_code": reason_code,
                    "payload_sha256": payload_sha256.hex(),
                }
            )

    def dead_letter_depth(self, run_id: str) -> int:
        with self._lock:
            return len(self._dead_letters.get(run_id, []))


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

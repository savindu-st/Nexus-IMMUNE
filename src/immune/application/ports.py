"""The seven ports (architecture §3.3).

Ports are the only way application use cases touch the outside world. Adapters implement
them; the domain never sees them. All ports are synchronous: at this scale synchronous
SQLAlchemy/psycopg is simpler and fast enough.

Semantic requirements that every implementation must honour:

* ``EventSink.append`` is idempotent on ``(run_id, source_id, source_seq)``. Identical
  canonical bytes return ``duplicate=True``; changed bytes raise ``IdempotencyConflict``.
* ``EventSource`` reads in canonical append order per run and reports the head offset.
* ``StateRepository.save`` checks ``expected_version`` atomically and raises
  ``AggregateVersionConflict`` on mismatch.
* ``CaseRepository`` applies the same optimistic-concurrency rule.
* ``ArtifactStore`` is content-addressed: the digest is the identity.
* ``WmsWriter`` is a Phase 0 stub; it must never perform a real stock change.
* ``Clock`` returns an aware UTC timestamp and is injected; domain code never reads the
  wall clock directly.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from immune.domain.events import ActionType, EventPayload


@dataclass(frozen=True, slots=True)
class EventRecord:
    """A producer event as stored in the log."""

    event: EventPayload
    offset: int
    ingested_at: datetime
    canonical_hash: bytes
    late: bool = False


@dataclass(frozen=True, slots=True)
class AppendResult:
    event_id: UUID
    offset: int | None
    duplicate: bool

    @property
    def accepted(self) -> bool:
        return not self.duplicate


@dataclass(frozen=True, slots=True)
class StoredState:
    aggregate_type: str
    aggregate_key: str
    version: int
    state: Mapping[str, Any]
    last_event_offset: int | None = None


@dataclass(frozen=True, slots=True)
class StateSnapshot:
    aggregate_type: str
    aggregate_key: str
    version: int
    last_event_offset: int
    state_bytes: bytes
    state_hash: bytes


@dataclass(frozen=True, slots=True)
class CaseRecord:
    case_id: UUID
    run_id: str
    case_key: str
    status: str
    version: int
    primary_archetype: str | None = None
    resolved_location_id: str | None = None
    parent_case_id: UUID | None = None
    provisional_basis: bool = False
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ArtifactRef:
    digest: str
    size: int
    media_type: str = "application/octet-stream"


class CommandState(StrEnum):
    PENDING = "pending"
    APPLIED = "applied"
    FAILED = "failed"
    UNKNOWN = "unknown"
    SHADOWED = "shadowed"


@dataclass(frozen=True, slots=True)
class WmsCommand:
    command_id: UUID
    run_id: str
    approval_id: UUID
    action_type: ActionType
    idempotency_key: str
    target_hash: bytes
    parameters_hash: bytes
    payload: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class WmsResult:
    command_id: UUID
    state: CommandState
    external_ref: str | None = None


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime:
        """Return an aware UTC timestamp."""
        ...


@runtime_checkable
class EventSource(Protocol):
    def read_events(
        self, run_id: str, *, after_offset: int = 0, limit: int = 500
    ) -> Sequence[EventRecord]:
        """Read events ordered by offset, strictly after ``after_offset``."""
        ...

    def head(self, run_id: str) -> int:
        """Return the highest stored offset (0 when the run is empty)."""
        ...

    def get_event(self, run_id: str, event_id: UUID) -> EventRecord | None:
        """Look up one event by ID; used to resolve correction targets."""
        ...


@runtime_checkable
class EventSink(Protocol):
    def append(self, event: EventPayload) -> AppendResult:
        """Append one event idempotently."""
        ...

    def append_batch(self, events: Sequence[EventPayload]) -> Sequence[AppendResult]:
        """Append a batch; each item follows ``append`` semantics."""
        ...


@runtime_checkable
class StateRepository(Protocol):
    def load(self, aggregate_type: str, aggregate_key: str) -> StoredState | None: ...

    def save(self, state: StoredState, *, expected_version: int) -> StoredState:
        """Persist only if the stored version equals ``expected_version``."""
        ...

    def save_snapshot(self, snapshot: StateSnapshot) -> None: ...

    def load_snapshot(self, aggregate_type: str, aggregate_key: str) -> StateSnapshot | None: ...


@runtime_checkable
class CaseRepository(Protocol):
    def create(self, case: CaseRecord) -> CaseRecord: ...

    def get(self, case_id: UUID) -> CaseRecord | None: ...

    def update(self, case: CaseRecord, *, expected_version: int) -> CaseRecord: ...

    def list_open(self, run_id: str, *, limit: int = 100) -> Sequence[CaseRecord]: ...


@runtime_checkable
class ArtifactStore(Protocol):
    def put(self, data: bytes, *, media_type: str = "application/octet-stream") -> ArtifactRef: ...

    def get(self, digest: str) -> bytes: ...

    def exists(self, digest: str) -> bool: ...


@runtime_checkable
class WmsWriter(Protocol):
    def write(self, command: WmsCommand) -> WmsResult: ...

    def get(self, command_id: UUID) -> WmsResult | None: ...


#: Injected clock factory used by tests and the application container.
ClockFactory = Callable[[], Clock]

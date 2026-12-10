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
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from immune.domain.audit import AnchorRecord
from immune.domain.cases import EvidenceCard, ShadowAction
from immune.domain.detection import (
    ArtifactManifest,
    DetectionAlarm,
    PromotionRecord,
    RegistryEntry,
)
from immune.domain.evaluation import Episode, Injection, PhysicalBalanceRow
from immune.domain.events import ActionType, EventPayload
from immune.domain.learning import (
    AuditLabelRecord,
    AuditSampleRecord,
    CalibrationStat,
    CandidateRecord,
    CheckpointRecord,
    CreditRecord,
    FamilyStateRecord,
    FitnessRecord,
    RetirementRecord,
    SignatureMemoryRecord,
)
from immune.domain.recovery import DeadLetterRecord, RecoveryDrill
from immune.domain.triage import (
    ActionTask,
    ApprovalRecord,
    AuditEntry,
    CaseDecisionRecord,
    CaseLink,
    CaseOutcomeRecord,
    ControlCommandRecord,
    ReconciliationRecord,
    SuppressionRecord,
    TriagePlan,
)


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
    created_at: datetime | None = None
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    approval_ref: UUID | None = None
    approver_role: str | None = None
    evidence_version: int = 0
    canonical_state_revision: int | None = None
    finalized_at: datetime | None = None
    superseded_by_correction_id: UUID | None = None
    plan_revision_required: bool = False
    reconciliation_required: bool = False
    lot_id: str | None = None
    zone_id: str | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None
    episode_count: int = 1
    closed_at: datetime | None = None
    close_reason: str | None = None
    cooldown_until: datetime | None = None
    severity: Decimal | None = None
    priority: Decimal | None = None
    last_plan_id: UUID | None = None
    action: str | None = None
    execution_mode: str | None = None
    suppression_reason: str | None = None
    suppression_expires_at: datetime | None = None
    approval_due_at: datetime | None = None

    def canonical_dict(self) -> Mapping[str, Any]:
        """Case fields included in the canonical action log.

        ``metadata`` is deliberately excluded: it is an adapter convenience bag, not a
        decision output, and could otherwise smuggle non-deterministic values into a hash.
        """
        from immune.domain.time import format_utc

        return {
            "record_type": "case",
            "case_id": str(self.case_id),
            "run_id": self.run_id,
            "case_key": self.case_key,
            "status": self.status,
            "version": self.version,
            "primary_archetype": self.primary_archetype,
            "resolved_location_id": self.resolved_location_id,
            "parent_case_id": str(self.parent_case_id) if self.parent_case_id else None,
            "provisional_basis": self.provisional_basis,
            "first_seen": format_utc(self.first_seen) if self.first_seen else None,
            "last_seen": format_utc(self.last_seen) if self.last_seen else None,
            "evidence_version": self.evidence_version,
            "created_at": format_utc(self.created_at) if self.created_at else None,
        }

    def canonical_dict_v2(self) -> Mapping[str, Any]:
        """Finalized-scope case form including Phase 2 basis and hook fields."""
        from immune.domain.time import format_utc

        body = dict(self.canonical_dict())
        body.update(
            {
                "canonical_state_revision": self.canonical_state_revision,
                "finalized_at": format_utc(self.finalized_at) if self.finalized_at else None,
                "superseded_by_correction_id": (
                    str(self.superseded_by_correction_id)
                    if self.superseded_by_correction_id
                    else None
                ),
                "plan_revision_required": self.plan_revision_required,
                "reconciliation_required": self.reconciliation_required,
            }
        )
        if self.lot_id is not None:
            body["lot_id"] = self.lot_id
        if self.zone_id is not None:
            body["zone_id"] = self.zone_id
        if self.window_start is not None:
            body["window_start"] = format_utc(self.window_start)
        if self.window_end is not None:
            body["window_end"] = format_utc(self.window_end)
        if self.episode_count != 1:
            body["episode_count"] = self.episode_count
        if self.closed_at is not None:
            body["closed_at"] = format_utc(self.closed_at)
        if self.close_reason is not None:
            body["close_reason"] = self.close_reason
        if self.cooldown_until is not None:
            body["cooldown_until"] = format_utc(self.cooldown_until)
        if self.severity is not None:
            body["severity"] = f"{self.severity:f}"
        if self.priority is not None:
            body["priority"] = f"{self.priority:f}"
        if self.last_plan_id is not None:
            body["last_plan_id"] = str(self.last_plan_id)
        if self.action is not None:
            body["action"] = self.action
        if self.execution_mode is not None:
            body["execution_mode"] = self.execution_mode
        if self.suppression_reason is not None:
            body["suppression_reason"] = self.suppression_reason
        if self.suppression_expires_at is not None:
            body["suppression_expires_at"] = format_utc(self.suppression_expires_at)
        if self.approval_due_at is not None:
            body["approval_due_at"] = format_utc(self.approval_due_at)
        return body


@dataclass(frozen=True, slots=True)
class RunMetrics:
    run_id: str
    events_processed: int
    processing_latency_p95_ms: float
    cases_open: int
    cases_closed: int
    events_live_updated: int = 0
    finalization_lag_p50_ms: float = 0.0
    finalization_lag_p95_ms: float = 0.0
    watermark_age_seconds: float = 0.0
    correction_count: int = 0
    replay_length: int = 0
    snapshot_age_seconds: float = 0.0
    notify_fallbacks: int = 0
    open_gaps: int = 0
    dead_letter_depth: int = 0
    state_revision: int = 0
    state_hash_version: str = "twin.v2"


@dataclass(frozen=True, slots=True)
class CorrectionRecord:
    """Append-only correction audit record (Phase 2 §5.6)."""

    correction_id: UUID
    run_id: str
    trigger_event_id: UUID
    superseded_event_id: UUID | None
    reason: str
    replay_from_key: str
    replay_to_key: str
    old_state_hash: str
    new_state_hash: str
    diff_hash: str
    replay_length: int
    bound_exceeded: bool = False
    plan_revision_required: bool = False
    reconciliation_required: bool = False
    occurred_at: datetime | None = None

    def canonical_dict(self) -> Mapping[str, Any]:
        from immune.domain.time import format_utc

        return {
            "correction_id": str(self.correction_id),
            "run_id": self.run_id,
            "trigger_event_id": str(self.trigger_event_id),
            "superseded_event_id": (
                str(self.superseded_event_id) if self.superseded_event_id else None
            ),
            "reason": self.reason,
            "replay_from_key": self.replay_from_key,
            "replay_to_key": self.replay_to_key,
            "old_state_hash": self.old_state_hash,
            "new_state_hash": self.new_state_hash,
            "diff_hash": self.diff_hash,
            "replay_length": self.replay_length,
            "bound_exceeded": self.bound_exceeded,
            "plan_revision_required": self.plan_revision_required,
            "reconciliation_required": self.reconciliation_required,
            "occurred_at": format_utc(self.occurred_at) if self.occurred_at else None,
        }


@dataclass(frozen=True, slots=True)
class Cursor:
    """Opaque Query cursor position: ``(created_at, case_id)``."""

    created_at: datetime
    case_id: UUID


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

    def commit_batch(
        self,
        snapshot: StateSnapshot,
        *,
        consumer_id: str,
        run_id: str,
        last_offset: int,
    ) -> None:
        """Commit one batch's state checkpoint and cursor atomically where supported."""
        ...

    def load_cursor(self, consumer_id: str, run_id: str) -> int:
        """Return the last committed offset for a consumer (0 when absent)."""
        ...

    def save_cursor(self, consumer_id: str, run_id: str, last_offset: int) -> None:
        """Commit the consumer cursor; implementations must be monotonic."""
        ...

    def save_run_metrics(self, metrics: RunMetrics) -> None: ...

    def load_run_metrics(self, run_id: str) -> RunMetrics | None: ...


@runtime_checkable
class TwinRuntimeRepository(Protocol):
    """Phase 2 runtime store: normalized twin rows, watermark snapshot and append-only audit.

    The event log remains the source of truth. This store is a rebuildable read model plus
    the append-only correction/window records that the Query API exposes.
    """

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
        feature_windows: Sequence[Any],
        metrics: RunMetrics,
    ) -> None:
        """Persist one batch atomically where the adapter supports transactions."""
        ...

    def load_run(self, run_id: str) -> Mapping[str, Any] | None:
        """Return the latest persisted full state, including watermarks."""
        ...

    def list_corrections(
        self, run_id: str, *, after: int = 0, limit: int = 100
    ) -> Sequence[CorrectionRecord]: ...

    def list_feature_windows(
        self, run_id: str, *, after: int = 0, limit: int = 1000
    ) -> Sequence[Any]: ...

    def save_dead_letter(
        self, *, run_id: str, event_offset: int, reason_code: str, payload_sha256: bytes
    ) -> None: ...

    def dead_letter_depth(self, run_id: str) -> int: ...


@runtime_checkable
class RecoveryRepository(Protocol):
    """Phase 7 recovery ledger and dead-letter replay state."""

    def record_drill(self, drill: RecoveryDrill) -> None: ...

    def list_drills(
        self, run_id: str, *, drill_type: str | None = None, limit: int = 100
    ) -> Sequence[RecoveryDrill]: ...

    def list_dead_letters(
        self, run_id: str, *, unresolved_only: bool = False, limit: int = 100
    ) -> Sequence[DeadLetterRecord]: ...

    def resolve_dead_letter(
        self,
        run_id: str,
        dead_letter_id: int,
        *,
        resolution_code: str,
        resolved_at: datetime | None,
        last_replay_at: datetime,
        increment_attempts: bool = True,
    ) -> DeadLetterRecord: ...


@runtime_checkable
class CaseRepository(Protocol):
    def create(self, case: CaseRecord) -> CaseRecord: ...

    def get(self, case_id: UUID) -> CaseRecord | None: ...

    def get_by_key(self, run_id: str, case_key: str) -> CaseRecord | None: ...

    def update(self, case: CaseRecord, *, expected_version: int) -> CaseRecord: ...

    def list_open(self, run_id: str, *, limit: int = 100) -> Sequence[CaseRecord]: ...

    def list_cases(
        self,
        run_id: str,
        *,
        status: str | None = None,
        archetype_family: str | None = None,
        after: Cursor | None = None,
        limit: int = 20,
    ) -> Sequence[CaseRecord]: ...

    def count(self, run_id: str, *, statuses: Sequence[str] | None = None) -> int: ...

    def append_evidence(self, evidence: EvidenceCard) -> EvidenceCard:
        """Append an immutable evidence version; re-appending is rejected."""
        ...

    def has_evidence(self, case_id: UUID, version: int) -> bool: ...

    def find_evidence(
        self, case_id: UUID, obligation_id: UUID, reason_code: str
    ) -> EvidenceCard | None:
        """Find the initial evidence for an obligation, used to make replay idempotent."""
        ...

    def list_evidence(
        self, case_id: UUID, *, after_version: int = 0, limit: int = 100
    ) -> Sequence[EvidenceCard]: ...

    def record_shadow_action(self, action: ShadowAction) -> ShadowAction:
        """Record a shadow-mode intent; never reserves or consumes an approval."""
        ...

    def list_shadow_actions(self, case_id: UUID) -> Sequence[ShadowAction]: ...


@runtime_checkable
class TruthStore(Protocol):
    """Sealed ``sim_truth`` writer/reader used by the evaluation runner.

    This is an evaluation-only repository, not one of the seven engine ports. Engine roles
    never receive it and have no database grant on ``sim_truth``.
    """

    def save_run(
        self,
        *,
        run_id: str,
        scenario: str,
        seed: int,
        dataset_id: str,
        manifest_hash: str,
        split: str,
    ) -> None: ...

    def save_balances(self, rows: Sequence[PhysicalBalanceRow]) -> None: ...

    def append_mutations(self, rows: Sequence[object]) -> None: ...

    def append_injections(self, rows: Sequence[Injection]) -> None: ...

    def append_episodes(self, rows: Sequence[Episode]) -> None: ...

    def save_manifest(
        self,
        *,
        dataset_id: str,
        run_id: str,
        manifest_hash: str,
        manifest: str,
    ) -> None: ...

    def load_episodes(self, run_id: str) -> Sequence[Episode]: ...

    def load_injections(self, run_id: str) -> Sequence[Injection]: ...


@runtime_checkable
class DetectionAlarmRepository(Protocol):
    """Immutable Phase 4 alarm store and active detector read model."""

    def save_alarm(self, alarm: DetectionAlarm) -> DetectionAlarm:
        """Persist an immutable alarm; an identical alarm is idempotent."""
        ...

    def get_alarm(self, alarm_id: UUID) -> DetectionAlarm | None: ...

    def list_alarms(
        self, run_id: str, *, after: int = 0, limit: int = 100, family: str | None = None
    ) -> Sequence[DetectionAlarm]: ...

    def list_artifacts(self, family: str | None = None) -> Sequence[ArtifactManifest]: ...

    def get_artifact(self, artifact_id: str) -> ArtifactManifest | None: ...

    def save_artifact(self, manifest: ArtifactManifest) -> ArtifactManifest: ...

    def active_artifact(self, family: str, scope: str = "run") -> RegistryEntry | None: ...

    def promote(
        self,
        *,
        family: str,
        scope: str,
        artifact_id: str,
        version: str,
        reason_code: str,
        actor_role: str,
        at: datetime,
    ) -> RegistryEntry: ...

    def promote_record(self, record: PromotionRecord) -> PromotionRecord: ...

    def list_promotions(
        self, family: str | None = None, scope: str = "run"
    ) -> Sequence[PromotionRecord]: ...


@runtime_checkable
class TriageRepository(Protocol):
    """Phase 5 plans, approvals, tasks, outcomes and control-saga records.

    Historical records are immutable. Commands and tasks use explicit state transitions;
    approval reservations are single-use.
    """

    def next_event_seq(self, run_id: str, source_id: str) -> int: ...

    def save_plan(self, plan: TriagePlan) -> TriagePlan: ...

    def get_plan(self, plan_id: UUID) -> TriagePlan | None: ...

    def latest_plan(self, run_id: str, shift_key: str) -> TriagePlan | None: ...

    def list_plans(
        self, run_id: str, *, after: int = 0, limit: int = 20
    ) -> Sequence[TriagePlan]: ...

    def save_approval(self, approval: ApprovalRecord) -> ApprovalRecord: ...

    def get_approval(self, approval_id: UUID) -> ApprovalRecord | None: ...

    def list_approvals(
        self,
        run_id: str,
        *,
        case_id: UUID | None = None,
        after: int = 0,
        limit: int = 100,
    ) -> Sequence[ApprovalRecord]: ...

    def save_command(self, command: ControlCommandRecord) -> ControlCommandRecord: ...

    def get_command(self, command_id: UUID) -> ControlCommandRecord | None: ...

    def list_commands(
        self,
        run_id: str,
        *,
        states: Sequence[str] | None = None,
        after: int = 0,
        limit: int = 100,
    ) -> Sequence[ControlCommandRecord]: ...

    def reserve_approval(
        self, approval_id: UUID, command_id: UUID, *, reserved_at: datetime
    ) -> None: ...

    def consume_approval(self, approval_id: UUID, *, consumed_at: datetime) -> None: ...

    def approval_reservation(self, approval_id: UUID) -> Mapping[str, Any] | None: ...

    def save_outcome(self, outcome: CaseOutcomeRecord) -> CaseOutcomeRecord: ...

    def get_outcome(self, case_id: UUID) -> CaseOutcomeRecord | None: ...

    def list_outcomes(self, run_id: str, *, limit: int = 100) -> Sequence[CaseOutcomeRecord]: ...

    def save_task(self, task: ActionTask) -> ActionTask: ...

    def update_task(self, task: ActionTask) -> ActionTask: ...

    def list_tasks(self, case_id: UUID) -> Sequence[ActionTask]: ...

    def save_suppression(self, suppression: SuppressionRecord) -> SuppressionRecord: ...

    def list_suppressions(
        self, run_id: str, *, limit: int = 100
    ) -> Sequence[SuppressionRecord]: ...

    def save_reconciliation(self, record: ReconciliationRecord) -> ReconciliationRecord: ...

    def update_reconciliation(self, record: ReconciliationRecord) -> ReconciliationRecord: ...

    def get_reconciliation(self, reconciliation_id: UUID) -> ReconciliationRecord | None: ...

    def list_reconciliations(
        self, run_id: str, *, limit: int = 100
    ) -> Sequence[ReconciliationRecord]: ...

    def save_link(self, link: CaseLink) -> CaseLink: ...

    def list_links(self, case_id: UUID) -> Sequence[CaseLink]: ...

    def save_decision(self, decision: CaseDecisionRecord) -> CaseDecisionRecord: ...

    def get_decision(self, run_id: str, idempotency_key: str) -> CaseDecisionRecord | None: ...


@runtime_checkable
class LearningRepository(Protocol):
    """Phase 6 learning state.

    Append-only records (credit, audit label, candidate, retirement) reject changes. Mutable
    aggregates carry ``expected_version`` and reject stale writes. Active artifacts remain in
    the Phase 4 registry; learning only records decisions that point at them.
    """

    def save_fitness(
        self, record: FitnessRecord, *, expected_version: int | None = None
    ) -> FitnessRecord: ...

    def get_fitness(self, run_id: str, family: str, artifact_id: str) -> FitnessRecord | None: ...

    def list_fitness(self, run_id: str) -> Sequence[FitnessRecord]: ...

    def save_credit(self, record: CreditRecord) -> CreditRecord: ...

    def list_credits(self, run_id: str, *, limit: int = 1000) -> Sequence[CreditRecord]: ...

    def credits_for_outcome(self, outcome_id: UUID) -> Sequence[CreditRecord]: ...

    def save_memory(
        self, record: SignatureMemoryRecord, *, expected_version: int | None = None
    ) -> SignatureMemoryRecord: ...

    def get_memory(
        self,
        run_id: str,
        archetype_family: str,
        sku_family: str,
        zone_key: str,
        shift_type: str,
        detector_family: str,
    ) -> SignatureMemoryRecord | None: ...

    def list_memory(self, run_id: str, *, limit: int = 100) -> Sequence[SignatureMemoryRecord]: ...

    def save_calibration(self, rows: Sequence[CalibrationStat]) -> Sequence[CalibrationStat]: ...

    def list_calibration(
        self, run_id: str, family: str | None = None
    ) -> Sequence[CalibrationStat]: ...

    def save_audit_sample(self, record: AuditSampleRecord) -> AuditSampleRecord: ...

    def get_audit_sample(self, sample_id: UUID) -> AuditSampleRecord | None: ...

    def list_audit_samples(
        self, run_id: str, *, shift_key: str | None = None, limit: int = 1000
    ) -> Sequence[AuditSampleRecord]: ...

    def update_audit_sample_status(
        self, sample_id: UUID, *, status: str, label_id: UUID | None = None
    ) -> AuditSampleRecord: ...

    def save_audit_label(self, record: AuditLabelRecord) -> AuditLabelRecord: ...

    def list_audit_labels(
        self, run_id: str, *, shift_key: str | None = None, limit: int = 1000
    ) -> Sequence[AuditLabelRecord]: ...

    def get_audit_label_for_sample(self, sample_id: UUID) -> AuditLabelRecord | None: ...

    def save_checkpoint(self, record: CheckpointRecord) -> CheckpointRecord: ...

    def get_checkpoint(self, checkpoint_id: UUID) -> CheckpointRecord | None: ...

    def find_checkpoint(self, run_id: str, simulated_day: date) -> CheckpointRecord | None: ...

    def update_checkpoint(self, record: CheckpointRecord) -> CheckpointRecord: ...

    def list_checkpoints(self, run_id: str, *, limit: int = 100) -> Sequence[CheckpointRecord]: ...

    def save_candidate(self, record: CandidateRecord) -> CandidateRecord: ...

    def list_candidates(self, checkpoint_id: UUID) -> Sequence[CandidateRecord]: ...

    def save_family_state(
        self, record: FamilyStateRecord, *, expected_version: int
    ) -> FamilyStateRecord: ...

    def get_family_state(self, run_id: str, family: str) -> FamilyStateRecord | None: ...

    def list_family_states(self, run_id: str) -> Sequence[FamilyStateRecord]: ...

    def save_retirement(self, record: RetirementRecord) -> RetirementRecord: ...

    def list_retirements(
        self, run_id: str, family: str | None = None
    ) -> Sequence[RetirementRecord]: ...


@runtime_checkable
class AuditRepository(Protocol):
    """Append-only audit hash chain (architecture §11.1)."""

    def append(
        self,
        *,
        run_id: str,
        event_type: str,
        actor_role: str,
        payload: Mapping[str, Any],
        occurred_at: datetime,
    ) -> AuditEntry: ...

    def list_entries(
        self, run_id: str, *, after_seq: int = 0, limit: int = 100
    ) -> Sequence[AuditEntry]: ...

    def verify(self, run_id: str) -> bool: ...

    def head_hash(self, run_id: str) -> str | None: ...


@runtime_checkable
class AuditAnchorRepository(Protocol):
    """Append-only audit anchor ledger (Phase 8, ADR-0034)."""

    def append(self, record: AnchorRecord) -> AnchorRecord: ...

    def latest(self, run_id: str) -> AnchorRecord | None: ...

    def list_anchors(self, run_id: str, *, limit: int = 100) -> Sequence[AnchorRecord]: ...


@runtime_checkable
class SecretProvider(Protocol):
    """Resolve a named secret without exposing it in logs or problem details.

    Implementations must fail closed: a missing required secret raises
    :class:`MissingSecretError`.
    """

    def get(self, name: str) -> str | None: ...

    def require(self, name: str) -> str: ...


@runtime_checkable
class EventSubmitter(Protocol):
    """Submit one canonical event through the gateway path (scenario player)."""

    def submit(self, event: EventPayload) -> bool:
        """Return ``True`` when the event was accepted and ``False`` for a duplicate."""
        ...


@runtime_checkable
class ControlEventSink(Protocol):
    """The control writer's event-log path.

    The public gateway cannot set the control binding hashes; this sink writes them next to
    the control event so ``ingestion.enforce_control_approval()`` can verify the action.
    """

    def append_control(
        self, event: EventPayload, *, target_hash: bytes, parameters_hash: bytes
    ) -> AppendResult: ...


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

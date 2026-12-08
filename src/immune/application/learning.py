"""Phase 6 learning use cases: labels, fitness, memory, checkpoints and audits.

The service consumes existing ``CaseOutcomeRecord`` labels. It never imports the evaluation
harness or truth store, never writes stock, never creates approvals or tasks, and never
promotes an artifact without a checkpoint decision. Active artifacts live in the Phase 4
registry; learning records point at them and never mutate them.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from threading import RLock
from time import perf_counter
from typing import Any
from uuid import UUID, uuid5

from immune.application.detection import ArtifactRegistry
from immune.application.ports import (
    AuditRepository,
    CaseRecord,
    CaseRepository,
    Clock,
    LearningRepository,
    TriageRepository,
)
from immune.domain.cases import EvidenceCard
from immune.domain.detection import ArtifactManifest
from immune.domain.errors import ContractViolation
from immune.domain.events import OutcomeKind
from immune.domain.ids import (
    AUDIT_LABEL_NAMESPACE,
    CREDIT_NAMESPACE,
    RETIREMENT_NAMESPACE,
    validate_run_id,
)
from immune.domain.learning import (
    SCALE,
    ZERO,
    AuditFrameLocation,
    AuditLabelRecord,
    AuditSampleRecord,
    AuditSampleStatus,
    CandidateDecision,
    CandidateReason,
    CandidateRecord,
    CheckpointRecord,
    CheckpointStatus,
    Contributor,
    CreditRecord,
    CreditRole,
    FamilyState,
    FamilyStateRecord,
    FitnessRecord,
    IPWEstimate,
    LearningMode,
    LearningPolicy,
    MemoryApplication,
    RetirementAction,
    RetirementRecord,
    SignatureMemoryRecord,
    attribute_credits,
    canonical_hash,
    count_fitness,
)
from immune.domain.triage import (
    AuditEventType,
    CaseOutcomeRecord,
    CostPolicy,
    TriagePolicy,
    ValuationPolicy,
)
from immune.memory.audit import (
    AuditObservation,
    audit_budget_samples,
    audit_sample_id_for,
    due_at_for,
    ipw_estimate,
    plan_audits,
)
from immune.memory.candidates import (
    ShadowLabel,
    candidate_id_for,
    checkpoint_id_for,
    gate_candidate,
    generate_mutations,
    shadow_evaluate,
)
from immune.memory.fitness import update_calibration, update_fitness
from immune.memory.signature import apply_memory_outcome, memory_application, memory_key_for
from immune.observability.logging import get_logger
from immune.observability.metrics import (
    LEARNING_AUDIT_COVERAGE,
    LEARNING_AUDIT_SAMPLES,
    LEARNING_CANDIDATES,
    LEARNING_CHECKPOINT_SECONDS,
    LEARNING_CHECKPOINTS,
    LEARNING_FITNESS_UPDATES,
    LEARNING_IPW_RECALL,
    LEARNING_LABEL_SECONDS,
    LEARNING_LABELS,
    LEARNING_MEMORY_LOOKUP_SECONDS,
    LEARNING_MEMORY_UPDATES,
    LEARNING_PROMOTIONS,
    LEARNING_RETIREMENTS,
    LEARNING_TRUTH_REJECTED,
)

LEARNING_CREDIT_COST = "false_alarm_cents"

logger = get_logger("immune.learning")


@dataclass(frozen=True, slots=True)
class LabelResult:
    outcome_id: UUID
    credits: tuple[CreditRecord, ...]
    fitness: tuple[FitnessRecord, ...]
    memory: SignatureMemoryRecord | None
    attributed: bool
    censored: bool = False


@dataclass(frozen=True, slots=True)
class CensoringReport:
    run_id: str
    open_cases: int
    censored: int
    labelled: int
    ages_hours: tuple[int, ...]
    at_risk_hours: tuple[int, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "open_cases": self.open_cases,
            "censored": self.censored,
            "labelled": self.labelled,
            "ages_hours": list(self.ages_hours),
            "at_risk_hours": list(self.at_risk_hours),
        }


@dataclass(frozen=True, slots=True)
class AuditReport:
    run_id: str
    shift_key: str
    estimate: IPWEstimate
    coverage: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "shift_key": self.shift_key,
            "coverage": dict(self.coverage),
            "ipw": self.estimate.canonical_dict(),
        }


def _utc_midnight(value: datetime) -> datetime:
    return value.astimezone(UTC)


class LearningService:
    def __init__(
        self,
        *,
        repository: LearningRepository,
        case_repository: CaseRepository,
        triage_repository: TriageRepository,
        audit_repository: AuditRepository,
        artifact_registry: ArtifactRegistry | None,
        clock: Clock,
        policy: LearningPolicy,
        triage_policy: TriagePolicy,
        cost_policy: CostPolicy,
        valuation_policy: ValuationPolicy,
        mode: LearningMode | None = None,
    ) -> None:
        self._repository = repository
        self._cases = case_repository
        self._triage = triage_repository
        self._audit = audit_repository
        self._registry = artifact_registry
        self._clock = clock
        self._policy = policy
        self._triage_policy = triage_policy
        self._cost_policy = cost_policy
        self._valuation = valuation_policy
        self._mode = mode or policy.mode
        self._checkpoint_lock = RLock()

    # ------------------------------------------------------------------ mode
    @property
    def mode(self) -> LearningMode:
        return self._mode

    @property
    def policy(self) -> LearningPolicy:
        return self._policy

    def set_mode(self, mode: LearningMode) -> None:
        self._mode = mode
        self._policy = self._policy.with_mode(mode)

    def enabled(self) -> bool:
        return self._mode is LearningMode.LEARNING

    # ------------------------------------------------------------------ labels
    def record_label(self, outcome: CaseOutcomeRecord) -> LabelResult:
        started = perf_counter()
        source = outcome.source.value
        if source not in self._policy.labels.sources or source in self._policy.labels.reject:
            LEARNING_TRUTH_REJECTED.inc()
            LEARNING_LABELS.labels(source, "unknown", "rejected").inc()
            raise ContractViolation("learning labels must be human or sim_operator")
        existing = self._repository.credits_for_outcome(outcome.outcome_id)
        if existing:
            LEARNING_LABELS.labels(source, outcome.outcome.value, "duplicate").inc()
            return LabelResult(
                outcome_id=outcome.outcome_id,
                credits=tuple(existing),
                fitness=tuple(self._repository.list_fitness(outcome.run_id)),
                memory=None,
                attributed=any(row.role is CreditRole.HIGHEST_PI for row in existing),
            )
        case = self._cases.get(outcome.case_id)
        if case is None:
            raise ContractViolation("learning label references a missing case")
        evidence_rows = self._deduplicated_evidence(case.case_id)
        contributors = self._contributors(evidence_rows)
        awards = attribute_credits(contributors, outcome.outcome)
        if not awards:
            LEARNING_LABELS.labels(source, outcome.outcome.value, "unattributed").inc()
            return LabelResult(
                outcome_id=outcome.outcome_id,
                credits=(),
                fitness=(),
                memory=None,
                attributed=False,
            )
        value_cents, false_cents = self._case_value(case, evidence_rows)
        credits: list[CreditRecord] = []
        fitness_rows: list[FitnessRecord] = []
        for award in awards:
            credit = CreditRecord(
                credit_id=uuid5(
                    CREDIT_NAMESPACE,
                    f"{outcome.outcome_id}:{award.family}:{award.artifact_id}:{award.role.value}",
                ),
                run_id=outcome.run_id,
                case_id=outcome.case_id,
                outcome_id=outcome.outcome_id,
                family=award.family,
                artifact_id=award.artifact_id,
                role=award.role,
                probability=award.probability,
                score=next(
                    (
                        item.score
                        for item in contributors
                        if item.family == award.family and item.artifact_id == award.artifact_id
                    ),
                    None,
                ),
                outcome=award.outcome,
                credit_kind=award.credit_kind,
                weight=award.weight,
                attribution_rule=self._policy.fitness.attribution,
                recorded_at=outcome.recorded_at,
                value_at_risk_cents=value_cents if award.role is CreditRole.HIGHEST_PI else 0,
                false_positive_cents=(false_cents if award.role is CreditRole.HIGHEST_PI else 0),
            )
            credits.append(self._repository.save_credit(credit))
            if award.role is CreditRole.HIGHEST_PI:
                current = self._repository.get_fitness(
                    outcome.run_id, award.family, award.artifact_id
                )
                updated = update_fitness(
                    current,
                    award,
                    run_id=outcome.run_id,
                    value_at_risk_cents=value_cents,
                    false_positive_cents=false_cents,
                    at=outcome.recorded_at,
                )
                if updated is not current:
                    saved = self._repository.save_fitness(
                        updated,
                        expected_version=current.version if current is not None else None,
                    )
                    fitness_rows.append(saved)
                    LEARNING_FITNESS_UPDATES.labels(award.family, award.credit_kind.value).inc()
                calibration = self._repository.list_calibration(outcome.run_id, award.family)
                updated_calibration = update_calibration(
                    calibration,
                    run_id=outcome.run_id,
                    family=award.family,
                    artifact_id=award.artifact_id,
                    probability=award.probability,
                    positive=outcome.outcome is OutcomeKind.CONFIRMED,
                )
                self._repository.save_calibration((updated_calibration,))

        memory: SignatureMemoryRecord | None = None
        if self.enabled() and self._policy.memory.enabled and credits:
            winner = next(row for row in credits if row.role is CreditRole.HIGHEST_PI)
            key = memory_key_for(
                run_id=outcome.run_id,
                archetype_family=case.primary_archetype,
                sku_family=self._sku_family(case),
                zone_key=case.zone_id or self._location_of(evidence_rows),
                shift_type=self._shift_type_for(case) or "unknown",
                detector_family=winner.family,
            )
            current_memory = self._repository.get_memory(
                key.run_id,
                key.archetype_family,
                key.sku_family,
                key.zone_key,
                key.shift_type,
                key.detector_family,
            )
            updated_memory = apply_memory_outcome(
                current_memory,
                key=key,
                outcome=outcome.outcome,
                outcome_id=outcome.outcome_id,
                case_id=outcome.case_id,
                at=outcome.recorded_at,
                policy=self._policy.memory,
            )
            if current_memory is not None:
                updated_memory = replace(updated_memory, version=current_memory.version + 1)
            memory = self._repository.save_memory(
                updated_memory,
                expected_version=current_memory.version if current_memory is not None else None,
            )
            LEARNING_MEMORY_UPDATES.labels(key.archetype_family).inc()
        result = "applied" if credits else "unattributed"
        LEARNING_LABELS.labels(source, outcome.outcome.value, result).inc()
        logger.info(
            "learning_label_applied",
            extra={
                "run_id": outcome.run_id,
                "outcome_id": str(outcome.outcome_id),
                "source": source,
                "outcome": outcome.outcome.value,
                "result": result,
                "family": credits[0].family if credits else None,
            },
        )
        self._audit_event(
            run_id=outcome.run_id,
            event_type=AuditEventType.LEARNING_LABEL,
            payload={
                "outcome_id": str(outcome.outcome_id),
                "case_id": str(outcome.case_id),
                "outcome": outcome.outcome.value,
                "source": source,
                "family": credits[0].family if credits else None,
                "attribution_rule": self._policy.fitness.attribution,
            },
            actor_role="learning",
            at=outcome.recorded_at,
        )
        LEARNING_LABEL_SECONDS.observe(perf_counter() - started)
        return LabelResult(
            outcome_id=outcome.outcome_id,
            credits=tuple(credits),
            fitness=tuple(fitness_rows),
            memory=memory,
            attributed=bool(credits),
        )

    def memory_for_case(
        self,
        case: CaseRecord,
        evidence: EvidenceCard | None,
        *,
        shift_type: str,
        at: datetime | None = None,
    ) -> MemoryApplication | None:
        if not self.enabled() or not self._policy.memory.enabled:
            return None
        started = perf_counter()
        key = memory_key_for(
            run_id=case.run_id,
            archetype_family=case.primary_archetype,
            sku_family=self._sku_family(case),
            zone_key=case.zone_id or (evidence.location_id if evidence else None),
            shift_type=(
                shift_type
                if shift_type and shift_type != "unknown"
                else self._shift_type_for(case) or "unknown"
            ),
            detector_family=evidence.detector_family if evidence else None,
        )
        record = self._repository.get_memory(
            key.run_id,
            key.archetype_family,
            key.sku_family,
            key.zone_key,
            key.shift_type,
            key.detector_family,
        )
        LEARNING_MEMORY_LOOKUP_SECONDS.observe(perf_counter() - started)
        if record is None:
            return None
        return memory_application(record, self._policy.memory)

    # ------------------------------------------------------------------ fitness
    def fitness_report(self, run_id: str) -> list[dict[str, Any]]:
        validate_run_id(run_id)
        rows = []
        for record in self._repository.list_fitness(run_id):
            rows.append(
                {
                    "run_id": record.run_id,
                    "family": record.family,
                    "artifact_id": record.artifact_id,
                    "tp": record.tp,
                    "fp": record.fp,
                    "support": record.support,
                    "excluded": record.excluded,
                    "excluded_inconclusive": record.excluded_inconclusive,
                    "excluded_duplicate": record.excluded_duplicate,
                    "excluded_superseded": record.excluded_superseded,
                    "value_tp_cents": record.value_tp_cents,
                    "value_fp_cents": record.value_fp_cents,
                    "fitness": f"{record.fitness(self._policy.fitness):f}",
                    "cost_fitness": f"{record.cost_fitness(self._policy.fitness):f}",
                    "last_label_at": (
                        record.last_label_at.isoformat().replace("+00:00", "Z")
                        if record.last_label_at
                        else None
                    ),
                    "version": record.version,
                }
            )
        return rows

    # ------------------------------------------------------------------ censoring
    def censoring_report(self, run_id: str, *, at: datetime) -> CensoringReport:
        validate_run_id(run_id)
        open_cases = list(self._cases.list_open(run_id, limit=10_000))
        labelled = len(
            {row.outcome_id for row in self._repository.list_credits(run_id, limit=100_000)}
        )
        ages: list[int] = []
        at_risk: list[int] = []
        censored = 0
        for case in open_cases:
            if self._triage.get_outcome(case.case_id) is not None:
                continue
            censored += 1
            started = case.first_seen or case.created_at or at
            age = max(0, int((at - started).total_seconds() // 3600))
            ages.append(age)
            at_risk.append(max(0, int((at - started).total_seconds() // 60)))
        return CensoringReport(
            run_id=run_id,
            open_cases=len(open_cases),
            censored=censored,
            labelled=labelled,
            ages_hours=tuple(sorted(ages)),
            at_risk_hours=tuple(sorted(at_risk)),
        )

    # ------------------------------------------------------------------ checkpoints
    def latest_boundary(self, at: datetime) -> tuple[date, datetime]:
        boundary_time = self._policy.checkpoint.boundary_time
        candidate = datetime.combine(at.date(), boundary_time, tzinfo=UTC)
        if at < candidate:
            candidate -= timedelta(days=1)
        return candidate.date(), candidate

    def checkpoint_due(self, *, at: datetime, watermark: datetime) -> bool:
        _, boundary = self.latest_boundary(at)
        return self.enabled() and watermark >= boundary + self._triage_policy.allowed_lateness

    def plan_checkpoint(
        self,
        run_id: str,
        *,
        at: datetime,
        watermark: datetime,
    ) -> CheckpointRecord | None:
        validate_run_id(run_id)
        if not self.enabled():
            return None
        simulated_day, boundary = self.latest_boundary(at)
        if watermark < boundary + self._triage_policy.allowed_lateness:
            return None
        with self._checkpoint_lock:
            existing = self._repository.find_checkpoint(run_id, simulated_day)
            if existing is not None:
                if existing.status is CheckpointStatus.PENDING:
                    # Resume a checkpoint interrupted after insert; candidate/candidate and
                    # promotion writes are idempotent, so a crash cannot double-promote.
                    return self._run_checkpoint(existing, at=at)
                return existing
            window_start = boundary - timedelta(days=self._policy.checkpoint.window_days)
            checkpoint = CheckpointRecord(
                checkpoint_id=checkpoint_id_for(run_id, simulated_day),
                run_id=run_id,
                simulated_day=simulated_day,
                status=CheckpointStatus.PENDING,
                window_start=window_start,
                window_end=boundary,
                seed=self._policy.checkpoint.seed,
                config_hash=self._policy.config_hash
                or canonical_hash(self._policy.canonical_dict()),
                policy_version=self._policy.policy_version,
                created_at=at,
            )
            checkpoint = self._repository.save_checkpoint(checkpoint)
            started = perf_counter()
            try:
                completed = self._run_checkpoint(checkpoint, at=at)
            except Exception as exc:
                LEARNING_CHECKPOINTS.labels("failed").inc()
                self._repository.update_checkpoint(
                    replace(
                        checkpoint,
                        status=CheckpointStatus.FAILED,
                        completed_at=at,
                        failure_reason=type(exc).__name__,
                    )
                )
                self._audit_event(
                    run_id=run_id,
                    event_type=AuditEventType.LEARNING_CHECKPOINT,
                    payload={
                        "checkpoint_id": str(checkpoint.checkpoint_id),
                        "status": "failed",
                        "reason": type(exc).__name__,
                    },
                    actor_role="learning",
                    at=at,
                )
                raise
            LEARNING_CHECKPOINT_SECONDS.observe(perf_counter() - started)
            LEARNING_CHECKPOINTS.labels(completed.status.value).inc()
            return completed

    def _run_checkpoint(self, checkpoint: CheckpointRecord, *, at: datetime) -> CheckpointRecord:
        credits = [
            credit
            for credit in self._repository.list_credits(checkpoint.run_id, limit=100_000)
            if checkpoint.window_start <= credit.recorded_at <= checkpoint.window_end
            and credit.role is CreditRole.HIGHEST_PI
        ]
        candidates: list[CandidateRecord] = []
        summaries: list[dict[str, Any]] = []
        promoted_families: list[str] = []
        if self._registry is None:
            completed = replace(
                checkpoint,
                status=CheckpointStatus.SKIPPED,
                completed_at=at,
                summary={"reason": "registry_not_configured"},
            )
            return self._repository.update_checkpoint(completed)
        for family in self._policy.checkpoint.candidate_families:
            try:
                entry = self._registry.active(family)
            except ValueError:
                summaries.append(
                    {
                        "family": family,
                        "decision": CandidateDecision.SKIPPED.value,
                        "reason": CandidateReason.NO_ACTIVE_ARTIFACT.value,
                    }
                )
                continue
            state = self._repository.get_family_state(checkpoint.run_id, family)
            if state is not None and state.state is FamilyState.RETIRED:
                summaries.append(
                    {
                        "family": family,
                        "decision": CandidateDecision.SKIPPED.value,
                        "reason": CandidateReason.FAMILY_RETIRED.value,
                    }
                )
                continue
            base = self._registry.manifest(entry.artifact_id)
            base_threshold = self._threshold(base)
            family_credits = [credit for credit in credits if credit.family == family]
            labels = [
                ShadowLabel(
                    score=credit.score if credit.score is not None else credit.probability,
                    positive=credit.outcome is OutcomeKind.CONFIRMED,
                    value_at_risk_cents=credit.value_at_risk_cents,
                    false_positive_cents=credit.false_positive_cents,
                )
                for credit in family_credits
            ]
            fitness_record = self._repository.get_fitness(
                checkpoint.run_id, family, entry.artifact_id
            )
            active_fitness = (
                fitness_record.fitness(self._policy.fitness)
                if fitness_record is not None
                else count_fitness(
                    0,
                    0,
                    prior_tp=self._policy.fitness.prior_tp,
                    prior_fp=self._policy.fitness.prior_fp,
                )
            )
            active_support = fitness_record.support if fitness_record is not None else 0

            def factory(
                threshold: Decimal,
                seed: int,
                *,
                base: ArtifactManifest = base,
                family: str = family,
            ) -> ArtifactManifest:
                params = dict(base.params)
                params["threshold"] = f"{threshold:f}"
                return ArtifactManifest(
                    family=family,
                    version=f"{base.version}.cand-{seed % 100000:05d}",
                    scope=base.scope,
                    params=params,
                    preprocessing=base.preprocessing,
                    calibration=base.calibration,
                    feature_schema_version=base.feature_schema_version,
                    training_manifest_hash=canonical_hash(
                        {"checkpoint": str(checkpoint.checkpoint_id), "seed": seed}
                    ),
                    training_split="learning_window",
                    code_version="phase6",
                    dependency_lock_hash=canonical_hash(
                        {
                            "policy": self._policy.config_hash
                            or canonical_hash(self._policy.canonical_dict())
                        }
                    ),
                )

            mutations = generate_mutations(
                run_id=checkpoint.run_id,
                day=checkpoint.simulated_day,
                family=family,
                base_artifact_id=entry.artifact_id,
                base_threshold=base_threshold,
                policy_version=self._policy.policy_version,
                policy=self._policy.checkpoint,
                manifest_factory=factory,
            )
            family_candidates: list[CandidateRecord] = []
            for mutation in mutations:
                manifest = factory(mutation.threshold, mutation.seed)
                self._registry.register(manifest)
                started = perf_counter()
                metrics = shadow_evaluate(
                    labels,
                    threshold=mutation.threshold,
                    prior_tp=self._policy.fitness.prior_tp,
                    prior_fp=self._policy.fitness.prior_fp,
                    cost_prior_cents=self._policy.fitness.cost_prior_cents,
                    compute_seconds=Decimal("0"),
                )
                elapsed = Decimal(str(round(perf_counter() - started, 6)))
                metrics = replace(metrics, compute_seconds=elapsed)
                decision, reason = gate_candidate(
                    metrics,
                    policy=self._policy.checkpoint,
                    active_fitness=active_fitness,
                    active_support=active_support,
                )
                candidate = CandidateRecord(
                    candidate_id=candidate_id_for(
                        checkpoint.checkpoint_id, family, mutation.candidate_artifact_id
                    ),
                    checkpoint_id=checkpoint.checkpoint_id,
                    run_id=checkpoint.run_id,
                    family=family,
                    base_artifact_id=entry.artifact_id,
                    candidate_artifact_id=mutation.candidate_artifact_id,
                    mutation=mutation.canonical_dict(),
                    seed=mutation.seed,
                    support=metrics.support,
                    fitness=metrics.fitness,
                    cost_fitness=metrics.cost_fitness,
                    false_positive_rate=metrics.false_positive_rate,
                    compute_seconds=metrics.compute_seconds,
                    decision=decision,
                    reason_code=reason,
                )
                family_candidates.append(self._repository.save_candidate(candidate))
                LEARNING_CANDIDATES.labels(family, decision.value, reason.value).inc()
                candidates.append(candidate)
            passing = [
                row for row in family_candidates if row.decision is CandidateDecision.PROMOTED
            ]
            if passing:
                best = sorted(
                    passing,
                    key=lambda row: (
                        -row.fitness,
                        -row.cost_fitness,
                        row.false_positive_rate,
                        row.candidate_artifact_id,
                    ),
                )[0]
                manifest = self._registry.manifest(best.candidate_artifact_id)
                try:
                    self._registry.promote(
                        family=family,
                        artifact_id=best.candidate_artifact_id,
                        version=manifest.version,
                        reason_code="learning_checkpoint",
                        actor_role="system",
                        at=at,
                        expected_previous=entry.artifact_id,
                    )
                except Exception:
                    # A later family failure must not leave an earlier family promoted.
                    for previous in promoted_families:
                        with suppress(Exception):
                            self._registry.rollback(family=previous, at=at)
                    raise
                promoted_families.append(family)
                summaries.append(
                    {
                        "family": family,
                        "decision": CandidateDecision.PROMOTED.value,
                        "reason": CandidateReason.PASSED.value,
                        "candidate_id": str(best.candidate_id),
                        "artifact_id": best.candidate_artifact_id,
                        "fitness": f"{best.fitness:f}",
                    }
                )
            else:
                summaries.append(
                    {
                        "family": family,
                        "decision": CandidateDecision.SKIPPED.value,
                        "reason": (
                            family_candidates[0].reason_code.value
                            if family_candidates
                            else CandidateReason.NO_ACTIVE_ARTIFACT.value
                        ),
                        "support": active_support,
                    }
                )
        status = CheckpointStatus.COMPLETED if candidates else CheckpointStatus.SKIPPED
        completed = replace(
            checkpoint,
            status=status,
            candidates_evaluated=len(candidates),
            summary={
                "families": summaries,
                "promoted": promoted_families,
                "policy_hash": self._policy.config_hash
                or canonical_hash(self._policy.canonical_dict()),
            },
            completed_at=at,
        )
        completed = self._repository.update_checkpoint(completed)
        logger.info(
            "learning_checkpoint_completed",
            extra={
                "run_id": checkpoint.run_id,
                "checkpoint_id": str(checkpoint.checkpoint_id),
                "status": completed.status.value,
                "candidates": completed.candidates_evaluated,
                "promoted": len(promoted_families),
            },
        )
        self._audit_event(
            run_id=checkpoint.run_id,
            event_type=AuditEventType.LEARNING_CHECKPOINT,
            payload={
                "checkpoint_id": str(checkpoint.checkpoint_id),
                "simulated_day": checkpoint.simulated_day.isoformat(),
                "status": completed.status.value,
                "candidates": completed.candidates_evaluated,
                "promoted": len(promoted_families),
            },
            actor_role="learning",
            at=at,
        )
        return completed

    # ------------------------------------------------------------------ rollback
    def rollback_checkpoint(
        self,
        run_id: str,
        checkpoint_id: UUID,
        *,
        actor_role: str,
        idempotency_key: str,
        at: datetime | None = None,
    ) -> dict[str, Any]:
        validate_run_id(run_id)
        if actor_role != "manager":
            raise ContractViolation("checkpoint rollback requires a manager role")
        if self._registry is None:
            raise ContractViolation("artifact registry is not configured")
        when = at or self._clock.now()
        checkpoint = self._repository.get_checkpoint(checkpoint_id)
        if checkpoint is None or checkpoint.run_id != run_id:
            raise ContractViolation("checkpoint does not exist")
        if checkpoint.status is not CheckpointStatus.COMPLETED:
            raise ContractViolation("only a completed checkpoint can be rolled back")
        candidates = self._repository.list_candidates(checkpoint_id)
        promoted = sorted(
            {
                row.family: row for row in candidates if row.decision is CandidateDecision.PROMOTED
            }.values(),
            key=lambda row: row.family,
        )
        if not promoted:
            raise ContractViolation("checkpoint promoted no candidates")
        existing = self._find_audit_payload(run_id, "rollback_key", idempotency_key)
        if existing is not None:
            if existing.get("checkpoint_id") != str(checkpoint_id):
                raise ContractViolation("idempotency key reused for another checkpoint")
            return existing
        restored: list[dict[str, str]] = []
        for row in promoted:
            entry = self._registry.rollback(family=row.family, at=when)
            restored.append({"family": row.family, "artifact_id": entry.artifact_id})
            LEARNING_PROMOTIONS.labels(row.family, "rollback").inc()
        payload = {
            "run_id": run_id,
            "checkpoint_id": str(checkpoint_id),
            "rollback_key": idempotency_key,
            "restored": restored,
        }
        logger.info(
            "learning_checkpoint_rolled_back",
            extra={
                "run_id": run_id,
                "checkpoint_id": str(checkpoint_id),
                "restored": len(restored),
            },
        )
        self._audit_event(
            run_id=run_id,
            event_type=AuditEventType.LEARNING_ROLLBACK,
            payload=payload,
            actor_role=actor_role,
            at=when,
        )
        return payload

    # ------------------------------------------------------------------ retirement
    def maybe_retire(
        self, run_id: str, family: str, *, at: datetime | None = None
    ) -> FamilyStateRecord | None:
        validate_run_id(run_id)
        when = at or self._clock.now()
        state = self._repository.get_family_state(run_id, family)
        if state is not None and state.state is FamilyState.RETIRED:
            return state
        rows = [row for row in self._repository.list_fitness(run_id) if row.family == family]
        support = sum(row.support for row in rows)
        tp = sum(row.tp for row in rows)
        retirement = self._policy.checkpoint.retirement
        if support < retirement.min_evaluations:
            return state
        precision = (Decimal(tp) / Decimal(support)).quantize(SCALE)
        if precision >= retirement.precision_floor:
            return state
        current = state or FamilyStateRecord(
            run_id=run_id,
            family=family,
            active_artifact_id=rows[0].artifact_id if rows else None,
        )
        updated = self._repository.save_family_state(
            replace(
                current,
                state=FamilyState.RETIRED,
                precision=precision,
                evaluations=support,
                reason="precision_below_floor",
                updated_at=when,
                version=current.version + 1 if state is not None else 1,
            ),
            expected_version=state.version if state is not None else 0,
        )
        record = RetirementRecord(
            retirement_id=uuid5(
                RETIREMENT_NAMESPACE,
                f"{run_id}:{family}:retire:{when.isoformat()}",
            ),
            run_id=run_id,
            family=family,
            action=RetirementAction.RETIRE,
            reason="precision_below_floor",
            actor_role="system",
            created_at=when,
        )
        self._repository.save_retirement(record)
        LEARNING_RETIREMENTS.labels(family, "retire").inc()
        logger.info(
            "learning_family_retired",
            extra={"run_id": run_id, "family": family, "precision": f"{precision:f}"},
        )
        self._audit_event(
            run_id=run_id,
            event_type=AuditEventType.LEARNING_RETIREMENT,
            payload={"family": family, "precision": f"{precision:f}", "support": support},
            actor_role="system",
            at=when,
        )
        return updated

    def reinstate_family(
        self,
        run_id: str,
        family: str,
        *,
        reason: str,
        actor_role: str,
        idempotency_key: str,
        at: datetime | None = None,
    ) -> FamilyStateRecord:
        validate_run_id(run_id)
        if actor_role != "manager":
            raise ContractViolation("family reinstatement requires a manager role")
        if not reason or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", reason):
            raise ContractViolation("a bounded enumerated reason is required")
        when = at or self._clock.now()
        state = self._repository.get_family_state(run_id, family)
        if state is None:
            raise ContractViolation("family state does not exist")
        if state.state is FamilyState.ACTIVE:
            return state
        updated = self._repository.save_family_state(
            replace(
                state,
                state=FamilyState.ACTIVE,
                reason=reason,
                updated_at=when,
                version=state.version + 1,
            ),
            expected_version=state.version,
        )
        self._repository.save_retirement(
            RetirementRecord(
                retirement_id=uuid5(
                    RETIREMENT_NAMESPACE,
                    f"{run_id}:{family}:reinstate:{when.isoformat()}",
                ),
                run_id=run_id,
                family=family,
                action=RetirementAction.REINSTATE,
                reason=reason,
                actor_role=actor_role,
                created_at=when,
            )
        )
        LEARNING_RETIREMENTS.labels(family, "reinstate").inc()
        logger.info(
            "learning_family_reinstated",
            extra={"run_id": run_id, "family": family},
        )
        self._audit_event(
            run_id=run_id,
            event_type=AuditEventType.LEARNING_REINSTATEMENT,
            payload={"family": family, "reason": reason},
            actor_role=actor_role,
            at=when,
        )
        return updated

    # ------------------------------------------------------------------ audits
    def plan_shift_audits(
        self,
        run_id: str,
        *,
        shift_key: str,
        frame: Sequence[AuditFrameLocation],
        controller_minutes: int | None = None,
        at: datetime | None = None,
    ) -> Sequence[AuditSampleRecord]:
        validate_run_id(run_id)
        existing = self._repository.list_audit_samples(run_id, shift_key=shift_key)
        if existing:
            return existing
        when = at or self._clock.now()
        budget = audit_budget_samples(
            controller_minutes=(
                controller_minutes
                if controller_minutes is not None
                else self._triage_policy.controller_minutes
            ),
            audit_reserve_share=self._triage_policy.audit_reserve_share,
            minutes_per_count=self._policy.audit.minutes_per_count,
        )
        planned = plan_audits(
            run_id=run_id,
            shift_key=shift_key,
            frame=frame,
            budget_samples=budget,
            policy=self._policy.audit,
        )
        samples: list[AuditSampleRecord] = []
        for item in planned:
            sample = AuditSampleRecord(
                sample_id=audit_sample_id_for(
                    run_id, shift_key, item.location.gtin, item.location.location_key
                ),
                run_id=run_id,
                shift_key=shift_key,
                stratum=item.location.stratum(),
                gtin=item.location.gtin,
                location_key=item.location.location_key,
                zone_key=item.location.zone_key,
                selection_probability=item.selection_probability,
                selected_at=when,
                due_at=due_at_for(when, policy=self._policy.audit),
                status=AuditSampleStatus.PENDING,
                owner_role=self._policy.audit.owner_role,
                frame_size=item.frame_size,
            )
            samples.append(self._repository.save_audit_sample(sample))
            LEARNING_AUDIT_SAMPLES.labels(sample.status.value).inc()
        return tuple(samples)

    def record_audit_label(
        self,
        sample_id: UUID,
        *,
        outcome: OutcomeKind,
        source: str,
        at: datetime | None = None,
    ) -> AuditLabelRecord:
        sample = self._repository.get_audit_sample(sample_id)
        if sample is None:
            raise ContractViolation("audit sample does not exist")
        if source not in self._policy.labels.sources or source in self._policy.labels.reject:
            LEARNING_TRUTH_REJECTED.inc()
            raise ContractViolation("audit labels must be human or sim_operator")
        if outcome is OutcomeKind.DUPLICATE or outcome is OutcomeKind.SUPERSEDED:
            raise ContractViolation("audit labels are confirmed, rejected or inconclusive")
        existing = self._repository.get_audit_label_for_sample(sample_id)
        if existing is not None:
            return existing
        when = at or self._clock.now()
        label = AuditLabelRecord(
            label_id=uuid5(AUDIT_LABEL_NAMESPACE, str(sample_id)),
            sample_id=sample_id,
            run_id=sample.run_id,
            outcome=outcome,
            source=source,
            stratum=sample.stratum,
            selection_probability=sample.selection_probability,
            recorded_at=when,
        )
        saved = self._repository.save_audit_label(label)
        status = AuditSampleStatus.COMPLETED
        self._repository.update_audit_sample_status(
            sample_id, status=status.value, label_id=saved.label_id
        )
        LEARNING_AUDIT_SAMPLES.labels(status.value).inc()
        logger.info(
            "learning_audit_label_recorded",
            extra={
                "run_id": sample.run_id,
                "sample_id": str(sample_id),
                "outcome": outcome.value,
                "source": source,
            },
        )
        self._audit_event(
            run_id=sample.run_id,
            event_type=AuditEventType.LEARNING_AUDIT_LABEL,
            payload={
                "sample_id": str(sample_id),
                "outcome": outcome.value,
                "source": source,
                "stratum": sample.stratum.key(),
            },
            actor_role="learning",
            at=when,
        )
        return saved

    def audit_report(
        self,
        run_id: str,
        *,
        shift_key: str,
        detected_true_positives: int,
        at: datetime | None = None,
    ) -> AuditReport:
        validate_run_id(run_id)
        samples = list(
            self._repository.list_audit_samples(run_id, shift_key=shift_key, limit=100_000)
        )
        labels = {
            row.sample_id: row
            for row in self._repository.list_audit_labels(
                run_id, shift_key=shift_key, limit=100_000
            )
        }
        observations = [
            AuditObservation(
                stratum_key=sample.stratum.key(),
                selection_probability=sample.selection_probability,
                frame_size=sample.frame_size,
                indicator=(
                    labels[sample.sample_id].indicator if sample.sample_id in labels else None
                ),
            )
            for sample in samples
        ]
        estimate = ipw_estimate(
            observations=observations,
            detected_true_positives=detected_true_positives,
            policy=self._policy.audit,
        )
        completed = sum(1 for sample in samples if sample.status is AuditSampleStatus.COMPLETED)
        coverage = {
            "planned": len(samples),
            "completed": completed,
            "censored": len(samples) - completed,
            "coverage": (f"{Decimal(completed) / Decimal(len(samples)):.6f}" if samples else None),
            "minutes": completed * self._policy.audit.minutes_per_count,
            "at": (at or self._clock.now()).isoformat().replace("+00:00", "Z"),
        }
        if samples:
            LEARNING_AUDIT_COVERAGE.labels(run_id, shift_key).set(completed / len(samples))
        if estimate.recall is not None:
            LEARNING_IPW_RECALL.labels(run_id, shift_key).set(float(estimate.recall))
        return AuditReport(run_id=run_id, shift_key=shift_key, estimate=estimate, coverage=coverage)

    # ------------------------------------------------------------------ helpers
    def _deduplicated_evidence(self, case_id: UUID) -> list[EvidenceCard]:
        rows = list(self._cases.list_evidence(case_id, limit=10_000))
        by_alarm: dict[UUID | None, EvidenceCard] = {}
        for row in rows:
            key = row.alarm_id
            current = by_alarm.get(key)
            if current is None or row.version > current.version:
                by_alarm[key] = row
        return list(by_alarm.values())

    @staticmethod
    def _contributors(rows: Sequence[EvidenceCard]) -> tuple[Contributor, ...]:
        # One credit per (family, artifact). Several alarms from the same family must not
        # create duplicate contributor rows or collide on the credit uniqueness key.
        best: dict[tuple[str, str], Contributor] = {}
        for row in rows:
            if row.detector_family is None or row.calibrated_probability is None:
                continue
            candidate = Contributor(
                family=row.detector_family,
                artifact_id=row.detector_artifact_id or "unknown",
                alarm_id=row.alarm_id,
                probability=row.calibrated_probability,
                score=row.detector_score,
            )
            key = (candidate.family, candidate.artifact_id)
            current = best.get(key)
            if current is None or candidate.order_key() > current.order_key():
                best[key] = candidate
        return tuple(best.values())

    def _case_value(
        self, case: CaseRecord, evidence_rows: Sequence[EvidenceCard]
    ) -> tuple[int, int]:
        if not evidence_rows:
            return 0, self._cost_policy.false_alarm_cents
        primary = sorted(evidence_rows, key=lambda row: (-row.version, str(row.evidence_id)))[0]
        qty = primary.qty if primary.qty > 0 else Decimal("1")
        value = self._valuation.value_at_risk_cents(
            gtin=primary.gtin, family=case.primary_archetype, qty=qty
        )
        return value, self._cost_policy.false_alarm_cents

    def _shift_type_for(self, case: CaseRecord) -> str | None:
        metadata = case.metadata.get("shift_type")
        if metadata:
            return str(metadata)
        if case.last_plan_id is not None:
            plan = self._triage.get_plan(case.last_plan_id)
            if plan is not None:
                return plan.shift_key.rsplit("|", 1)[-1]
        return None

    @staticmethod
    def _sku_family(case: CaseRecord) -> str | None:
        for key in ("sku_family", "product_family"):
            value = case.metadata.get(key)
            if value:
                return str(value)
        return None

    @staticmethod
    def _location_of(rows: Sequence[EvidenceCard]) -> str | None:
        return rows[0].location_id if rows else None

    @staticmethod
    def _threshold(manifest: ArtifactManifest) -> Decimal:
        raw = manifest.params.get("threshold", "0.5")
        try:
            value = Decimal(str(raw))
        except ArithmeticError:
            return Decimal("0.5")
        return value if ZERO <= value <= Decimal("1") else Decimal("0.5")

    def _find_audit_payload(self, run_id: str, key: str, value: str) -> dict[str, Any] | None:
        for entry in self._audit.list_entries(run_id, limit=1000):
            if entry.payload.get(key) == value:
                return dict(entry.payload)
        return None

    def _audit_event(
        self,
        *,
        run_id: str,
        event_type: AuditEventType,
        payload: Mapping[str, Any],
        actor_role: str,
        at: datetime,
    ) -> None:
        self._audit.append(
            run_id=run_id,
            event_type=event_type.value,
            actor_role=actor_role,
            payload=dict(payload),
            occurred_at=at,
        )


__all__ = [
    "AuditReport",
    "CensoringReport",
    "LabelResult",
    "LearningService",
]

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.adapters.in_memory.learning import InMemoryLearningRepository
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryAuditRepository, InMemoryTriageRepository
from immune.application.detection import ArtifactRegistry
from immune.application.learning import LearningService
from immune.application.learning_config import load_learning_policy
from immune.application.ports import CaseRecord
from immune.application.triage_config import (
    load_cost_policy,
    load_triage_policy,
    load_valuation_policy,
)
from immune.domain.cases import EvidenceCard, EvidenceReason
from immune.domain.detection import ArtifactManifest
from immune.domain.errors import ContractViolation
from immune.domain.events import OutcomeKind
from immune.domain.ids import case_id_for, evidence_id_for
from immune.domain.learning import (
    AuditFrameLocation,
    AuditSampleStatus,
    CandidateDecision,
    CheckpointStatus,
    FamilyState,
    LearningMode,
    canonical_hash,
)
from immune.domain.triage import (
    CaseOutcomeRecord,
    OutcomeSource,
    TriageAction,
    TriageLevel,
)

pytestmark = pytest.mark.learning

RUN = "run-learning-test"
NOW = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
ARTIFACT_ID = canonical_hash({"artifact": "residual-z", "version": 1})
ARTIFACT_ID_2 = canonical_hash({"artifact": "dwell", "version": 1})


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def _manifest(threshold: str = "0.500000", family: str = "residual_z") -> ArtifactManifest:
    return ArtifactManifest(
        family=family,
        version="phase6.base",
        scope="run",
        params={"threshold": threshold},
        preprocessing=("twin.v2",),
        calibration={"method": "platt"},
        feature_schema_version="features.v2",
        training_manifest_hash="0" * 64,
        training_split="calibration",
        code_version="phase6",
        dependency_lock_hash="1" * 64,
        content_hash=ARTIFACT_ID if family == "residual_z" else ARTIFACT_ID_2,
    )


def _policy(*, mode: LearningMode = LearningMode.LEARNING):
    policy = load_learning_policy().with_mode(mode)
    checkpoint = replace(
        policy.checkpoint,
        min_support=2,
        max_candidates=2,
        fitness_margin=Decimal("0.000000"),
        max_false_positive_rate=Decimal("1.000000"),
        candidate_families=("residual_z",),
    )
    policy = replace(policy, checkpoint=checkpoint)
    return replace(policy, config_hash=canonical_hash(policy.canonical_dict()))


def _service(
    *,
    mode: LearningMode = LearningMode.LEARNING,
    registry: ArtifactRegistry | None = None,
    policy=None,
) -> tuple[
    LearningService, InMemoryCaseRepository, InMemoryTriageRepository, InMemoryLearningRepository
]:
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    learning = InMemoryLearningRepository()
    service = LearningService(
        repository=learning,
        case_repository=cases,
        triage_repository=triage,
        audit_repository=audit,
        artifact_registry=registry,
        clock=FixedClock(NOW),
        policy=policy or _policy(mode=mode),
        triage_policy=load_triage_policy(),
        cost_policy=load_cost_policy(),
        valuation_policy=load_valuation_policy(),
        mode=mode,
    )
    return service, cases, triage, learning


def _seed_case(
    cases: InMemoryCaseRepository,
    *,
    index: int,
    family: str = "residual_z",
    artifact_id: str = ARTIFACT_ID,
    probability: str = "0.900000",
    score: str = "3.000000",
    created_at: datetime = NOW,
) -> CaseRecord:
    gtin = f"01234567890{index:03d}"
    location = f"BIN-{index:02d}"
    key = f"{RUN}|{gtin}|{location}|{family}"
    case_id = case_id_for(key)
    case = cases.create(
        CaseRecord(
            case_id=case_id,
            run_id=RUN,
            case_key=key,
            status="OPEN",
            version=0,
            primary_archetype=family,
            zone_id="ZONE-A",
            metadata={"sku_family": "dairy", "shift_type": "day"},
            created_at=created_at,
            first_seen=created_at,
            last_seen=created_at,
        )
    )
    cases.append_evidence(
        EvidenceCard(
            evidence_id=evidence_id_for(case_id, 1),
            case_id=case_id,
            run_id=RUN,
            version=1,
            reason_code=EvidenceReason.COLD_CHAIN,
            state_revision=1,
            aggregate_version=1,
            state_hash="0" * 64,
            event_ids=(uuid4(),),
            obligation_id=uuid4(),
            gtin=gtin,
            location_id=location,
            lot_id="LOT-1",
            qty=Decimal("10.000"),
            deadline=created_at,
            observed_at=created_at,
            provisional=False,
            policy_version="policy.triage.v1",
            created_at=created_at,
            alarm_id=uuid4(),
            detector_family=family,
            detector_artifact_id=artifact_id,
            feature_schema_version="features.v2",
            detector_score=Decimal(score),
            calibrated_probability=Decimal(probability),
        )
    )
    return case


def _outcome(
    case: CaseRecord,
    outcome: OutcomeKind,
    *,
    at: datetime = NOW,
    suffix: str = "",
) -> CaseOutcomeRecord:
    return CaseOutcomeRecord(
        outcome_id=uuid4(),
        run_id=RUN,
        case_id=case.case_id,
        outcome=outcome,
        reason_code=None,
        source=OutcomeSource.SIM_OPERATOR,
        recorded_at=at,
        task_id=None,
        approval_id=None,
    )


def _registry() -> tuple[ArtifactRegistry, InMemoryDetectionAlarmRepository]:
    repository = InMemoryDetectionAlarmRepository()
    registry = ArtifactRegistry(repository)
    base = _manifest()
    registry.register(base)
    registry.promote(
        family="residual_z",
        artifact_id=base.artifact_id,
        version=base.version,
        reason_code="bootstrap",
        actor_role="system",
        at=NOW,
    )
    return registry, repository


def test_label_updates_fitness_and_attribution() -> None:
    service, cases, _, learning = _service()
    case = _seed_case(cases, index=1)
    result = service.record_label(_outcome(case, OutcomeKind.CONFIRMED))
    assert result.attributed is True
    assert len(result.credits) == 1
    assert result.credits[0].role.value == "highest_pi"
    fitness = learning.get_fitness(RUN, "residual_z", ARTIFACT_ID)
    assert fitness is not None
    assert (fitness.tp, fitness.fp) == (1, 0)
    assert fitness.value_tp_cents > 0


def test_label_is_idempotent_by_outcome_id() -> None:
    service, cases, _, learning = _service()
    case = _seed_case(cases, index=1)
    outcome = _outcome(case, OutcomeKind.CONFIRMED)
    service.record_label(outcome)
    service.record_label(outcome)
    fitness = learning.get_fitness(RUN, "residual_z", ARTIFACT_ID)
    assert fitness is not None and fitness.tp == 1


def test_truth_source_is_rejected() -> None:
    service, _, _, _ = _service()
    fake = SimpleNamespace(source=SimpleNamespace(value="sim_truth_eval"))
    with pytest.raises(ContractViolation):
        service.record_label(fake)  # type: ignore[arg-type]


def test_excluded_outcomes_are_counted_separately() -> None:
    service, cases, _, learning = _service()
    case = _seed_case(cases, index=1)
    service.record_label(_outcome(case, OutcomeKind.INCONCLUSIVE))
    fitness = learning.get_fitness(RUN, "residual_z", ARTIFACT_ID)
    assert fitness is not None
    assert (fitness.tp, fitness.fp, fitness.excluded_inconclusive) == (0, 0, 1)


def test_memory_requires_recurrence_and_never_executes() -> None:
    service, cases, triage, _ = _service()
    first = _seed_case(cases, index=1)
    service.record_label(_outcome(first, OutcomeKind.CONFIRMED))
    application = service.memory_for_case(
        cases.get(first.case_id),
        cases.list_evidence(first.case_id)[0],
        shift_type="day",
    )
    assert application is None
    for index in (2, 3):
        case = _seed_case(cases, index=index)
        service.record_label(_outcome(case, OutcomeKind.CONFIRMED))
    latest = _seed_case(cases, index=4)
    application = service.memory_for_case(
        cases.get(latest.case_id),
        cases.list_evidence(latest.case_id)[0],
        shift_type="day",
    )
    assert application is not None
    assert application.severity_uplift == Decimal("0.150000")
    assert application.prefill_action == "L2_count"
    # Memory is descriptive only: no approval, task or control record exists.
    assert triage.list_tasks(latest.case_id) == ()
    assert triage.get_approval(uuid4()) is None


def test_frozen_mode_does_not_read_memory_or_run_checkpoints() -> None:
    service, cases, _, _ = _service(mode=LearningMode.FROZEN)
    case = _seed_case(cases, index=1)
    service.record_label(_outcome(case, OutcomeKind.CONFIRMED))
    application = service.memory_for_case(
        cases.get(case.case_id),
        cases.list_evidence(case.case_id)[0],
        shift_type="day",
    )
    assert application is None
    assert (
        service.plan_checkpoint(RUN, at=NOW + timedelta(days=1), watermark=NOW + timedelta(days=1))
        is None
    )


def test_checkpoint_promotes_then_rolls_back() -> None:
    registry, _ = _registry()
    service, cases, _, learning = _service(registry=registry)
    for index in (1, 2):
        case = _seed_case(cases, index=index)
        service.record_label(_outcome(case, OutcomeKind.CONFIRMED))
    at = datetime(2026, 3, 2, 0, 1, tzinfo=UTC)
    watermark = datetime(2026, 3, 2, 0, 20, tzinfo=UTC)
    checkpoint = service.plan_checkpoint(RUN, at=at, watermark=watermark)
    assert checkpoint is not None
    assert checkpoint.status is CheckpointStatus.COMPLETED
    assert checkpoint.candidates_evaluated == 2
    candidates = learning.list_candidates(checkpoint.checkpoint_id)
    assert any(row.decision is CandidateDecision.PROMOTED for row in candidates)
    promoted = registry.active("residual_z")
    assert promoted.artifact_id != ARTIFACT_ID
    # Re-running the same boundary is idempotent.
    again = service.plan_checkpoint(RUN, at=at, watermark=watermark)
    assert again is not None and again.checkpoint_id == checkpoint.checkpoint_id
    result = service.rollback_checkpoint(
        RUN,
        checkpoint.checkpoint_id,
        actor_role="manager",
        idempotency_key="rollback-1",
        at=at + timedelta(minutes=1),
    )
    assert result["restored"][0]["family"] == "residual_z"
    assert registry.active("residual_z").artifact_id == ARTIFACT_ID
    repeated = service.rollback_checkpoint(
        RUN,
        checkpoint.checkpoint_id,
        actor_role="manager",
        idempotency_key="rollback-1",
        at=at + timedelta(minutes=2),
    )
    assert repeated == result


def test_checkpoint_requires_watermark_past_the_boundary() -> None:
    registry, _ = _registry()
    service, _, _, _ = _service(registry=registry)
    at = datetime(2026, 3, 2, 0, 1, tzinfo=UTC)
    assert service.plan_checkpoint(RUN, at=at, watermark=at) is None


def test_retirement_and_reinstatement() -> None:
    registry, _ = _registry()
    policy = _policy()
    policy = replace(
        policy,
        checkpoint=replace(
            policy.checkpoint,
            retirement=replace(
                policy.checkpoint.retirement,
                min_evaluations=1,
                precision_floor=Decimal("0.900000"),
            ),
        ),
    )
    service, cases, _, learning = _service(registry=registry, policy=policy)
    first = _seed_case(cases, index=1)
    second = _seed_case(cases, index=2)
    service.record_label(_outcome(first, OutcomeKind.CONFIRMED))
    service.record_label(_outcome(second, OutcomeKind.REJECTED))
    state = service.maybe_retire(RUN, "residual_z", at=NOW + timedelta(hours=1))
    assert state is not None and state.state is FamilyState.RETIRED
    reinstated = service.reinstate_family(
        RUN,
        "residual_z",
        reason="precision_recovered",
        actor_role="manager",
        idempotency_key="reinstate-1",
        at=NOW + timedelta(hours=2),
    )
    assert reinstated.state is FamilyState.ACTIVE
    assert len(learning.list_retirements(RUN, "residual_z")) == 2


def test_audits_record_probabilities_and_do_not_change_case_fitness() -> None:
    service, cases, _, learning = _service()
    case = _seed_case(cases, index=1)
    service.record_label(_outcome(case, OutcomeKind.CONFIRMED))
    before = [(row.family, row.tp, row.fp) for row in learning.list_fitness(RUN)]
    frame = [
        AuditFrameLocation(
            gtin=f"01234567890{index:03d}",
            location_key=f"BIN-{index:02d}",
            zone_key="ZONE-A",
            value_bucket="high" if index < 2 else "standard",
            zone_risk="normal",
            confidence_bucket="high",
            archetype_family="unflagged",
        )
        for index in range(4)
    ]
    samples = service.plan_shift_audits(
        RUN, shift_key="2026-03-01:day", frame=frame, controller_minutes=100, at=NOW
    )
    assert samples
    assert all(sample.selection_probability > 0 for sample in samples)
    labelled = service.record_audit_label(
        samples[0].sample_id,
        outcome=OutcomeKind.CONFIRMED,
        source="sim_operator",
        at=NOW + timedelta(minutes=30),
    )
    assert labelled.indicator == 1
    updated = learning.get_audit_sample(samples[0].sample_id)
    assert updated is not None and updated.status is AuditSampleStatus.COMPLETED
    report = service.audit_report(RUN, shift_key="2026-03-01:day", detected_true_positives=1)
    assert report.estimate.selected == len(samples)
    assert report.estimate.labelled == 1
    assert report.coverage["completed"] == 1
    after = [(row.family, row.tp, row.fp) for row in learning.list_fitness(RUN)]
    assert before == after


def test_audit_reserve_is_reused_not_duplicated() -> None:
    service, _, _, _ = _service()
    frame = [
        AuditFrameLocation(
            gtin=f"01234567890{index:03d}",
            location_key=f"BIN-{index:02d}",
            zone_key="ZONE-A",
            value_bucket="standard",
            zone_risk="normal",
            confidence_bucket="low",
            archetype_family="unflagged",
        )
        for index in range(10)
    ]
    samples = service.plan_shift_audits(RUN, shift_key="2026-03-01:day", frame=frame, at=NOW)
    # triage policy reserves 10% of 180 minutes = 18 minutes; 5 minutes/count = 3.
    assert len(samples) == 3


def test_memory_fields_reach_the_plan_without_auto_execution() -> None:
    from immune.domain.triage import PlanDisposition, PlanItem, TriageReason

    item = PlanItem(
        case_id=uuid4(),
        disposition=PlanDisposition.SELECTED,
        rank=1,
        priority=Decimal("1.0"),
        benefit_cents=1000,
        adjusted_benefit_cents=1000,
        minutes=8,
        action=TriageAction.L1_OBSERVE,
        reason=TriageReason.RANKED,
        severity=Decimal("1.0"),
        probability=Decimal("0.9"),
        value_at_risk_cents=1000,
        cost_none_cents=1000,
        cost_action_cents=100,
        expires_at=NOW,
        memory_hits=4,
        severity_uplift=Decimal("0.150000"),
        prefill_action=TriageAction.L2_COUNT,
        prefill_level=TriageLevel.L2,
    )
    body = item.canonical_dict()
    assert body["memory"]["hits"] == 4
    assert body["memory"]["prefill_action"] == "L2_count"
    assert body["action"] == "L1_observe"

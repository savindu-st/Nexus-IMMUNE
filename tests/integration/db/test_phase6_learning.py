from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest

from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.learning import PostgresLearningRepository
from immune.domain.errors import AggregateVersionConflict
from immune.domain.events import OutcomeKind
from immune.domain.learning import (
    AuditLabelRecord,
    AuditSampleRecord,
    AuditStratum,
    CheckpointRecord,
    CheckpointStatus,
    CreditKind,
    CreditRecord,
    CreditRole,
    FamilyState,
    FamilyStateRecord,
    FitnessRecord,
    MemoryKey,
    RetirementAction,
    RetirementRecord,
    SignatureMemoryRecord,
)
from tests.integration.db.support import ensure_case, ensure_run, new_run_id

pytestmark = pytest.mark.db

NOW = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
FAMILY = "residual_z"
ARTIFACT = "a" * 64


def _outcome(db: psycopg.Connection[tuple[object, ...]], run_id: str, case_id) -> None:
    db.execute(
        """
        INSERT INTO triage.case_outcome
            (outcome_id, run_id, case_id, outcome, source, recorded_at)
        VALUES (%s,%s,%s,'confirmed','sim_operator',%s)
        """,
        (uuid4(), run_id, case_id, NOW),
    )


def _credit(run_id: str, case_id, outcome_id) -> CreditRecord:
    return CreditRecord(
        credit_id=uuid4(),
        run_id=run_id,
        case_id=case_id,
        outcome_id=outcome_id,
        family=FAMILY,
        artifact_id=ARTIFACT,
        role=CreditRole.HIGHEST_PI,
        probability=Decimal("0.900000"),
        score=Decimal("3.000000"),
        outcome=OutcomeKind.CONFIRMED,
        credit_kind=CreditKind.TP,
        weight=Decimal("1.000000"),
        attribution_rule="highest_pi",
        recorded_at=NOW,
        value_at_risk_cents=2500,
        false_positive_cents=4000,
    )


def test_phase6_relations_and_head(db: psycopg.Connection[tuple[object, ...]]) -> None:
    version = db.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version is not None and version[0] == "0019"
    for relation in (
        "learning.fitness",
        "learning.credit",
        "learning.signature_memory",
        "learning.calibration_stats",
        "learning.audit_sample",
        "learning.audit_label",
        "learning.checkpoint",
        "learning.candidate",
        "learning.family_state",
        "learning.retirement",
    ):
        assert db.execute("SELECT to_regclass(%s)", (relation,)).fetchone()[0] is not None


def test_learning_grants_are_least_privilege(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    assert db.execute(
        "SELECT has_table_privilege('immune_app','learning.credit','UPDATE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','learning.fitness','UPDATE')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','learning.audit_label','UPDATE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_readonly','learning.signature_memory','SELECT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_readonly','learning.credit','INSERT')"
    ).fetchone() == (False,)
    for role in ("immune_control_writer", "immune_simulator", "immune_audit"):
        assert db.execute(
            "SELECT has_schema_privilege(%s,'learning','USAGE')", (role,)
        ).fetchone() == (False,), role
    assert db.execute(
        "SELECT has_schema_privilege('immune_app','sim_truth','USAGE')"
    ).fetchone() == (False,)


def test_credit_and_audit_label_are_append_only(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    run_id = new_run_id()
    case_id = uuid4()
    ensure_case(db, run_id, case_id)
    outcome_id = uuid4()
    db.execute(
        """
        INSERT INTO triage.case_outcome
            (outcome_id, run_id, case_id, outcome, source, recorded_at)
        VALUES (%s,%s,%s,'confirmed','sim_operator',%s)
        """,
        (outcome_id, run_id, case_id, NOW),
    )
    credit = _credit(run_id, case_id, outcome_id)
    engine = create_database_engine(db_url)
    repository = PostgresLearningRepository(engine)
    assert repository.save_credit(credit).credit_id == credit.credit_id
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "UPDATE learning.credit SET weight=0.5 WHERE credit_id=%s",
            (credit.credit_id,),
        )
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute("DELETE FROM learning.credit WHERE credit_id=%s", (credit.credit_id,))


def test_fitness_version_guard(db: psycopg.Connection[tuple[object, ...]], db_url: str) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    repository = PostgresLearningRepository(create_database_engine(db_url))
    first = FitnessRecord(run_id=run_id, family=FAMILY, artifact_id=ARTIFACT)
    repository.save_fitness(first)
    second = FitnessRecord(
        run_id=run_id,
        family=FAMILY,
        artifact_id=ARTIFACT,
        tp=1,
        version=2,
    )
    assert repository.save_fitness(second, expected_version=1).version == 2
    stale = FitnessRecord(
        run_id=run_id,
        family=FAMILY,
        artifact_id=ARTIFACT,
        tp=2,
        version=3,
    )
    with pytest.raises(AggregateVersionConflict):
        repository.save_fitness(stale, expected_version=1)
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute("DELETE FROM learning.fitness WHERE run_id=%s", (run_id,))


def test_checkpoint_and_audit_sample_guards(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    run_id = new_run_id()
    ensure_run(db, run_id)
    repository = PostgresLearningRepository(create_database_engine(db_url))
    checkpoint = CheckpointRecord(
        checkpoint_id=uuid4(),
        run_id=run_id,
        simulated_day=date(2026, 3, 2),
        status=CheckpointStatus.PENDING,
        window_start=datetime(2026, 2, 23, tzinfo=UTC),
        window_end=datetime(2026, 3, 2, tzinfo=UTC),
        seed=17,
        config_hash="b" * 64,
        policy_version="policy.learning.v1",
        created_at=NOW,
    )
    repository.save_checkpoint(checkpoint)
    completed = CheckpointRecord(
        checkpoint_id=checkpoint.checkpoint_id,
        run_id=checkpoint.run_id,
        simulated_day=checkpoint.simulated_day,
        status=CheckpointStatus.COMPLETED,
        window_start=checkpoint.window_start,
        window_end=checkpoint.window_end,
        seed=checkpoint.seed,
        config_hash=checkpoint.config_hash,
        policy_version=checkpoint.policy_version,
        created_at=checkpoint.created_at,
        completed_at=NOW,
    )
    repository.update_checkpoint(completed)
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "UPDATE learning.checkpoint SET status='skipped' WHERE checkpoint_id=%s",
            (checkpoint.checkpoint_id,),
        )
    sample = AuditSampleRecord(
        sample_id=uuid4(),
        run_id=run_id,
        shift_key="2026-03-01:day",
        stratum=AuditStratum("high", "normal", "high", "unflagged"),
        gtin="01234567890123",
        location_key="BIN-A-01",
        zone_key="ZONE-A",
        selection_probability=Decimal("0.250000"),
        selected_at=NOW,
        due_at=NOW,
        frame_size=4,
    )
    repository.save_audit_sample(sample)
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "UPDATE learning.audit_sample SET selection_probability=0.5 WHERE sample_id=%s",
            (sample.sample_id,),
        )
    label = AuditLabelRecord(
        label_id=uuid4(),
        sample_id=sample.sample_id,
        run_id=run_id,
        outcome=OutcomeKind.CONFIRMED,
        source="human",
        stratum=sample.stratum,
        selection_probability=sample.selection_probability,
        recorded_at=NOW,
    )
    repository.save_audit_label(label)
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute(
            """
            INSERT INTO learning.audit_label
                (label_id, sample_id, run_id, outcome, source, stratum, value_bucket,
                 zone_risk, confidence_bucket, archetype_family, selection_probability,
                 recorded_at)
            VALUES (%s,%s,%s,'rejected','human','x','high','normal','high','unflagged',
                    0.25,%s)
            """,
            (uuid4(), sample.sample_id, run_id, NOW),
        )


def test_repository_roundtrip(db: psycopg.Connection[tuple[object, ...]], db_url: str) -> None:
    run_id = new_run_id()
    case_id = uuid4()
    ensure_case(db, run_id, case_id)
    outcome_id = uuid4()
    db.execute(
        """
        INSERT INTO triage.case_outcome
            (outcome_id, run_id, case_id, outcome, source, recorded_at)
        VALUES (%s,%s,%s,'confirmed','sim_operator',%s)
        """,
        (outcome_id, run_id, case_id, NOW),
    )
    repository = PostgresLearningRepository(create_database_engine(db_url))
    credit = repository.save_credit(_credit(run_id, case_id, outcome_id))
    assert repository.credits_for_outcome(outcome_id)[0].credit_id == credit.credit_id
    memory = SignatureMemoryRecord(
        key=MemoryKey(run_id, "cold_chain", "dairy", "ZONE-A", "day", FAMILY),
        hit_count=3,
        last_outcome=OutcomeKind.CONFIRMED,
        last_outcome_at=NOW,
        last_case_id=case_id,
        prefill_action="L2_count",
        prefill_level="L2",
        severity_uplift=Decimal("0.150000"),
    )
    repository.save_memory(memory)
    assert repository.get_memory(run_id, "cold_chain", "dairy", "ZONE-A", "day", FAMILY) == memory
    state = FamilyStateRecord(run_id=run_id, family=FAMILY, state=FamilyState.ACTIVE)
    repository.save_family_state(state, expected_version=0)
    assert repository.get_family_state(run_id, FAMILY).state is FamilyState.ACTIVE
    retirement = RetirementRecord(
        retirement_id=uuid4(),
        run_id=run_id,
        family=FAMILY,
        action=RetirementAction.RETIRE,
        reason="precision_below_floor",
        actor_role="system",
        created_at=NOW,
    )
    repository.save_retirement(retirement)
    assert len(repository.list_retirements(run_id)) == 1

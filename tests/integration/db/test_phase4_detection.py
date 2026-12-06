from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.db.detection import PostgresDetectionAlarmRepository
from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.repositories import PostgresCaseRepository
from immune.application.detection import DetectionAlarmService
from immune.domain.cases import EvidenceReason
from immune.domain.detection import DetectorFamily, DetectorResult
from tests.integration.db.support import ensure_case, new_run_id

pytestmark = pytest.mark.db


def _artifact(db: psycopg.Connection[tuple[object, ...]], artifact_id: str | None = None) -> str:
    identifier = artifact_id or (uuid4().hex + uuid4().hex)
    db.execute(
        """
        INSERT INTO twin.detector_artifact (
            artifact_id, family, version, scope, feature_schema_version,
            training_manifest_hash, training_split, code_version,
            dependency_lock_hash, manifest_json
        ) VALUES (%s,'baseline','baseline.v1','run','features.v2',%s,'self','test',%s,'{}'::jsonb)
        """,
        (identifier, "c" * 64, "d" * 64),
    )
    return identifier


def test_phase4_relations_and_immutable_alarm(db: psycopg.Connection[tuple[object, ...]]) -> None:
    for relation in (
        "twin.baseline_profile",
        "twin.detector_artifact",
        "twin.detector_registry",
        "twin.detector_promotion",
        "twin.calibration",
        "triage.alarm",
    ):
        assert db.execute("SELECT to_regclass(%s)", (relation,)).fetchone()[0] is not None
    version = db.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version is not None and version[0] >= "0015"
    artifact = _artifact(db)
    alarm_id = uuid4()
    db.execute(
        """
        INSERT INTO triage.alarm (
            alarm_id, run_id, family, archetype_family, gtin, location_key, score,
            calibrated_probability, artifact_id, feature_window_ids, feature_versions,
            feature_schema_version, state_revision, state_hash, raised_at, evidence_json
        ) VALUES (%s,'run-db','innate','duplicate_serial','01234567890123','DOCK-1',1.0,0.7,%s,
                  ARRAY[%s]::uuid[], ARRAY[2]::bigint[], 'features.v2', 4, %s, %s,
                  '{"result": {"family": "innate"}}'::jsonb)
        """,
        (alarm_id, artifact, uuid4(), "e" * 64, datetime.now(tz=UTC)),
    )
    with pytest.raises(psycopg.Error, match="ALARM_IMMUTABLE"):
        db.execute("UPDATE triage.alarm SET score = 2 WHERE alarm_id = %s", (alarm_id,))
    with pytest.raises(psycopg.Error, match="ALARM_IMMUTABLE"):
        db.execute("DELETE FROM triage.alarm WHERE alarm_id = %s", (alarm_id,))


def test_phase4_artifact_registry_grants_and_immutability(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    artifact = _artifact(db)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','twin.detector_artifact','INSERT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','twin.detector_artifact','UPDATE')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_table_privilege('immune_app','twin.detector_registry','UPDATE')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_readonly','triage.alarm','SELECT')"
    ).fetchone() == (True,)
    assert db.execute(
        "SELECT has_table_privilege('immune_simulator','triage.alarm','SELECT')"
    ).fetchone() == (False,)
    assert db.execute(
        "SELECT has_schema_privilege('immune_app','sim_truth','USAGE')"
    ).fetchone() == (False,)
    with pytest.raises(psycopg.Error, match="DETECTION_IMMUTABLE"):
        db.execute(
            "UPDATE twin.detector_artifact SET version = 'v2' WHERE artifact_id = %s",
            (artifact,),
        )
    with pytest.raises(psycopg.Error, match="DETECTION_IMMUTABLE"):
        db.execute("DELETE FROM twin.detector_artifact WHERE artifact_id = %s", (artifact,))


def test_registry_pointer_guard_and_no_cross_schema_fk(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    first = _artifact(db)
    second = _artifact(db)
    scope = f"run-{uuid4().hex[:12]}"
    db.execute(
        """
        INSERT INTO twin.detector_registry (family, scope, artifact_id, version)
        VALUES ('baseline',%s,%s,'baseline.v1')
        """,
        (scope, first),
    )
    db.execute(
        "UPDATE twin.detector_registry SET artifact_id = %s WHERE family='baseline' AND scope = %s",
        (second, scope),
    )
    with pytest.raises(psycopg.Error, match="REGISTRY_IMMUTABLE"):
        db.execute(
            "UPDATE twin.detector_registry SET family='other' "
            "WHERE family='baseline' AND scope = %s",
            (scope,),
        )
    rows = db.execute(
        """
        SELECT target_ns.nspname
        FROM pg_constraint c
        JOIN pg_class source_table ON source_table.oid = c.conrelid
        JOIN pg_namespace source_ns ON source_ns.oid = source_table.relnamespace
        JOIN pg_class target_table ON target_table.oid = c.confrelid
        JOIN pg_namespace target_ns ON target_ns.oid = target_table.relnamespace
        WHERE source_ns.nspname = 'triage' AND source_table.relname = 'alarm'
          AND c.contype = 'f'
        """
    ).fetchall()
    assert rows == []


def test_phase4_reason_codes_are_accepted_by_evidence_and_shadow(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    run_id = new_run_id("phase4-reason")
    case_id = uuid4()
    ensure_case(db, run_id, case_id)
    db.execute(
        """
        INSERT INTO triage.evidence_card (
            evidence_id, run_id, case_id, version, reason_code, state_revision,
            aggregate_version, state_hash, event_ids, obligation_id, payload, created_at
        ) VALUES (%s,%s,%s,1,'expiry_drift',0,0,%s,ARRAY[%s]::uuid[],%s,'{}'::jsonb,now())
        """,
        (uuid4(), run_id, case_id, b"\xaa" * 32, uuid4(), uuid4()),
    )
    db.execute(
        """
        INSERT INTO triage.shadow_action (
            shadow_action_id, run_id, case_id, action, target_location_id,
            reason_code, policy_version, payload, created_at
        ) VALUES (%s,%s,%s,'L2_count','BIN-A-01','recurring_shrink','policy.phase4.v1',
                  '{}'::jsonb, now())
        """,
        (uuid4(), run_id, case_id),
    )
    assert db.execute(
        "SELECT count(*) FROM triage.evidence_card WHERE run_id=%s AND reason_code='expiry_drift'",
        (run_id,),
    ).fetchone() == (1,)


def test_artifact_read_model_ignores_incomplete_manifests(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    incomplete = _artifact(db)
    repository = PostgresDetectionAlarmRepository(create_database_engine(db_url))
    listed = {artifact.artifact_id for artifact in repository.list_artifacts()}
    assert incomplete not in listed


def test_detection_alarm_service_persists_case_evidence_idempotently(
    db: psycopg.Connection[tuple[object, ...]], db_url: str
) -> None:
    run_id = new_run_id("case-persist")
    start = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
    result = DetectorResult(
        family=DetectorFamily.INNATE,
        archetype_family="recurring_shrink",
        reason_code=EvidenceReason.RECURRING_SHRINK,
        artifact_id="a" * 64,
        gtin="01234567890123",
        location_key="BIN-A-01",
        lot_id="LOT-1",
        zone_key="ZONE-A",
        feature_window_ids=(uuid4(),),
        feature_versions=(2,),
        feature_values={"qty_out": "6.000"},
        context={"lot_id": "LOT-1"},
        context_level="innate",
        shrinkage=Decimal("0"),
        effective_sample=Decimal("0"),
        baseline_value=Decimal("0"),
        variance_floor=Decimal("0"),
        score=Decimal("6.000000"),
        threshold=Decimal("2.000000"),
        score_components={"shortfall": Decimal("6.000000")},
        calibrated_probability=Decimal("0.800000"),
        event_ids=(uuid4(),),
        evidence_window_start=start,
        evidence_window_end=start + timedelta(hours=1),
        state_revision=4,
        state_hash="b" * 64,
    )
    engine = create_database_engine(db_url)
    service = DetectionAlarmService(
        PostgresDetectionAlarmRepository(engine),
        PostgresCaseRepository(engine),
        FixedClock(start + timedelta(hours=1)),
    )
    service.record(run_id=run_id, result=result, raised_at=result.evidence_window_end)
    service.record(run_id=run_id, result=result, raised_at=result.evidence_window_end)
    assert db.execute(
        'SELECT count(*) FROM triage."case" WHERE run_id=%s', (run_id,)
    ).fetchone() == (1,)
    assert db.execute(
        "SELECT count(*) FROM triage.evidence_card WHERE run_id=%s", (run_id,)
    ).fetchone() == (1,)
    assert db.execute(
        "SELECT count(*) FROM triage.alarm WHERE run_id=%s", (run_id,)
    ).fetchone() == (1,)
    assert db.execute(
        "SELECT count(*) FROM triage.shadow_action WHERE run_id=%s", (run_id,)
    ).fetchone() == (1,)

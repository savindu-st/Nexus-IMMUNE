from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.adapters.in_memory.learning import InMemoryLearningRepository
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryAuditRepository, InMemoryTriageRepository
from immune.application.detection import ArtifactRegistry
from immune.application.learning_config import load_learning_policy
from immune.application.ports import CaseRecord
from immune.domain.cases import EvidenceCard, EvidenceReason
from immune.domain.detection import ArtifactManifest
from immune.domain.events import OutcomeKind
from immune.domain.ids import case_id_for, evidence_id_for
from immune.domain.learning import AuditFrameLocation, LearningMode, canonical_hash
from immune.domain.triage import CaseOutcomeRecord, OutcomeSource

pytestmark = pytest.mark.learning

RUN = "run-learning-api"
NOW = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
ARTIFACT_ID = canonical_hash({"artifact": "residual-z-api", "version": 1})

HEADERS = {"X-Immune-Demo-Role": "viewer"}
MANAGER = {"X-Immune-Demo-Role": "manager"}
CONTROLLER = {"X-Immune-Demo-Role": "controller"}


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def _manifest() -> ArtifactManifest:
    return ArtifactManifest(
        family="residual_z",
        version="phase6.api",
        scope="run",
        params={"threshold": "0.500000"},
        preprocessing=("twin.v2",),
        calibration={"method": "platt"},
        feature_schema_version="features.v2",
        training_manifest_hash="0" * 64,
        training_split="calibration",
        code_version="phase6",
        dependency_lock_hash="1" * 64,
        content_hash=ARTIFACT_ID,
    )


def _policy():
    policy = load_learning_policy().with_mode(LearningMode.LEARNING)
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


def _seed(cases: InMemoryCaseRepository, index: int) -> CaseRecord:
    gtin = f"01234567890{index:03d}"
    location = f"BIN-{index:02d}"
    key = f"{RUN}|{gtin}|{location}|residual_z"
    case_id = case_id_for(key)
    case = cases.create(
        CaseRecord(
            case_id=case_id,
            run_id=RUN,
            case_key=key,
            status="OPEN",
            version=0,
            primary_archetype="residual_z",
            zone_id="ZONE-A",
            metadata={"sku_family": "dairy", "shift_type": "day"},
            created_at=NOW,
            first_seen=NOW,
            last_seen=NOW,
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
            deadline=NOW,
            observed_at=NOW,
            provisional=False,
            policy_version="policy.triage.v1",
            created_at=NOW,
            alarm_id=uuid4(),
            detector_family="residual_z",
            detector_artifact_id=ARTIFACT_ID,
            feature_schema_version="features.v2",
            detector_score=Decimal("3.000000"),
            calibrated_probability=Decimal("0.900000"),
        )
    )
    return case


def _outcome(case: CaseRecord, outcome: OutcomeKind) -> CaseOutcomeRecord:
    return CaseOutcomeRecord(
        outcome_id=uuid4(),
        run_id=RUN,
        case_id=case.case_id,
        outcome=outcome,
        reason_code=None,
        source=OutcomeSource.SIM_OPERATOR,
        recorded_at=NOW,
    )


def _app():
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    learning = InMemoryLearningRepository()
    alarms = InMemoryDetectionAlarmRepository()
    registry = ArtifactRegistry(alarms)
    manifest = _manifest()
    registry.register(manifest)
    registry.promote(
        family="residual_z",
        artifact_id=manifest.artifact_id,
        version=manifest.version,
        reason_code="bootstrap",
        actor_role="system",
        at=NOW,
    )
    app = create_app(
        settings=Settings(env="test"),
        case_repository=cases,
        triage_repository=triage,
        audit_repository=audit,
        alarm_repository=alarms,
        learning_repository=learning,
        learning_mode=LearningMode.LEARNING,
        learning_policy=_policy(),
        clock=FixedClock(NOW),
    )
    return app, cases, learning


def _labels(app, cases: InMemoryCaseRepository, count: int = 2) -> list:
    rows = []
    for index in range(1, count + 1):
        case = _seed(cases, index)
        rows.append(app.state.learning_service.record_label(_outcome(case, OutcomeKind.CONFIRMED)))
    return rows


def test_learning_read_models_and_rbac() -> None:
    app, cases, _ = _app()
    with TestClient(app) as client:
        _labels(app, cases)
        status = client.get(f"/v1/runs/{RUN}/learning/status", headers=HEADERS)
        assert status.status_code == 200
        assert status.json()["mode"] == "learning"
        fitness = client.get(f"/v1/runs/{RUN}/learning/fitness", headers=HEADERS)
        assert fitness.status_code == 200
        assert fitness.json()["items"][0]["family"] == "residual_z"
        memory = client.get(f"/v1/runs/{RUN}/learning/memory", headers=HEADERS)
        assert memory.status_code == 200
        checkpoints = client.get(f"/v1/runs/{RUN}/learning/checkpoints", headers=HEADERS)
        assert checkpoints.status_code == 200
        audits = client.get(f"/v1/runs/{RUN}/learning/audits", headers=HEADERS)
        assert audits.status_code == 200
        report = client.get(f"/v1/runs/{RUN}/learning/report", headers=HEADERS)
        assert report.status_code == 200
        assert report.json()["labels"]["confirmed"] == 2
        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "immune_learning_labels_total" in metrics.text
        assert "immune_learning_truth_labels_rejected_total" in metrics.text
        denied = client.post(
            f"/v1/runs/{RUN}/learning/checkpoints/{uuid4()}/rollback",
            headers={**HEADERS, "Idempotency-Key": "x"},
        )
        assert denied.status_code == 403
        unauthenticated = client.get(f"/v1/runs/{RUN}/learning/fitness")
        assert unauthenticated.status_code == 401


def test_checkpoint_rollback_endpoint() -> None:
    app, cases, _ = _app()
    with TestClient(app) as client:
        _labels(app, cases)
        checkpoint = app.state.learning_service.plan_checkpoint(
            RUN,
            at=datetime(2026, 3, 2, 0, 1, tzinfo=UTC),
            watermark=datetime(2026, 3, 2, 0, 20, tzinfo=UTC),
        )
        assert checkpoint is not None
        response = client.post(
            f"/v1/runs/{RUN}/learning/checkpoints/{checkpoint.checkpoint_id}/rollback",
            headers={**MANAGER, "Idempotency-Key": "rollback-api"},
        )
        assert response.status_code == 202
        assert response.json()["restored"][0]["family"] == "residual_z"
        repeated = client.post(
            f"/v1/runs/{RUN}/learning/checkpoints/{checkpoint.checkpoint_id}/rollback",
            headers={**MANAGER, "Idempotency-Key": "rollback-api"},
        )
        assert repeated.status_code == 202
        assert repeated.json() == response.json()
        missing = client.post(
            f"/v1/runs/{RUN}/learning/checkpoints/{checkpoint.checkpoint_id}/rollback",
            headers=MANAGER,
        )
        assert missing.status_code == 422


def test_audit_label_endpoint_rbac_and_idempotency() -> None:
    app, _, _ = _app()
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
    with TestClient(app) as client:
        samples = app.state.learning_service.plan_shift_audits(
            RUN, shift_key="2026-03-01:day", frame=frame, controller_minutes=100, at=NOW
        )
        sample_id = samples[0].sample_id
        viewer = client.post(
            f"/v1/runs/{RUN}/learning/audits/{sample_id}/label",
            headers={**HEADERS, "Idempotency-Key": "audit-1"},
            json={"outcome": "confirmed", "source": "human"},
        )
        assert viewer.status_code == 403
        response = client.post(
            f"/v1/runs/{RUN}/learning/audits/{sample_id}/label",
            headers={**CONTROLLER, "Idempotency-Key": "audit-1"},
            json={"outcome": "confirmed", "source": "human"},
        )
        assert response.status_code == 200
        assert response.json()["outcome"] == "confirmed"
        repeated = client.post(
            f"/v1/runs/{RUN}/learning/audits/{sample_id}/label",
            headers={**CONTROLLER, "Idempotency-Key": "audit-2"},
            json={"outcome": "rejected", "source": "human"},
        )
        assert repeated.status_code == 200
        assert repeated.json()["label_id"] == response.json()["label_id"]


def test_reinstate_endpoint_requires_manager() -> None:
    app, cases, _ = _app()
    base_policy = _policy()
    policy = replace(
        base_policy,
        checkpoint=replace(
            base_policy.checkpoint,
            retirement=replace(
                base_policy.checkpoint.retirement,
                min_evaluations=1,
                precision_floor=Decimal("0.900000"),
            ),
        ),
    )
    with TestClient(app) as client:
        app.state.learning_service._policy = policy
        first = _seed(cases, 1)
        second = _seed(cases, 2)
        app.state.learning_service.record_label(_outcome(first, OutcomeKind.CONFIRMED))
        app.state.learning_service.record_label(_outcome(second, OutcomeKind.REJECTED))
        app.state.learning_service.maybe_retire(RUN, "residual_z", at=NOW)
        viewer = client.post(
            f"/v1/runs/{RUN}/learning/families/residual_z/reinstate",
            headers={**HEADERS, "Idempotency-Key": "reinstate-1"},
            json={"reason": "precision_recovered"},
        )
        assert viewer.status_code == 403
        response = client.post(
            f"/v1/runs/{RUN}/learning/families/residual_z/reinstate",
            headers={**MANAGER, "Idempotency-Key": "reinstate-1"},
            json={"reason": "precision_recovered"},
        )
        assert response.status_code == 200
        assert response.json()["state"] == "active"

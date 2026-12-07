from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.clock.system import SystemClock
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryAuditRepository, InMemoryTriageRepository
from immune.application.ports import CaseRecord
from immune.domain.cases import EvidenceCard, EvidenceReason
from immune.domain.ids import case_id_for, evidence_id_for

RUN = "run-2026-01-05-a"
NOW = datetime(2026, 1, 5, 17, 0, tzinfo=UTC)


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


HEADERS = {
    "X-Immune-Demo-Role": "viewer",
    "X-Immune-Demo-Approver-Ref": "user-1",
}


def _seed(cases: InMemoryCaseRepository) -> object:
    key = f"{RUN}|01234567890123|BIN-A-01|cold_chain"
    case_id = case_id_for(key)
    cases.create(
        CaseRecord(
            case_id=case_id,
            run_id=RUN,
            case_key=key,
            status="OPEN",
            version=0,
            primary_archetype="cold_chain",
            provisional_basis=False,
            created_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            first_seen=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            last_seen=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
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
            gtin="01234567890123",
            location_id="BIN-A-01",
            lot_id="LOT-1",
            qty=Decimal("10.000"),
            deadline=datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
            observed_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            provisional=False,
            policy_version="policy.triage.v1",
            created_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            calibrated_probability=Decimal("0.9"),
            detector_score=Decimal("2.000000"),
        )
    )
    return case_id


def test_plan_read_model_and_decision_api() -> None:
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    case_id = _seed(cases)
    app = create_app(
        case_repository=cases,
        triage_repository=triage,
        audit_repository=audit,
        store=InMemoryEventLog(SystemClock()),
        clock=FixedClock(NOW + timedelta(minutes=5)),
    )
    with TestClient(app) as client:
        plan = app.state.triage_service.plan_shift(RUN, at=NOW, watermark=NOW)
        assert plan is not None

        response = client.get("/v1/plans", params={"run_id": RUN}, headers=HEADERS)
        assert response.status_code == 200
        body = response.json()
        assert body["items"][0]["plan_id"] == str(plan.plan_id)
        assert body["items"][0]["items"][0]["disposition"] == "selected"

        detail = client.get(f"/v1/plans/{plan.plan_id}", headers=HEADERS)
        assert detail.status_code == 200
        assert detail.json()["capacity"]["qa_minutes"] == 60

        queue = client.get(f"/v1/runs/{RUN}/approvals", headers=HEADERS)
        assert queue.status_code == 200
        assert queue.json()["items"][0]["case_id"] == str(case_id)

        case = cases.get(case_id)
        assert case is not None
        decision = client.post(
            f"/v1/cases/{case_id}/decision",
            headers={
                **HEADERS,
                "X-Immune-Demo-Role": "QA",
                "Idempotency-Key": "api-decision-1",
            },
            json={
                "decision": "approve",
                "plan_id": str(plan.plan_id),
                "action_level": "L3",
                "action_type": "quarantine",
                "expected_case_version": case.version,
            },
        )
        assert decision.status_code == 202, decision.text
        payload = decision.json()
        assert payload["case"]["status"] == "ACTIONED"
        assert payload["approval"]["approved_by_role"] == "QA"
        assert payload["command"]["status"] == "pending"

        approval_id = payload["approval"]["approval_id"]
        approval = client.get(f"/v1/approvals/{approval_id}", headers=HEADERS)
        assert approval.status_code == 200
        assert "approved_by_ref" not in approval.json()

        commands = client.get(f"/v1/runs/{RUN}/control-commands", headers=HEADERS)
        assert commands.status_code == 200
        assert commands.json()["items"][0]["status"] == "pending"

        verify = client.get(f"/v1/runs/{RUN}/audit/verify", headers=HEADERS)
        assert verify.status_code == 200
        assert verify.json()["audit_chain_ok"] is True

        updated = cases.get(case_id)
        assert updated is not None
        outcome = client.post(
            f"/v1/cases/{case_id}/outcome",
            headers={
                **HEADERS,
                "X-Immune-Demo-Role": "controller",
                "Idempotency-Key": "api-outcome-1",
            },
            json={
                "outcome": "confirmed",
                "reason_code": "count_matched",
                "source": "human",
                "expected_case_version": updated.version,
            },
        )
        assert outcome.status_code == 202, outcome.text
        assert outcome.json()["case"]["status"] == "CLOSED_CONFIRMED"


def test_decision_requires_approval_role_and_idempotency_key() -> None:
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    case_id = _seed(cases)
    app = create_app(
        case_repository=cases,
        triage_repository=triage,
        audit_repository=audit,
        store=InMemoryEventLog(SystemClock()),
        clock=FixedClock(NOW + timedelta(minutes=5)),
    )
    with TestClient(app) as client:
        plan = app.state.triage_service.plan_shift(RUN, at=NOW, watermark=NOW)
        assert plan is not None
        case = cases.get(case_id)
        assert case is not None
        body = {
            "decision": "approve",
            "plan_id": str(plan.plan_id),
            "action_level": "L3",
            "action_type": "quarantine",
            "expected_case_version": case.version,
        }
        missing_key = client.post(
            f"/v1/cases/{case_id}/decision",
            headers={**HEADERS, "X-Immune-Demo-Role": "QA"},
            json=body,
        )
        assert missing_key.status_code == 422
        wrong_role = client.post(
            f"/v1/cases/{case_id}/decision",
            headers={
                **HEADERS,
                "X-Immune-Demo-Role": "viewer",
                "Idempotency-Key": "api-decision-2",
            },
            json=body,
        )
        assert wrong_role.status_code == 403

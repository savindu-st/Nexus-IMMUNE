from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.demo import run_in_memory
from immune.adapters.simulator.scenario import ScenarioSpec

pytestmark = pytest.mark.api

READ = {"X-Immune-Demo-Role": "viewer"}


def _run():
    spec = replace(ScenarioSpec.from_path(), horizon_hours=4)
    return spec, run_in_memory(spec)


def _client(run) -> TestClient:
    app = create_app(
        Settings(env="test"),
        store=run.event_log,
        case_repository=run.case_repository,
        state_repository=run.state_repository,
    )
    return TestClient(app)


def test_query_api_lists_and_returns_the_case() -> None:
    spec, run = _run()
    with _client(run) as client:
        listing = client.get(f"/v1/cases?run_id={spec.run_id}", headers=READ)
        assert listing.status_code == 200
        payload = listing.json()
        assert len(payload["items"]) == 1
        assert payload["next_cursor"] is None
        case_id = payload["items"][0]["case_id"]

        detail = client.get(f"/v1/cases/{case_id}", headers=READ)
        assert detail.status_code == 200
        body = detail.json()
        assert body["provisional_basis"] is True
        assert body["primary_archetype"] == "phantom_receipt"
        assert body["status"] == "OPEN"

        evidence = client.get(f"/v1/cases/{case_id}/evidence", headers=READ)
        assert evidence.status_code == 200
        items = evidence.json()["items"]
        assert len(items) == 1
        assert items[0]["version"] == 1
        assert items[0]["reason_code"] == "phantom_receipt"
        assert len(items[0]["state_hash"]) == 64

        metrics = client.get(f"/v1/runs/{spec.run_id}/metrics", headers=READ)
        assert metrics.status_code == 200
        assert metrics.json()["events_ingested"] == run.summary.events_ingested
        assert metrics.json()["cases_open"] == 1
        assert metrics.json()["audit_chain_ok"] is True


def test_query_api_requires_a_read_role_and_handles_missing_cases() -> None:
    spec, run = _run()
    with _client(run) as client:
        unauthorized = client.get(f"/v1/cases?run_id={spec.run_id}")
        assert unauthorized.status_code == 401
        assert unauthorized.json()["code"] == "DEMO_READ_ROLE_REQUIRED"

        missing = client.get(f"/v1/cases/{uuid4()}", headers=READ)
        assert missing.status_code == 404
        assert missing.json()["code"] == "CASE_NOT_FOUND"

        unknown_run = client.get("/v1/runs/run-missing/metrics", headers=READ)
        assert unknown_run.status_code == 404
        assert unknown_run.json()["code"] == "RUN_NOT_FOUND"


def test_query_api_filters_and_validates_status() -> None:
    spec, run = _run()
    with _client(run) as client:
        empty = client.get(f"/v1/cases?run_id={spec.run_id}&status=CLOSED_CONFIRMED", headers=READ)
        assert empty.status_code == 200
        assert empty.json()["items"] == []
        invalid = client.get(f"/v1/cases?run_id={spec.run_id}&status=NOPE", headers=READ)
        assert invalid.status_code == 422
        assert invalid.json()["code"] == "INVALID_STATUS"
        bad_cursor = client.get(f"/v1/cases?run_id={spec.run_id}&cursor=not-a-cursor", headers=READ)
        assert bad_cursor.status_code == 422
        assert bad_cursor.json()["code"] == "INVALID_CURSOR"


def test_generated_query_openapi_contains_the_contract_paths() -> None:
    _, run = _run()
    with _client(run) as client:
        spec = client.get("/openapi.json").json()
    for path in (
        "/v1/cases",
        "/v1/cases/{case_id}",
        "/v1/cases/{case_id}/evidence",
        "/v1/runs/{run_id}/metrics",
    ):
        assert path in spec["paths"]


def test_rejected_events_are_recorded_without_payloads() -> None:
    from immune.adapters.clock.system import FixedClock
    from immune.adapters.in_memory.event_log import InMemoryEventLog

    log = InMemoryEventLog(FixedClock())
    app = create_app(Settings(env="test"), store=log)
    headers = {"X-Immune-Demo-Role": "ingest"}
    receipt = {
        "event_id": str(uuid4()),
        "run_id": "run-reject-a",
        "type": "receipt",
        "event_class": "observation",
        "occurred_at": "2026-01-05T08:15:00Z",
        "source_id": "wms.receiving",
        "source_seq": 1,
        "schema_version": 1,
        "supersedes_event_id": None,
        "gtin": "01234567890123",
        "lot_id": "LOT-1",
        "to_location": "DOCK-1",
        "qty": "1.000",
        "uom": "EA",
        "note": "free text must be rejected",
    }
    with TestClient(app) as client:
        invalid = client.post("/v1/events", json=receipt, headers=headers)
        assert invalid.status_code == 422
        control = dict(receipt)
        control.update(
            {
                "type": "adjustment",
                "event_class": "control",
                "approval_id": str(uuid4()),
                "location": "BIN-A-01",
                "direction": "increase",
            }
        )
        control.pop("note", None)
        control.pop("to_location", None)
        rejected = client.post("/v1/events", json=control, headers=headers)
        assert rejected.status_code == 403
    reasons = [row["reason_code"] for row in log.rejections]
    assert reasons == ["contract_invalid", "control_path_rejected"]
    assert all(len(row["raw_sha256"]) == 64 for row in log.rejections)
    assert all("note" not in row for row in log.rejections)

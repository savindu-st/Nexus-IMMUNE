from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.event_log import InMemoryEventLog

pytestmark = pytest.mark.api

HEADERS = {"X-Immune-Demo-Role": "ingest"}


def _fixture(name: str) -> dict[str, object]:
    from pathlib import Path

    path = Path(__file__).parents[2] / "fixtures" / "events" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_health_readiness_and_metrics(api_client: TestClient) -> None:
    health = api_client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    ready = api_client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["storage"] == "in-memory"
    metrics = api_client.get("/metrics")
    assert metrics.status_code == 200
    assert "immune_http_requests" in metrics.text


def test_event_submission_is_idempotent(api_client: TestClient) -> None:
    payload = _fixture("receipt")
    first = api_client.post("/v1/events", json=payload, headers=HEADERS)
    assert first.status_code == 202
    assert first.json()["duplicate"] is False
    assert first.json()["offset"] == 1
    second = api_client.post("/v1/events", json=payload, headers=HEADERS)
    assert second.status_code == 200
    assert second.json()["duplicate"] is True


def test_changed_event_with_same_sequence_is_422(api_client: TestClient) -> None:
    payload = _fixture("receipt")
    assert api_client.post("/v1/events", json=payload, headers=HEADERS).status_code == 202
    changed = {**payload, "qty": "13.000"}
    response = api_client.post("/v1/events", json=changed, headers=HEADERS)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "EVENT_SEQUENCE_CONFLICT"
    assert set(body) >= {"type", "title", "status", "detail", "instance", "code", "trace_id"}


def test_demo_auth_is_explicit(api_client: TestClient) -> None:
    response = api_client.post("/v1/events", json=_fixture("receipt"))
    assert response.status_code == 401
    assert response.json()["code"] == "DEMO_ROLE_REQUIRED"


def test_oidc_mode_refuses_ingest_in_phase_zero() -> None:
    app = create_app(
        Settings(env="test", auth_mode="oidc"),
        store=InMemoryEventLog(FixedClock()),
    )
    with TestClient(app) as client:
        response = client.post(
            "/v1/events", json=_fixture("receipt"), headers={"Authorization": "Bearer x"}
        )
    assert response.status_code == 503
    assert response.json()["code"] == "AUTH_NOT_CONFIGURED"


def test_contract_violations_do_not_echo_payload(api_client: TestClient) -> None:
    payload = {**_fixture("receipt"), "note": "secret free text"}
    response = api_client.post("/v1/events", json=payload, headers=HEADERS)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "INVALID_EVENT"
    assert "secret free text" not in response.text
    assert body["invalid_fields"] == ["receipt.note"]


@pytest.mark.parametrize(
    "payload_name",
    ["invalid_signed_qty", "invalid_non_utc", "invalid_unknown_version", "invalid_float_qty"],
)
def test_invalid_events_are_rejected(api_client: TestClient, payload_name: str) -> None:
    response = api_client.post("/v1/events", json=_fixture(payload_name), headers=HEADERS)
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_EVENT"


def test_control_events_are_rejected_at_the_public_gateway(api_client: TestClient) -> None:
    response = api_client.post("/v1/events", json=_fixture("adjustment"), headers=HEADERS)
    assert response.status_code == 403
    assert response.json()["code"] == "CONTROL_PATH_REQUIRED"


def test_invalid_json_and_media_type(api_client: TestClient) -> None:
    bad_json = api_client.post(
        "/v1/events",
        content=b"{not json",
        headers={**HEADERS, "Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400
    assert bad_json.json()["code"] == "INVALID_JSON"
    wrong_type = api_client.post(
        "/v1/events",
        content=b"{}",
        headers={**HEADERS, "Content-Type": "text/plain"},
    )
    assert wrong_type.status_code == 415
    assert wrong_type.json()["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_trace_id_is_echoed_and_logged(api_client: TestClient) -> None:
    trace = "trace-test-123"
    response = api_client.get("/healthz", headers={"X-Trace-Id": trace})
    assert response.status_code == 200
    assert response.headers["X-Trace-Id"] == trace
    not_found = api_client.get("/does-not-exist", headers={"X-Trace-Id": trace})
    assert not_found.status_code == 404
    assert not_found.json()["code"] == "NOT_FOUND"
    assert not_found.json()["trace_id"] == trace


def test_generated_openapi_contains_gateway_paths(api_client: TestClient) -> None:
    spec = api_client.get("/openapi.json").json()
    assert spec["openapi"].startswith("3.1")
    assert "/v1/events" in spec["paths"]
    assert "/healthz" in spec["paths"]
    assert "/metrics" in spec["paths"]

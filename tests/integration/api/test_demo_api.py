from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.triage import InMemoryAuditRepository
from immune.application.scenario_player import (
    InMemoryScenarioStateStore,
    ScenarioControlService,
)

pytestmark = pytest.mark.demo

ADMIN = {"X-Immune-Demo-Role": "admin"}
VIEWER = {"X-Immune-Demo-Role": "viewer"}


def _client() -> TestClient:
    clock = FixedClock()
    audit = InMemoryAuditRepository()
    control = ScenarioControlService(
        store=InMemoryScenarioStateStore(), clock=clock, audit_repository=audit
    )
    app = create_app(
        Settings(env="demo"),
        store=InMemoryEventLog(clock),
        audit_repository=audit,
        scenario_control=control,
        clock=clock,
    )
    return TestClient(app)


def test_demo_controls_require_admin_and_idempotency() -> None:
    with _client() as client:
        listing = client.get("/v1/demo/scenarios", headers=VIEWER)
        assert listing.status_code == 403
        assert listing.json()["code"] == "ROLE_REQUIRED"
        missing = client.post("/v1/demo/scenarios/demo_7day_a/start", headers=ADMIN)
        assert missing.status_code == 422
        assert missing.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_start_pause_resume_reset_and_idempotent_replay() -> None:
    with _client() as client:
        listing = client.get("/v1/demo/scenarios", headers=ADMIN)
        assert listing.status_code == 200
        assert any(item["scenario_id"] == "demo_7day_a" for item in listing.json()["items"])
        headers = {**ADMIN, "Idempotency-Key": "start-1"}
        started = client.post(
            "/v1/demo/scenarios/demo_7day_a/start",
            headers=headers,
            json={"run_id": "demo-7day-a", "speed": 2016.0},
        )
        assert started.status_code == 200
        assert started.json()["status"] == "running"
        replay = client.post(
            "/v1/demo/scenarios/demo_7day_a/start",
            headers=headers,
            json={"run_id": "demo-7day-a", "speed": 2016.0},
        )
        assert replay.json() == started.json()

        paused = client.post(
            "/v1/demo/scenarios/demo_7day_a/pause",
            headers={**ADMIN, "Idempotency-Key": "pause-1"},
        )
        assert paused.json()["status"] == "paused"
        resumed = client.post(
            "/v1/demo/scenarios/demo_7day_a/resume",
            headers={**ADMIN, "Idempotency-Key": "resume-1"},
        )
        assert resumed.json()["status"] == "running"
        reset = client.post(
            "/v1/demo/scenarios/demo_7day_a/reset",
            headers={**ADMIN, "Idempotency-Key": "reset-1"},
            json={},
        )
        assert reset.json()["status"] == "running"
        assert reset.json()["run_id"] != "demo-7day-a"
        assert reset.json()["offset"] == 0

        audit = client.get("/v1/runs/demo-7day-a/audit", headers=VIEWER)
        assert audit.status_code == 200
        assert len(audit.json()["items"]) >= 1
        verification = client.get("/v1/runs/demo-7day-a/audit/verify", headers=VIEWER)
        assert verification.status_code == 200
        assert verification.json()["audit_chain_ok"] is True
        assert verification.json()["audit_anchor_ok"] is None


def test_unknown_scenario_is_404() -> None:
    with _client() as client:
        response = client.get("/v1/demo/scenarios/nope", headers=ADMIN)
        assert response.status_code == 404
        assert response.json()["code"] == "SCENARIO_NOT_FOUND"


def test_demo_routes_are_absent_outside_demo_mode() -> None:
    clock = FixedClock()
    app = create_app(Settings(env="test"), store=InMemoryEventLog(clock))
    with TestClient(app) as client:
        response = client.get("/v1/demo/scenarios", headers=ADMIN)
        assert response.status_code == 404

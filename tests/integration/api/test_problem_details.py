from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.problems import problem_response
from immune.adapters.api.settings import Settings
from immune.adapters.demo import run_in_memory
from immune.adapters.simulator.scenario import ScenarioSpec

pytestmark = pytest.mark.api

READ = {"X-Immune-Demo-Role": "viewer"}
CONTROLLER = {"X-Immune-Demo-Role": "controller", "Idempotency-Key": "problem-1"}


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


def _assert_problem(response, status: int) -> None:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert set(body) >= {"type", "title", "status", "detail", "instance", "code", "trace_id"}
    assert body["status"] == status
    assert "secret" not in body["detail"].lower()


def test_failure_class_matrix() -> None:
    spec, run = _run()
    with _client(run) as client:
        missing_role = client.get(f"/v1/cases?run_id={spec.run_id}")
        _assert_problem(missing_role, 401)

        forbidden = client.post(
            f"/v1/cases/{uuid4()}/outcome",
            headers={**READ, "Idempotency-Key": "forbidden"},
            json={"outcome": "confirmed", "source": "human", "expected_case_version": 0},
        )
        _assert_problem(forbidden, 403)

        not_found = client.get(f"/v1/cases/{uuid4()}", headers=READ)
        _assert_problem(not_found, 404)

        wrong_method = client.post("/v1/cases", headers=READ, json={})
        _assert_problem(wrong_method, 405)

        unsupported = client.post(
            "/v1/events",
            headers={"X-Immune-Demo-Role": "ingest", "Content-Type": "text/plain"},
            content=b"not-json",
        )
        _assert_problem(unsupported, 415)

        invalid_json = client.post(
            "/v1/events",
            headers={"X-Immune-Demo-Role": "ingest", "Content-Type": "application/json"},
            content=b"{",
        )
        _assert_problem(invalid_json, 400)

        invalid_query = client.get(f"/v1/cases?run_id={spec.run_id}&status=NOPE", headers=READ)
        _assert_problem(invalid_query, 422)

        case_id = client.get(f"/v1/cases?run_id={spec.run_id}", headers=READ).json()["items"][0][
            "case_id"
        ]
        stale = client.post(
            f"/v1/cases/{case_id}/outcome",
            headers=CONTROLLER,
            json={"outcome": "confirmed", "source": "human", "expected_case_version": 999},
        )
        _assert_problem(stale, 409)


class _BrokenStore:
    def append(self, event):
        raise RuntimeError("not used")

    def append_batch(self, events):
        raise RuntimeError("not used")

    def head(self, run_id: str) -> int:
        raise RuntimeError("boom")

    def count_events(self, run_id: str) -> int:
        raise RuntimeError("boom")


def test_internal_error_does_not_echo_a_traceback_or_payload() -> None:
    app = create_app(Settings(env="test"), store=_BrokenStore())
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/v1/runs/run-secret/metrics", headers=READ)
    _assert_problem(response, 500)
    assert "boom" not in response.json()["detail"]


def test_rate_limit_and_unavailable_problem_shapes() -> None:
    app = FastAPI()

    @app.get("/rate")
    def rate(request: Request):
        return problem_response(
            request,
            status=429,
            code="RATE_LIMITED",
            title="Rate limited",
            detail="Retry later.",
        )

    @app.get("/unavailable")
    def unavailable(request: Request):
        return problem_response(
            request,
            status=503,
            code="NOT_READY",
            title="Service not ready",
            detail="The database is unavailable.",
        )

    with TestClient(app) as client:
        _assert_problem(client.get("/rate"), 429)
        _assert_problem(client.get("/unavailable"), 503)

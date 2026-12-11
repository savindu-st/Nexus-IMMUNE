from __future__ import annotations

import contextlib
import hashlib
import json
import threading
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest

from immune.ui import server
from immune.ui.app import API_CALLS
from immune.ui.contract import (
    ALLOWED_QUERY_PARAMS,
    is_allowed_get,
    is_allowed_post,
    role_for,
)

pytestmark = pytest.mark.unit

RUN_ID = "run-2026-01-05-a"
CASE_ID = "0192f4c1-0000-7000-8000-0000000000c1"
PLAN_ID = "0192f4c1-0000-7000-8000-0000000000b1"
SCENARIO_ID = "demo_7day_a"


def _path(template: str) -> str:
    value = template.replace("{case_id}", CASE_ID)
    value = value.replace("{plan_id}", PLAN_ID)
    value = value.replace("{run_id}", RUN_ID)
    return value.replace("{scenario_id}", SCENARIO_ID)


@contextlib.contextmanager
def running_server() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3)


def _request(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    request = Request(url, data=data, method=method, headers=headers or {})
    try:
        with urlopen(request, timeout=3) as response:
            return response.status, dict(response.headers), response.read()
    except HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


@pytest.fixture()
def static_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "index.html").write_text("<!doctype html><title>console</title>", encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app-abc.js").write_text("console.log('ok')", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    monkeypatch.setattr(server, "STATIC_DIR", tmp_path)
    return tmp_path


def test_allowlists_accept_every_documented_ui_call() -> None:
    for method, template in API_CALLS:
        path = _path(template)
        if method == "GET":
            assert is_allowed_get(path), path
        else:
            assert is_allowed_post(path), path


def test_allowlists_reject_unknown_traversal_and_extra_segments() -> None:
    for path in (
        "/v1/ui-does-not-exist",
        "/v1/cases/../../etc/passwd",
        "/v1/cases/not-a-uuid",
        "/v1/cases/0192f4c1-0000-7000-8000-0000000000c1/extra",
        "/v1/runs/run-a/audit?limit=1",
        "/v1/demo/scenarios/demo_7day_a",
        "/v1/demo/scenarios/demo_7day_a/delete",
    ):
        assert not is_allowed_get(path), path
        assert not is_allowed_post(path), path


def test_roles_are_chosen_by_the_bff() -> None:
    assert role_for("/v1/cases") == "viewer"
    assert role_for("/v1/runs/run-a/audit") == "viewer"
    assert role_for("/v1/demo/scenarios") == "admin"
    assert role_for(f"/v1/demo/scenarios/{SCENARIO_ID}/start") == "admin"


def test_query_parameters_are_filtered_to_the_allowlist() -> None:
    params = server._filtered_params("run_id=run-a&evil=1&limit=20&limit=30&status=OPEN")
    assert params == {"run_id": "run-a", "limit": "20", "status": "OPEN"}
    assert "evil" not in params
    assert (
        frozenset({"run_id", "status", "archetype_family", "cursor", "limit", "family"})
        == ALLOWED_QUERY_PARAMS
    )


def test_session_token_is_stable_and_contains_no_secret() -> None:
    first = server.session_payload()
    second = server.session_payload()
    assert first == second
    assert first["demo_mode"] in {True, False}
    assert len(first["csrf_token"]) == 64
    assert server.CSRF_SECRET not in json.dumps(first)


def test_static_host_headers_and_spa_fallback(static_dir: Path) -> None:
    del static_dir
    with running_server() as base:
        status, headers, body = _request(f"{base}/")
        assert status == 200
        assert b"console" in body
        assert headers["Cache-Control"] == "no-store"
        assert "unsafe-inline" not in headers["Content-Security-Policy"]
        assert headers["X-Frame-Options"] == "DENY"

        status, headers, body = _request(f"{base}/cases/{CASE_ID}")
        assert status == 200
        assert b"console" in body

        status, headers, body = _request(f"{base}/assets/app-abc.js")
        assert status == 200
        assert headers["Cache-Control"] == "public, max-age=31536000, immutable"
        assert b"console.log" in body

        status, _, _ = _request(f"{base}/assets/missing.js")
        assert status == 404

        status, _, _ = _request(f"{base}/assets/%2e%2e/index.html")
        assert status == 404


def test_health_and_session_are_json(static_dir: Path) -> None:
    del static_dir
    with running_server() as base:
        status, headers, body = _request(f"{base}/healthz")
        assert status == 200
        assert headers["Content-Type"].startswith("application/json")
        assert json.loads(body)["service"] == "immune-ui"

        status, _, body = _request(f"{base}/ui-api/session")
        assert status == 200
        payload = json.loads(body)
        assert set(payload) == {"env", "demo_mode", "run_id", "csrf_token", "version"}


def test_missing_build_returns_a_clear_503(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "STATIC_DIR", tmp_path)
    with running_server() as base:
        status, headers, body = _request(f"{base}/")
        assert status == 503
        assert headers["Content-Type"].startswith("text/html")
        assert b"Console build missing" in body
        assert b"npm run build" in body


def test_proxy_forwards_allowlisted_paths_role_and_headers(
    static_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    del static_dir
    calls: list[dict[str, object]] = []

    class FakeClient:
        def __init__(self, base_url: str, *, role: str = "viewer", timeout: float = 5.0) -> None:
            del base_url, timeout
            self.role = role

        def request(
            self,
            method: str,
            path: str,
            *,
            params: dict[str, object] | None = None,
            body: dict[str, object] | None = None,
            role: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> dict[str, object]:
            calls.append(
                {
                    "method": method,
                    "path": path,
                    "params": params,
                    "body": body,
                    "role": role or self.role,
                    "headers": headers,
                }
            )
            return {"ok": True}

    monkeypatch.setattr(server, "QueryClient", FakeClient)
    monkeypatch.setattr(server, "DEMO_MODE", True)

    with running_server() as base:
        status, _, body = _request(f"{base}/ui-api/v1/cases?run_id=run-a&evil=1&limit=20")
        assert status == 200
        assert json.loads(body) == {"ok": True}
        assert calls[-1]["path"] == "/v1/cases"
        assert calls[-1]["params"] == {"run_id": "run-a", "limit": "20"}
        assert calls[-1]["role"] == "viewer"

        status, _, _ = _request(f"{base}/ui-api/v1/demo/scenarios")
        assert status == 200
        assert calls[-1]["role"] == "admin"

        status, _, _ = _request(
            f"{base}/ui-api/v1/demo/scenarios/{SCENARIO_ID}/start", method="POST"
        )
        assert status == 403

        csrf = server.session_payload()["csrf_token"]
        status, _, _ = _request(
            f"{base}/ui-api/v1/demo/scenarios/{SCENARIO_ID}/start",
            method="POST",
            data=b"{}",
            headers={"X-Immune-CSRF": str(csrf)},
        )
        assert status == 400

        status, _, _ = _request(
            f"{base}/ui-api/v1/demo/scenarios/{SCENARIO_ID}/start",
            method="POST",
            data=b'{"speed": 2016}',
            headers={"X-Immune-CSRF": str(csrf), "Idempotency-Key": "idem-1"},
        )
        assert status == 200
        assert calls[-1]["path"] == f"/v1/demo/scenarios/{SCENARIO_ID}/start"
        assert calls[-1]["role"] == "admin"
        assert calls[-1]["headers"] == {"Idempotency-Key": "idem-1"}
        assert calls[-1]["body"] == {"speed": 2016}


def test_unknown_ui_api_path_is_rejected(static_dir: Path) -> None:
    del static_dir
    with running_server() as base:
        status, _, body = _request(f"{base}/ui-api/v1/not-real")
        assert status == 404
        payload = json.loads(body)
        assert payload["code"] == "UI_PATH_NOT_ALLOWED"


def test_pilot_mode_disables_demo_mutations(
    static_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    del static_dir
    monkeypatch.setattr(server, "DEMO_MODE", False)
    with running_server() as base:
        csrf = server.session_payload()["csrf_token"]
        status, _, body = _request(
            f"{base}/ui-api/v1/demo/scenarios/{SCENARIO_ID}/start",
            method="POST",
            data=b"{}",
            headers={"X-Immune-CSRF": str(csrf), "Idempotency-Key": "idem-1"},
        )
        assert status == 404
        assert json.loads(body)["code"] == "NOT_FOUND"


def test_csrf_token_matches_the_documented_derivation() -> None:
    expected = hashlib.sha256(f"{server.CSRF_SECRET}:ui-session".encode()).hexdigest()
    assert expected == server.CSRF_TOKEN
    assert uuid4().hex not in server.CSRF_TOKEN

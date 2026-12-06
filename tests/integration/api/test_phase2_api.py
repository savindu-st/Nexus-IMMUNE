from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.demo_phase2 import run_in_memory
from immune.adapters.simulator.phase2 import Phase2ScenarioSpec

pytestmark = pytest.mark.api
READ = {"X-Immune-Demo-Role": "viewer"}


def _run():
    spec = replace(Phase2ScenarioSpec.from_path(), horizon_hours=8)
    return spec, run_in_memory(spec)


def _client(run) -> TestClient:
    app = create_app(
        Settings(env="test"),
        store=run.event_log,
        case_repository=run.case_repository,
        runtime_repository=run.runtime_repository,
    )
    return TestClient(app)


def test_watermarks_and_corrections_are_queryable() -> None:
    spec, run = _run()
    with _client(run) as client:
        watermarks = client.get(f"/v1/runs/{spec.run_id}/watermarks", headers=READ)
        assert watermarks.status_code == 200
        body = watermarks.json()
        assert body["tick_index"] > 0
        assert body["global_watermark"]
        assert {source["source_id"] for source in body["sources"]} >= {
            "clock",
            "wms.receiving",
        }
        assert any(gap["source_id"] == "wms.receiving" for gap in body["gaps"])

        corrections = client.get(f"/v1/runs/{spec.run_id}/corrections", headers=READ)
        assert corrections.status_code == 200
        items = corrections.json()["items"]
        assert len(items) >= 2
        assert all("payload" not in item for item in items)
        assert all(len(item["new_state_hash"]) == 64 for item in items)

        page = client.get(f"/v1/runs/{spec.run_id}/corrections?limit=1", headers=READ).json()
        assert len(page["items"]) == 1
        next_page = client.get(
            f"/v1/runs/{spec.run_id}/corrections?limit=1&cursor={page['next_cursor']}",
            headers=READ,
        )
        assert next_page.status_code == 200
        assert next_page.json()["items"][0]["correction_id"] != page["items"][0]["correction_id"]


def test_case_and_evidence_surface_the_canonical_basis() -> None:
    spec, run = _run()
    with _client(run) as client:
        listing = client.get(f"/v1/cases?run_id={spec.run_id}", headers=READ).json()
        assert len(listing["items"]) == 2
        case_id = listing["items"][0]["case_id"]
        detail = client.get(f"/v1/cases/{case_id}", headers=READ).json()
        assert detail["provisional_basis"] is False
        assert detail["canonical_state_revision"] is not None
        assert detail["finalized_at"]
        evidence = client.get(f"/v1/cases/{case_id}/evidence", headers=READ).json()["items"]
        canonical = [card for card in evidence if card["state_basis"] == "canonical"]
        assert canonical
        assert canonical[-1]["state_hash_version"] == "twin.v2"
        assert canonical[-1]["feature_window_ids"]
        metrics = client.get(f"/v1/runs/{spec.run_id}/metrics", headers=READ).json()
        assert metrics["state_hash_version"] == "twin.v2"
        assert metrics["correction_count"] >= 2
        assert metrics["finalization_lag_p95_ms"] >= 0


def test_unknown_runs_and_cursors_are_rfc7807() -> None:
    spec, run = _run()
    with _client(run) as client:
        missing = client.get("/v1/runs/run-missing/watermarks", headers=READ)
        assert missing.status_code == 404
        assert missing.json()["code"] == "RUN_NOT_FOUND"
        bad = client.get(f"/v1/runs/{spec.run_id}/corrections?cursor=not-a-cursor", headers=READ)
        assert bad.status_code == 400
        assert bad.json()["code"] == "INVALID_CURSOR"

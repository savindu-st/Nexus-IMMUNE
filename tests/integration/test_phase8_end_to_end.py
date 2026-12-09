from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryAuditRepository
from immune.application.scenario_player import (
    InMemoryScenarioStateStore,
    ScenarioControlService,
    ScenarioPlayer,
)
from immune.demo.runtime import DemoDatasetSource, seed_scenario
from immune.ui.app import render_index

pytestmark = pytest.mark.phase8


class _ClientSubmitter:
    def __init__(self, client: TestClient) -> None:
        self._client = client
        self.accepted = 0
        self.duplicates = 0

    def submit(self, event) -> bool:
        response = self._client.post(
            "/v1/events",
            json=event.model_dump(mode="json"),
            headers={"X-Immune-Demo-Role": "ingest", "Content-Type": "application/json"},
        )
        assert response.status_code in {200, 202}, response.text
        duplicate = bool(response.json().get("duplicate"))
        if duplicate:
            self.duplicates += 1
        else:
            self.accepted += 1
        return not duplicate


def _scenario(path: Path) -> Path:
    payload = {
        "name": "phase8_e2e",
        "version": 1,
        "run_id": "demo-phase8-e2e",
        "seed": 123,
        "start": "2026-05-04T00:00:00Z",
        "days": 1,
        "tick_minutes": 60,
        "split": "calibration",
        "noise_profile": "profile-clean.v1",
        "demand": {
            "mode": "synthetic",
            "sku_count": 2,
            "receipts_per_day": 1,
            "orders_per_day": 0,
            "moves_per_day": 0,
            "temperature_readings_per_day": 1,
            "unit_value_cents": 500,
        },
        "archetypes": [],
        "injections_per_archetype": 0,
        "legitimate_patterns": ["quiet_night"],
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _app(clock: FixedClock) -> tuple[FastAPI, ScenarioControlService]:
    audit = InMemoryAuditRepository()
    control = ScenarioControlService(
        store=InMemoryScenarioStateStore(), clock=clock, audit_repository=audit
    )
    app = create_app(
        Settings(env="demo"),
        store=InMemoryEventLog(clock),
        case_repository=InMemoryCaseRepository(),
        audit_repository=audit,
        scenario_control=control,
        clock=clock,
    )
    return app, control


@pytest.mark.parametrize("run_index", [1, 2])
def test_seeded_scenario_plays_through_the_gateway(run_index: int, tmp_path: Path) -> None:
    manifest = seed_scenario(scenario_path=_scenario(tmp_path / "e2e.yaml"), out_root=tmp_path)
    source = DemoDatasetSource(tmp_path)
    clock = FixedClock()
    app, control = _app(clock)
    with TestClient(app) as client:
        control.start(manifest.scenario_id, run_id=manifest.run_id, speed=1_000_000.0)
        submitter = _ClientSubmitter(client)
        player = ScenarioPlayer(
            store=control._store,
            submitter=submitter,
            clock=clock,
            events_source=source,
            max_batch=10_000,
        )
        state = player.advance(manifest.scenario_id, wall_seconds=10_000)
        assert state.status.value == "completed"
        assert state.offset == len(source.events(manifest.scenario_id))
        assert submitter.accepted == manifest.event_count
        metrics = client.get(
            f"/v1/runs/{manifest.run_id}/metrics",
            headers={"X-Immune-Demo-Role": "viewer"},
        )
        assert metrics.status_code == 200
        assert metrics.json()["events_ingested"] == manifest.event_count
        audit = client.get(
            f"/v1/runs/{manifest.run_id}/audit",
            headers={"X-Immune-Demo-Role": "viewer"},
        )
        assert audit.status_code == 200
        assert any(item["event_type"] == "demo.scenario_started" for item in audit.json()["items"])
        html = render_index([], manifest.run_id)
        assert "No cases yet" in html

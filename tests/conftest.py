from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.domain.events import parse_event

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "events"


@pytest.fixture(scope="session")
def event_fixtures() -> dict[str, dict[str, object]]:
    fixtures: dict[str, dict[str, object]] = {}
    for path in sorted(FIXTURE_DIR.glob("*.json")):
        if path.name.startswith("invalid_"):
            continue
        fixtures[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return fixtures


@pytest.fixture(scope="session")
def valid_fixture_names() -> list[str]:
    return sorted(
        path.stem for path in FIXTURE_DIR.glob("*.json") if not path.name.startswith("invalid_")
    )


@pytest.fixture
def fixed_clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def event_log(fixed_clock: FixedClock) -> InMemoryEventLog:
    return InMemoryEventLog(fixed_clock)


@pytest.fixture
def parsed_events(event_fixtures: dict[str, dict[str, object]]) -> dict[str, object]:
    return {name: parse_event(payload) for name, payload in event_fixtures.items()}


@pytest.fixture
def api_client() -> TestClient:
    app = create_app(Settings(env="test"), store=InMemoryEventLog(FixedClock()))
    with TestClient(app) as client:
        yield client


def fixture_payload(name: str) -> dict[str, object]:
    return json.loads((FIXTURE_DIR / f"{name}.json").read_text(encoding="utf-8"))

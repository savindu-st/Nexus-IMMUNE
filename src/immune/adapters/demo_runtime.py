"""Demo state, deterministic ID rewriting and gateway submission (Phase 8).

These are pure adapters: no evaluation, dataset or CLI imports. The dataset/seed/play
orchestration lives in :mod:`immune.demo`, which is allowed to compose adapters and the Phase 3
evaluation code without breaking the dependency rule.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from immune.application.scenario_player import ScenarioState
from immune.domain.events import EventPayload
from immune.domain.ids import simulated_event_id

DEFAULT_STATE_DIR = Path(os.getenv("IMMUNE_STATE_DIR") or "/tmp/immune")


def scenario_catalog(directory: Path | None = None) -> dict[str, dict[str, Any]]:
    """Describe the committed demo scenarios without importing the evaluation package."""
    root = (
        Path(directory)
        if directory is not None
        else Path(os.getenv("IMMUNE_SCENARIO_DIR") or "configs/scenarios")
    )
    catalog: dict[str, dict[str, Any]] = {}
    for path in sorted(root.glob("demo_*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            continue
        scenario_id = path.stem
        catalog[scenario_id] = {
            "scenario_id": scenario_id,
            "name": str(raw.get("name", scenario_id)),
            "run_id": str(raw.get("run_id", "")),
            "seed": int(raw.get("seed", 0)),
            "days": int(raw.get("days", 0)),
            "tick_minutes": int(raw.get("tick_minutes", 0)),
            "split": str(raw.get("split", "")),
            "noise_profile": str(raw.get("noise_profile", "")),
            "archetypes": [str(item) for item in raw.get("archetypes", [])],
            "injections_per_archetype": int(raw.get("injections_per_archetype", 0)),
            "path": str(path),
        }
    return catalog


class JsonScenarioStateStore:
    def __init__(self, root: Path = DEFAULT_STATE_DIR) -> None:
        self._root = Path(root) / "scenarios"
        self._lock = threading.RLock()

    def _path(self, scenario_id: str) -> Path:
        safe = "".join(
            character for character in scenario_id if character.isalnum() or character in "-_"
        )
        if not safe:
            raise ValueError("invalid scenario id")
        return self._root / f"{safe}.json"

    def load(self, scenario_id: str) -> ScenarioState | None:
        path = self._path(scenario_id)
        with self._lock:
            if not path.is_file():
                return None
            return ScenarioState.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def save(self, state: ScenarioState) -> None:
        path = self._path(state.scenario_id)
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(state.to_dict(), sort_keys=True), encoding="utf-8")
            os.replace(temporary, path)

    def list_states(self) -> Sequence[ScenarioState]:
        with self._lock:
            if not self._root.is_dir():
                return ()
            states = [
                ScenarioState.from_dict(json.loads(path.read_text(encoding="utf-8")))
                for path in sorted(self._root.glob("*.json"))
            ]
        return tuple(states)


class RunRewriter:
    """Rewrite deterministic IDs when reset starts a new run, never mutate the source data."""

    def __init__(self) -> None:
        self._run_id: str | None = None
        self._ids: dict[UUID, UUID] = {}

    def __call__(self, event: EventPayload, run_id: str) -> EventPayload:
        if event.run_id == run_id:
            return event
        if self._run_id != run_id:
            self._run_id = run_id
            self._ids = {}
        new_id = simulated_event_id(run_id, event.source_id, event.source_seq)
        self._ids[event.event_id] = new_id
        supersedes = event.supersedes_event_id
        update: dict[str, Any] = {
            "run_id": run_id,
            "event_id": new_id,
            "supersedes_event_id": (
                self._ids.get(supersedes, supersedes) if supersedes is not None else None
            ),
        }
        return event.model_copy(update=update)


class GatewayEventSubmitter:
    def __init__(self, base_url: str, *, timeout: float = 10.0, retries: int = 5) -> None:
        self._base = base_url.rstrip("/")
        self._timeout = timeout
        self._retries = retries
        self.accepted = 0
        self.duplicates = 0

    def submit(self, event: EventPayload) -> bool:
        body = json.dumps(event.model_dump(mode="json"), sort_keys=True).encode("utf-8")
        request = urllib.request.Request(
            self._base + "/v1/events",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-Immune-Demo-Role": "ingest",
            },
        )
        last_error: Exception | None = None
        for attempt in range(self._retries):
            try:
                with urllib.request.urlopen(request, timeout=self._timeout) as response:
                    payload = json.loads(response.read().decode("utf-8") or "{}")
                    duplicate = bool(payload.get("duplicate", False))
                    if duplicate:
                        self.duplicates += 1
                    else:
                        self.accepted += 1
                    return not duplicate
            except urllib.error.HTTPError as exc:
                if exc.code in {409, 422}:
                    raise
                last_error = exc
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                last_error = exc
            if attempt + 1 < self._retries:
                time.sleep(min(2.0, 0.1 * (2**attempt)))
        raise RuntimeError("gateway unavailable after retries") from last_error


__all__ = [
    "DEFAULT_STATE_DIR",
    "GatewayEventSubmitter",
    "JsonScenarioStateStore",
    "RunRewriter",
    "scenario_catalog",
]

"""Demo-only scenario control API (Phase 8, DEMO6 / ADR-0036).

The router is mounted only when ``IMMUNE_ENV=demo``. Every mutation requires the admin role,
an ``Idempotency-Key`` and writes one audit entry. Reset starts a new run id; it never deletes
events or audit rows. In pilot mode the router is absent, so the paths return 404 rather than
403.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from immune.adapters.api.problems import ApiProblem
from immune.application.scenario_player import ScenarioControlService, ScenarioState


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str | None = Field(default=None, max_length=128)
    speed: float | None = Field(default=None, gt=0, le=1_000_000)


class _IdempotencyCache:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._values: dict[tuple[str, str], dict[str, Any]] = {}

    def get(self, scenario_id: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._values.get((scenario_id, key))
            return dict(value) if value is not None else None

    def put(self, scenario_id: str, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            if len(self._values) > 1_000:
                self._values.clear()
            self._values[(scenario_id, key)] = dict(value)


def _state_payload(
    state: ScenarioState | None,
    *,
    descriptor: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    body = (
        state.to_dict()
        if state is not None
        else {
            "scenario_id": descriptor["scenario_id"] if descriptor else None,
            "run_id": descriptor["run_id"] if descriptor else None,
            "status": "idle",
            "offset": 0,
            "speed": 0.0,
            "elapsed_seconds": 0.0,
            "started_at": None,
            "updated_at": None,
            "last_error": None,
        }
    )
    if descriptor is not None:
        body["scenario"] = dict(descriptor)
    return body


def create_demo_router(
    *,
    control_provider: Callable[[], ScenarioControlService | None],
    catalog: Callable[[], Mapping[str, Mapping[str, Any]]],
    require_admin: Callable[..., str],
    require_idempotency: Callable[..., str],
) -> APIRouter:
    router = APIRouter(tags=["demo"])
    cache = _IdempotencyCache()

    def _control() -> ScenarioControlService:
        value = control_provider()
        if value is None:
            raise ApiProblem(404, "NOT_FOUND", "Not found", "The demo control plane is disabled.")
        return value

    def _descriptor(scenario_id: str) -> Mapping[str, Any]:
        descriptor = catalog().get(scenario_id)
        if descriptor is None:
            raise ApiProblem(
                404, "SCENARIO_NOT_FOUND", "Scenario not found", "The scenario is not seeded."
            )
        return descriptor

    @router.get("/v1/demo/scenarios")
    def list_scenarios(_: str = Depends(require_admin)) -> dict[str, Any]:
        states = {state.scenario_id: state for state in _control().list()}
        items = []
        for scenario_id, descriptor in sorted(catalog().items()):
            items.append(_state_payload(states.get(scenario_id), descriptor=descriptor))
        return {"items": items, "next_cursor": None}

    @router.get("/v1/demo/scenarios/{scenario_id}")
    def get_scenario(scenario_id: str, _: str = Depends(require_admin)) -> dict[str, Any]:
        descriptor = _descriptor(scenario_id)
        return _state_payload(_control().get(scenario_id), descriptor=descriptor)

    def _mutate(
        *,
        scenario_id: str,
        key: str,
        operation: str,
        run_id: str | None = None,
        speed: float | None = None,
        role: str,
    ) -> dict[str, Any]:
        cached = cache.get(scenario_id, key)
        if cached is not None:
            return cached
        descriptor = _descriptor(scenario_id)
        if operation == "start":
            base_run = run_id or str(descriptor["run_id"])
        elif operation == "reset":
            current = _control().get(scenario_id)
            base_run = run_id or (
                f"{descriptor['run_id']!s}-r{int(current.run_id.rsplit('-r', 1)[-1]) + 1}"
                if current is not None and "-r" in current.run_id
                else f"{descriptor['run_id']!s}-r2"
            )
        else:
            base_run = None
        if operation == "start":
            state = _control().start(
                scenario_id, run_id=str(base_run), speed=speed, actor_role=role
            )
        elif operation == "pause":
            state = _control().pause(scenario_id, actor_role=role)
        elif operation == "resume":
            state = _control().resume(scenario_id, actor_role=role)
        elif operation == "reset":
            state = _control().reset(
                scenario_id, run_id=str(base_run), speed=speed, actor_role=role
            )
        else:  # pragma: no cover - route construction is closed
            raise ApiProblem(400, "INVALID_OPERATION", "Invalid operation", "Unknown operation.")
        payload = _state_payload(state, descriptor=descriptor)
        cache.put(scenario_id, key, payload)
        return payload

    @router.post("/v1/demo/scenarios/{scenario_id}/start")
    def start_scenario(
        scenario_id: str,
        body: StartRequest,
        role: str = Depends(require_admin),
        key: str = Depends(require_idempotency),
    ) -> dict[str, Any]:
        return _mutate(
            scenario_id=scenario_id,
            key=key,
            operation="start",
            run_id=body.run_id,
            speed=body.speed,
            role=role,
        )

    @router.post("/v1/demo/scenarios/{scenario_id}/pause")
    def pause_scenario(
        scenario_id: str,
        role: str = Depends(require_admin),
        key: str = Depends(require_idempotency),
    ) -> dict[str, Any]:
        return _mutate(scenario_id=scenario_id, key=key, operation="pause", role=role)

    @router.post("/v1/demo/scenarios/{scenario_id}/resume")
    def resume_scenario(
        scenario_id: str,
        role: str = Depends(require_admin),
        key: str = Depends(require_idempotency),
    ) -> dict[str, Any]:
        return _mutate(scenario_id=scenario_id, key=key, operation="resume", role=role)

    @router.post("/v1/demo/scenarios/{scenario_id}/reset")
    def reset_scenario(
        scenario_id: str,
        body: StartRequest,
        role: str = Depends(require_admin),
        key: str = Depends(require_idempotency),
    ) -> dict[str, Any]:
        return _mutate(
            scenario_id=scenario_id,
            key=key,
            operation="reset",
            run_id=body.run_id,
            speed=body.speed,
            role=role,
        )

    return router


__all__ = ["StartRequest", "create_demo_router"]

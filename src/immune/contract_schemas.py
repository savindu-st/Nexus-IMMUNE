"""Committed JSON Schema generation.

Pydantic boundary models are the executable source; the files under ``contracts/events/``
are generated and drift-checked. Run ``make schemas`` after changing a model.
"""

from __future__ import annotations

import json
from typing import Any

from immune.domain.events import (
    EVENT_MODELS,
    Envelope,
    EventAdapter,
    EventType,
)
from immune.eval.manifest import RunManifest

SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_BASE = "https://immune.local/contracts"


def _dump(schema: dict[str, Any], *, schema_id: str, title: str) -> str:
    body = dict(schema)
    body.pop("$id", None)
    body.pop("$schema", None)
    body = {
        "$schema": SCHEMA_DRAFT,
        "$id": f"{SCHEMA_BASE}/{schema_id}",
        "title": title,
        **body,
    }
    return json.dumps(body, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def event_schemas() -> dict[str, str]:
    files: dict[str, str] = {}
    for event_type, model in EVENT_MODELS.items():
        schema = model.model_json_schema(mode="validation")
        if event_type is EventType.TICK:
            # The model validator requires the clock source; JSON Schema cannot infer it
            # from a model-level validator, so encode the same rule here.
            schema["properties"]["source_id"] = {"type": "string", "const": "clock"}
        files[f"contracts/events/{event_type.value}.v1.schema.json"] = _dump(
            schema,
            schema_id=f"events/{event_type.value}.v1.schema.json",
            title=f"{event_type.value} event v1",
        )
    envelope = Envelope.model_json_schema(mode="validation")
    files["contracts/events/envelope.v1.schema.json"] = _dump(
        envelope,
        schema_id="events/envelope.v1.schema.json",
        title="IMMUNE event envelope v1",
    )
    union = EventAdapter.json_schema(mode="validation")
    files["contracts/events/events.v1.schema.json"] = _dump(
        union,
        schema_id="events/events.v1.schema.json",
        title="IMMUNE event union v1",
    )
    return files


def manifest_schema() -> str:
    schema = RunManifest.model_json_schema(mode="validation")
    return _dump(
        schema,
        schema_id="run-manifest.v1.schema.json",
        title="IMMUNE run manifest v1",
    )


def all_schema_files() -> dict[str, str]:
    files = event_schemas()
    files["contracts/run-manifest.v1.schema.json"] = manifest_schema()
    return files


def event_types_with_schemas() -> set[EventType]:
    return set(EVENT_MODELS)

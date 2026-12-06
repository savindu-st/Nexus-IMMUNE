from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from immune.application.ingest import EventIngestionService
from immune.application.schema_versions import SchemaVersionPolicy
from immune.contract_schemas import all_schema_files
from immune.domain.errors import (
    ControlCorrectionRejected,
    CorrectionTargetNotFound,
    IdempotencyConflict,
    UnsupportedSchemaVersion,
)
from immune.domain.events import EVENT_MODELS, EventType, parse_event

pytestmark = pytest.mark.contract

ROOT = Path(__file__).parents[3]
SCHEMAS = ROOT / "contracts" / "events"
FIXTURES = Path(__file__).parents[2] / "fixtures" / "events"


def _schema(name: str) -> dict[str, object]:
    return json.loads((SCHEMAS / f"{name}.v1.schema.json").read_text(encoding="utf-8"))


def _validate_schema(name: str, payload: dict[str, object]) -> list[str]:
    validator = Draft202012Validator(_schema(name), format_checker=FormatChecker())
    return [error.message for error in validator.iter_errors(payload)]


def _fixture(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def test_every_event_type_has_a_schema_and_fixture() -> None:
    assert len(EVENT_MODELS) == 19
    for event_type in EventType:
        assert (SCHEMAS / f"{event_type.value}.v1.schema.json").exists()
        assert (FIXTURES / f"{event_type.value}.json").exists()


def test_valid_fixtures_validate_against_committed_schemas() -> None:
    for path in sorted(FIXTURES.glob("*.json")):
        if path.name.startswith("invalid_"):
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        errors = _validate_schema(path.stem, payload)
        assert errors == [], (path.stem, errors)
        parse_event(payload)


@pytest.mark.parametrize(
    "name",
    [
        "invalid_unknown_field",
        "invalid_unknown_payload",
        "invalid_operator_id",
        "invalid_device_id",
        "invalid_free_text",
        "invalid_signed_qty",
        "invalid_float_qty",
        "invalid_non_utc",
        "invalid_unknown_version",
        "invalid_decision_qty",
        "invalid_observed_negative",
        "invalid_tick_source",
    ],
)
def test_invalid_fixtures_are_rejected(name: str) -> None:
    payload = _fixture(name)
    with pytest.raises(ValidationError):
        parse_event(payload)
    assert _validate_schema(payload["type"], payload)  # type: ignore[index]


def test_decision_events_have_no_quantity_fields() -> None:
    for name in ("approval", "rejection", "outcome"):
        properties = _schema(name)["properties"]
        assert "qty" not in properties
        assert "observed_qty" not in properties
        assert "gtin" not in properties


def test_no_forbidden_keys_anywhere_in_committed_schemas() -> None:
    def property_names(node: object) -> set[str]:
        names: set[str] = set()
        if isinstance(node, dict):
            properties = node.get("properties")
            if isinstance(properties, dict):
                names.update(str(name) for name in properties)
                for value in properties.values():
                    names.update(property_names(value))
            for key, value in node.items():
                if key != "properties":
                    names.update(property_names(value))
        elif isinstance(node, list):
            for item in node:
                names.update(property_names(item))
        return names

    forbidden = {"operator_id", "employee_id", "user_id", "device_id"}
    free_text = {"note", "notes", "annotation", "free_text", "comment"}
    for path in sorted(SCHEMAS.glob("*.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        names = property_names(schema)
        assert names.isdisjoint(forbidden), path.name
        assert names.isdisjoint(free_text), path.name


def test_envelope_is_strict_and_required_fields_are_present() -> None:
    envelope = _schema("envelope")
    assert envelope["additionalProperties"] is False
    assert set(envelope["required"]) == {
        "event_id",
        "run_id",
        "type",
        "event_class",
        "occurred_at",
        "source_id",
        "source_seq",
        "schema_version",
        "supersedes_event_id",
    }


def test_committed_schemas_match_generator() -> None:
    for relative, content in all_schema_files().items():
        path = ROOT / relative
        assert path.read_text(encoding="utf-8") == content, relative


def test_n1_policy_accepts_previous_and_rejects_unsupported() -> None:
    policy = SchemaVersionPolicy(event_type=EventType.RECEIPT, current=2, previous=(1,))
    policy.check(1)
    policy.check(2)
    with pytest.raises(UnsupportedSchemaVersion):
        policy.check(3)


def test_idempotency_and_changed_sequence(
    event_log: object, event_fixtures: dict[str, dict[str, object]]
) -> None:
    service = EventIngestionService(event_log, event_log)  # type: ignore[arg-type]
    receipt = parse_event(event_fixtures["receipt"])
    first = service.ingest(receipt)
    second = service.ingest(receipt)
    assert first.duplicate is False
    assert second.duplicate is True
    assert second.offset == first.offset

    changed = copy.deepcopy(event_fixtures["receipt"])
    changed["qty"] = "13.000"
    with pytest.raises(IdempotencyConflict):
        service.ingest(parse_event(changed))


def test_correction_requires_a_resolvable_target(
    event_log: object, event_fixtures: dict[str, dict[str, object]]
) -> None:
    service = EventIngestionService(event_log, event_log)  # type: ignore[arg-type]
    receipt = parse_event(event_fixtures["receipt"])
    service.ingest(receipt)

    unresolved = copy.deepcopy(event_fixtures["putaway"])
    unresolved["supersedes_event_id"] = "0192f4c1-0000-7000-8000-00000000dead"
    unresolved["source_seq"] = 50_000
    with pytest.raises(CorrectionTargetNotFound):
        service.ingest(parse_event(unresolved))

    correction = copy.deepcopy(event_fixtures["putaway"])
    correction["supersedes_event_id"] = receipt.event_id
    correction["source_seq"] = 50_001
    result = service.ingest(parse_event(correction))
    assert result.duplicate is False


def test_correction_cannot_target_a_control_event(
    event_log: object, event_fixtures: dict[str, dict[str, object]]
) -> None:
    service = EventIngestionService(event_log, event_log)  # type: ignore[arg-type]
    control = parse_event(event_fixtures["adjustment"])
    service.ingest(control)

    correction = copy.deepcopy(event_fixtures["putaway"])
    correction["supersedes_event_id"] = str(control.event_id)
    correction["source_seq"] = 50_002
    with pytest.raises(ControlCorrectionRejected):
        service.ingest(parse_event(correction))


def test_unknown_envelope_field_is_rejected(event_fixtures: dict[str, dict[str, object]]) -> None:
    payload = copy.deepcopy(event_fixtures["receipt"])
    payload["ingested_at"] = "2026-01-05T08:15:01Z"
    with pytest.raises(ValidationError):
        parse_event(payload)
    assert _validate_schema("receipt", payload)

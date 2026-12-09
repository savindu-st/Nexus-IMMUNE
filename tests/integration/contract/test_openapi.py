from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

pytestmark = pytest.mark.contract

ROOT = Path(__file__).parents[3]
OPENAPI = ROOT / "contracts" / "openapi"
EVENTS = ROOT / "contracts" / "events"


def _load(name: str) -> dict[str, Any]:
    return yaml.safe_load((OPENAPI / name).read_text(encoding="utf-8"))


def _registry(spec: dict[str, Any]) -> Registry[Any]:
    resource = Resource.from_contents(spec, default_specification=DRAFT202012)
    return Registry().with_resource("urn:immune-openapi", resource)


def _validate_component(spec: dict[str, Any], name: str, instance: object) -> None:
    schema = {"$ref": f"urn:immune-openapi#/components/schemas/{name}"}
    validator = Draft202012Validator(
        schema,
        registry=_registry(spec),
        format_checker=FormatChecker(),
    )
    validator.validate(instance)


def _validate(instance: object, schema: dict[str, Any]) -> None:
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(instance)


@pytest.mark.parametrize("name", ["gateway.v1.yaml", "query.v1.yaml", "demo.v1.yaml"])
def test_openapi_documents_are_valid(name: str) -> None:
    validate(_load(name))


def _examples(node: object) -> list[object]:
    found: list[object] = []
    if isinstance(node, dict):
        if "example" in node:
            found.append(node["example"])
        for key, value in node.items():
            if key != "example":
                found.extend(_examples(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_examples(item))
    return found


@pytest.mark.parametrize("name", ["gateway.v1.yaml", "query.v1.yaml", "demo.v1.yaml"])
def test_component_examples_validate(name: str) -> None:
    spec = _load(name)
    examples = 0
    for schema_name, schema in spec.get("components", {}).get("schemas", {}).items():
        for example in _examples(schema):
            examples += 1
            _validate_component(spec, schema_name, example)
    assert examples > 0


def test_gateway_event_example_matches_the_event_contract() -> None:
    spec = _load("gateway.v1.yaml")
    example = spec["paths"]["/v1/events"]["post"]["requestBody"]["content"]["application/json"][
        "examples"
    ]["receipt"]["value"]
    schema = json.loads((EVENTS / "receipt.v1.schema.json").read_text(encoding="utf-8"))
    _validate(example, schema)
    _validate_component(spec, "Event", example)


def test_openapi_has_security_and_operation_ids() -> None:
    for name in ("gateway.v1.yaml", "query.v1.yaml", "demo.v1.yaml"):
        spec = _load(name)
        assert spec["openapi"].startswith("3.1.")
        assert "securitySchemes" in spec["components"]
        for path, item in spec["paths"].items():
            for method, operation in item.items():
                if method.startswith("x-") or method == "parameters":
                    continue
                assert operation.get("operationId"), (name, path, method)


def test_problem_and_pagination_contracts_are_documented() -> None:
    gateway = _load("gateway.v1.yaml")
    problem = gateway["components"]["schemas"]["Problem"]
    assert set(problem["required"]) == {
        "type",
        "title",
        "status",
        "detail",
        "instance",
        "code",
        "trace_id",
    }
    query = _load("query.v1.yaml")
    for schema_name in ("CasePage", "EvidencePage", "PlanPage"):
        schema = query["components"]["schemas"][schema_name]
        assert "next_cursor" in schema["required"]
    assert query["components"]["parameters"]["Limit"]["schema"]["maximum"] == 100
    assert "Retry-After" in query["components"]["responses"]["TooManyRequests"]["headers"]

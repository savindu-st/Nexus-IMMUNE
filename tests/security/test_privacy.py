from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from immune.observability.logging import find_forbidden_keys

pytestmark = pytest.mark.security

ROOT = Path(__file__).parents[2]


def test_event_fixtures_have_no_forbidden_keys() -> None:
    for path in sorted((ROOT / "tests" / "fixtures" / "events").glob("*.json")):
        if path.name.startswith("invalid_"):
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert find_forbidden_keys(payload) == [], path.name


def test_openapi_schemas_have_no_forbidden_properties() -> None:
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

    for path in sorted((ROOT / "contracts" / "openapi").glob("*.yaml")):
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
        names = property_names(spec)
        assert names.isdisjoint(
            {"operator_id", "employee_id", "user_id", "device_id", "note", "notes", "annotation"}
        ), path.name


def test_secret_scan_is_clean() -> None:
    from scripts.check_secrets import scan

    assert scan() == []


def test_env_example_has_no_real_secret() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "local-demo-password-not-a-secret" in text
    assert "BEGIN PRIVATE KEY" not in text

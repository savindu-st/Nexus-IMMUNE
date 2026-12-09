"""Validate the committed OpenAPI documents against the FastAPI app (Phase 8, API1).

The app is the executable contract and the committed YAML is the published one. This script
fails on an undocumented route, a missing operation, a missing named schema or a UI API call
that is not in the Query/demo documents. It excludes framework docs and the ops endpoints that
are documented by the gateway spec.

Usage: ``python scripts/check_openapi.py [--json]``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml
from openapi_spec_validator import validate

ROOT = Path(__file__).resolve().parents[1]
OPENAPI = ROOT / "contracts" / "openapi"
EXCLUDED_PATHS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


def _load(name: str) -> dict[str, Any]:
    return yaml.safe_load((OPENAPI / name).read_text(encoding="utf-8"))


def _spec_operations(spec: dict[str, Any]) -> set[tuple[str, str]]:
    operations: set[tuple[str, str]] = set()
    for path, item in spec.get("paths", {}).items():
        for method in item:
            if method.startswith("x-") or method == "parameters":
                continue
            operations.add((path, method.upper()))
    return operations


def _app_operations() -> set[tuple[str, str]]:
    from immune.adapters.api.main import create_app
    from immune.adapters.api.settings import Settings

    app = create_app(Settings(env="demo"))
    operations: set[tuple[str, str]] = set()
    pending = list(app.routes)
    while pending:
        route = pending.pop()
        included = getattr(route, "original_router", None)
        if included is not None:
            pending.extend(getattr(included, "routes", []))
            continue
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None)
        if not path or not methods or path in EXCLUDED_PATHS:
            continue
        for method in methods:
            if method in {"HEAD", "OPTIONS"}:
                continue
            operations.add((path, method))
    return operations


def _ui_operations() -> set[tuple[str, str]]:
    from immune.ui.app import API_CALLS

    normalized: set[tuple[str, str]] = set()
    for method, path in API_CALLS:
        for token in ("{case_id}", "{plan_id}", "{run_id}", "{scenario_id}"):
            path = path.replace(token, "placeholder")
        normalized.add((path, method.upper()))
    return normalized


def _normalize(operations: set[tuple[str, str]]) -> set[tuple[str, str]]:
    normalized: set[tuple[str, str]] = set()
    for path, method in operations:
        for token in ("{case_id}", "{plan_id}", "{run_id}", "{scenario_id}"):
            path = path.replace(token, "placeholder")
        normalized.add((path, method.upper()))
    return normalized


def _properties(schema: dict[str, Any], schemas: dict[str, Any]) -> dict[str, Any]:
    properties: dict[str, Any] = dict(schema.get("properties", {}))
    for item in schema.get("allOf", []):
        if "$ref" in item:
            name = str(item["$ref"]).rsplit("/", 1)[-1]
            if name in schemas:
                properties.update(_properties(schemas[name], schemas))
        else:
            properties.update(_properties(item, schemas))
    return properties


def check() -> dict[str, Any]:
    query = _load("query.v1.yaml")
    gateway = _load("gateway.v1.yaml")
    demo = _load("demo.v1.yaml")
    for spec in (query, gateway, demo):
        validate(spec)
    documented = _spec_operations(query) | _spec_operations(gateway) | _spec_operations(demo)
    app = _app_operations()
    missing_from_app = documented - app
    undocumented = app - documented
    ui_missing = _normalize(_ui_operations()) - _normalize(documented)
    from immune.ui.app import SCHEMA_FIELDS

    schema_errors: list[str] = []
    schemas = query.get("components", {}).get("schemas", {})
    for schema_name, fields in SCHEMA_FIELDS.items():
        schema = schemas.get(schema_name)
        if schema is None:
            schema_errors.append(f"missing schema {schema_name}")
            continue
        properties = _properties(schema, schemas)
        for field in fields:
            if field not in properties:
                schema_errors.append(f"{schema_name}.{field} is missing")
    for name in ("CasePage", "EvidencePage", "PlanPage", "AlarmPage", "AuditVerification"):
        if name not in schemas:
            schema_errors.append(f"missing pagination/verification schema {name}")
    return {
        "ok": not (missing_from_app or undocumented or ui_missing or schema_errors),
        "missing_from_app": sorted(missing_from_app),
        "undocumented": sorted(undocumented),
        "ui_missing_from_spec": sorted(ui_missing),
        "schema_errors": schema_errors,
        "documented_operations": len(documented),
        "app_operations": len(app),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the OpenAPI contract")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = check()
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(
            f"openapi conformance: {'ok' if result['ok'] else 'FAILED'} "
            f"({result['documented_operations']} documented, {result['app_operations']} app)"
        )
        for key in (
            "missing_from_app",
            "undocumented",
            "ui_missing_from_spec",
            "schema_errors",
        ):
            for item in result[key]:
                print(f"  {key}: {item}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

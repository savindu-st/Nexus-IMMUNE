from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml

from immune.ui.contract import API_CALLS, SCHEMA_FIELDS, is_allowed_get, is_allowed_post

pytestmark = pytest.mark.contract

ROOT = Path(__file__).parents[3]
UI_ROOT = ROOT / "src" / "immune" / "ui"
FRONTEND = ROOT / "frontend"
FORBIDDEN = (
    "immune.domain",
    "immune.application",
    "immune.adapters",
    "immune.workers",
    "immune.eval",
    "immune.policy",
    "immune.detectors",
    "immune.memory",
)


def _spec(name: str) -> dict:
    return yaml.safe_load((ROOT / "contracts" / "openapi" / name).read_text(encoding="utf-8"))


def _operations(spec: dict) -> set[tuple[str, str]]:
    rows: set[tuple[str, str]] = set()
    for path, item in spec["paths"].items():
        for method in item:
            if not method.startswith("x-") and method != "parameters":
                rows.add((path, method.upper()))
    return rows


def _normalize(operations: set[tuple[str, str]]) -> set[tuple[str, str]]:
    normalized = set()
    for path, method in operations:
        for token in ("{case_id}", "{plan_id}", "{run_id}", "{scenario_id}"):
            path = path.replace(token, "placeholder")
        normalized.add((path, method))
    return normalized


def test_every_ui_call_is_in_the_query_or_demo_contract() -> None:
    documented = _normalize(
        _operations(_spec("query.v1.yaml")) | _operations(_spec("demo.v1.yaml"))
    )
    calls = _normalize({(path, method) for method, path in API_CALLS})
    assert not calls - documented


def test_a_deliberately_unknown_ui_path_is_rejected() -> None:
    documented = _normalize(
        _operations(_spec("query.v1.yaml")) | _operations(_spec("demo.v1.yaml"))
    )
    unknown = _normalize({("/v1/ui-does-not-exist", "GET")})
    assert unknown - documented
    assert not is_allowed_get("/v1/ui-does-not-exist")
    assert not is_allowed_post("/v1/ui-does-not-exist")


def test_every_ui_read_field_is_in_the_named_schema() -> None:
    schemas = _spec("query.v1.yaml")["components"]["schemas"]
    for name, fields in SCHEMA_FIELDS.items():
        properties = _properties(schemas[name], schemas)
        missing = [field for field in fields if field not in properties]
        assert not missing, (name, missing)


def _properties(schema: dict, schemas: dict) -> dict:
    result = dict(schema.get("properties", {}))
    for item in schema.get("allOf", []):
        if "$ref" in item:
            result.update(_properties(schemas[item["$ref"].rsplit("/", 1)[-1]], schemas))
        else:
            result.update(_properties(item, schemas))
    return result


def test_ui_imports_only_the_standard_library_and_its_own_modules() -> None:
    for path in sorted(UI_ROOT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                assert not name.startswith(FORBIDDEN), (path, name)


def test_frontend_has_no_external_or_raw_html_assets() -> None:
    sources = [FRONTEND / "index.html"]
    for path in sorted((FRONTEND / "src").rglob("*")):
        if "test" in path.parts or path.name.endswith((".test.ts", ".test.tsx")):
            continue
        sources.append(path)
    for path in sources:
        if not path.is_file() or path.suffix not in {".html", ".ts", ".tsx", ".css"}:
            continue
        text = path.read_text(encoding="utf-8")
        assert "http://" not in text, path
        assert "https://" not in text, path
        assert "dangerouslySetInnerHTML" not in text, path
        assert '<script src="http' not in text, path


def test_frontend_is_a_built_spa_with_a_local_entry_point() -> None:
    index = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert '<div id="root"></div>' in index
    assert 'src="/src/main.tsx"' in index
    assert (FRONTEND / "src" / "main.tsx").is_file()
    assert (FRONTEND / "package.json").is_file()

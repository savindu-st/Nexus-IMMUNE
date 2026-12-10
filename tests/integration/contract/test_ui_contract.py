from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml

from immune.ui.app import (
    API_CALLS,
    SCHEMA_FIELDS,
    render_audit,
    render_case,
    render_index,
    render_learning,
    render_plan,
    render_scenarios,
)

pytestmark = pytest.mark.contract

ROOT = Path(__file__).parents[3]
UI_ROOT = ROOT / "src" / "immune" / "ui"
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


def test_every_page_has_semantics_and_no_external_assets() -> None:
    case = {
        "case_id": "0192f4c1-0000-7000-8000-0000000000c1",
        "run_id": "run-a",
        "case_key": "key",
        "status": "OPEN",
        "primary_archetype": "phantom_receipt",
        "provisional_basis": True,
        "created_at": "2026-01-05T08:00:00Z",
        "first_seen": "2026-01-05T08:15:00Z",
        "last_seen": "2026-01-05T09:15:00Z",
        "severity": "0.5",
        "priority": "0.25",
        "action": "L2_count",
        "execution_mode": "shadow",
        "approval_due_at": "2026-01-05T10:00:00Z",
        "approval_ref": "0192f4c1-0000-7000-8000-0000000000aa",
        "approver_role": "controller",
        "finalized_at": "2026-01-05T09:30:00Z",
        "canonical_state_revision": 12,
        "reconciliation_required": False,
        "last_plan_id": None,
    }
    evidence = {
        "version": 1,
        "reason_code": "phantom_receipt",
        "state_revision": 12,
        "aggregate_version": 3,
        "state_hash": "a" * 64,
        "gtin": "01234567890123",
        "location_id": "DOCK-1",
        "lot_id": "LOT-1",
        "qty": "12.000",
        "deadline": "2026-01-05T09:15:00Z",
        "provisional": True,
        "detector": {
            "family": "innate",
            "calibrated_probability": "0.8",
            "baseline_context": "run",
            "shrinkage": "0",
            "effective_sample": "0",
        },
    }
    plan = {
        "plan_id": "0192f4c1-0000-7000-8000-0000000000b1",
        "run_id": "run-a",
        "shift_key": "2026-01-05|day",
        "revision": 1,
        "previous_plan_id": None,
        "policy_version": "policy.triage.v1",
        "policy_hash": "b" * 64,
        "plan_hash": "c" * 64,
        "capacity": {"controller_minutes": 180},
        "capacity_minutes": 180,
        "selected": [],
        "deferred": [],
        "suppressed": [],
    }
    report = {
        "run_id": "run-a",
        "mode": "frozen",
        "policy_version": "policy.learning.v1",
        "config_hash": "d" * 64,
        "fitness": [],
        "memory": [],
        "checkpoints": [],
        "censoring": {"open_cases": 0, "censored": 0, "labelled": 0},
    }
    pages = [
        render_index([case], "run-a"),
        render_case(case, [evidence]),
        render_plan(plan),
        render_learning(report),
        render_audit(
            {"audit_chain_ok": True, "audit_anchor_ok": True, "anchor_status": "ok"},
            [],
            run_id="run-a",
        ),
        render_scenarios([{"scenario_id": "demo_7day_a", "status": "idle"}], csrf="token"),
    ]
    for page in pages:
        assert "<main" in page
        assert 'aria-label="Primary"' in page
        assert 'class="skip"' in page
        assert "<label" in page or "<dl>" in page or "<table" in page
        assert 'href="http' not in page
        assert 'src="http' not in page


def test_empty_error_and_incident_states() -> None:
    empty = render_index([], "run-a")
    assert "No cases yet" in empty
    error = render_index([], "run-a", api_error="API unavailable")
    assert 'role="alert"' in error
    incident = render_audit({"audit_chain_ok": False, "head_hash": None}, [], run_id="run-a")
    assert "Incident" in incident
    unanchored = render_audit(
        {"audit_chain_ok": True, "audit_anchor_ok": None, "anchor_status": "unverified"},
        [],
        run_id="run-a",
    )
    assert "No audit anchor" in unanchored

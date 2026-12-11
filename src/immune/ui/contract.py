"""Query/demo contract metadata for the React console BFF.

The BFF exposes only the paths below. The tuple is checked against the committed OpenAPI
documents by ``tests/integration/contract/test_ui_contract.py`` and
``scripts/check_openapi.py``.
"""

from __future__ import annotations

import re

#: Every Query/demo call the console can make. Placeholders are normalised by the contract test.
API_CALLS: tuple[tuple[str, str], ...] = (
    ("GET", "/v1/cases"),
    ("GET", "/v1/cases/{case_id}"),
    ("GET", "/v1/cases/{case_id}/evidence"),
    ("GET", "/v1/cases/{case_id}/tasks"),
    ("GET", "/v1/plans"),
    ("GET", "/v1/plans/{plan_id}"),
    ("GET", "/v1/runs/{run_id}/approvals"),
    ("GET", "/v1/runs/{run_id}/alarms"),
    ("GET", "/v1/runs/{run_id}/watermarks"),
    ("GET", "/v1/runs/{run_id}/metrics"),
    ("GET", "/v1/runs/{run_id}/audit"),
    ("GET", "/v1/runs/{run_id}/audit/verify"),
    ("GET", "/v1/runs/{run_id}/learning/report"),
    ("GET", "/v1/demo/scenarios"),
    ("POST", "/v1/demo/scenarios/{scenario_id}/start"),
    ("POST", "/v1/demo/scenarios/{scenario_id}/pause"),
    ("POST", "/v1/demo/scenarios/{scenario_id}/resume"),
    ("POST", "/v1/demo/scenarios/{scenario_id}/reset"),
)

#: Fields the console reads from named Query schemas. The contract test fails if one disappears.
SCHEMA_FIELDS: dict[str, tuple[str, ...]] = {
    "CaseSummary": (
        "case_id",
        "run_id",
        "case_key",
        "status",
        "version",
        "primary_archetype",
        "provisional_basis",
        "created_at",
        "episode_count",
        "severity",
        "priority",
        "action",
        "execution_mode",
        "cooldown_until",
        "approval_due_at",
    ),
    "CaseDetail": (
        "resolved_location_id",
        "parent_case_id",
        "first_seen",
        "last_seen",
        "finalized_at",
        "canonical_state_revision",
        "approval_ref",
        "approver_role",
        "reconciliation_required",
        "last_plan_id",
        "suppression_reason",
        "suppression_expires_at",
        "zone_id",
        "window_start",
        "window_end",
        "close_reason",
        "evidence_version",
        "plan_revision_required",
        "superseded_by_correction_id",
    ),
    "EvidenceItem": (
        "version",
        "reason_code",
        "state_revision",
        "aggregate_version",
        "state_hash",
        "gtin",
        "location_id",
        "lot_id",
        "qty",
        "deadline",
        "provisional",
        "detector",
    ),
    "DetectorEvidence": (
        "family",
        "calibrated_probability",
        "baseline_context",
        "shrinkage",
        "effective_sample",
    ),
    "ActionPlan": (
        "plan_id",
        "run_id",
        "revision",
        "previous_plan_id",
        "shift_key",
        "shift_start",
        "shift_end",
        "policy_version",
        "policy_hash",
        "plan_hash",
        "capacity",
        "capacity_minutes",
        "selected",
        "deferred",
        "suppressed",
    ),
    "PlanItem": (
        "case_id",
        "disposition",
        "rank",
        "priority",
        "benefit_cents",
        "adjusted_benefit_cents",
        "minutes",
        "action",
        "reason_code",
        "severity",
        "probability",
        "value_at_risk_cents",
        "cost_none_cents",
        "cost_action_cents",
        "expires_at",
        "capacity_overrun",
        "near_tie",
    ),
    "ApprovalQueueItem": (
        "approval_id",
        "case_id",
        "case_key",
        "plan_id",
        "action",
        "severity",
        "priority",
        "probability",
        "benefit_cents",
        "approval_due_at",
        "approved_by_role",
    ),
    "AlarmItem": (
        "family",
        "archetype_family",
        "gtin",
        "location_key",
        "calibrated_probability",
        "state_revision",
        "raised_at",
        "provisional",
    ),
    "LearningReport": (
        "run_id",
        "mode",
        "policy_version",
        "config_hash",
        "fitness",
        "memory",
        "checkpoints",
        "censoring",
        "audit",
    ),
    "AuditVerification": (
        "audit_chain_ok",
        "audit_anchor_ok",
        "anchor_status",
        "head_hash",
        "latest_anchor",
        "anchor_reason",
    ),
    "RunMetrics": (
        "run_id",
        "events_ingested",
        "cases_open",
        "cases_closed",
        "audit_chain_ok",
        "open_gaps",
        "dead_letter_depth",
        "watermark_age_seconds",
        "processing_latency_p95_ms",
        "correction_rate",
        "state_revision",
    ),
    "WatermarkSnapshot": ("run_id", "global_watermark", "tick_index", "sources", "gaps"),
    "WatermarkSource": (
        "source_id",
        "status",
        "last_seen",
        "watermark",
        "event_count",
        "lag_seconds",
    ),
}

UUID_PATTERN = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
RUN_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._-]*"
SCENARIO_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._-]*"

_GET_PATTERNS = (
    re.compile(r"^/v1/cases$"),
    re.compile(rf"^/v1/cases/{UUID_PATTERN}$"),
    re.compile(rf"^/v1/cases/{UUID_PATTERN}/evidence$"),
    re.compile(rf"^/v1/cases/{UUID_PATTERN}/tasks$"),
    re.compile(r"^/v1/plans$"),
    re.compile(rf"^/v1/plans/{UUID_PATTERN}$"),
    re.compile(rf"^/v1/runs/{RUN_PATTERN}/approvals$"),
    re.compile(rf"^/v1/runs/{RUN_PATTERN}/alarms$"),
    re.compile(rf"^/v1/runs/{RUN_PATTERN}/watermarks$"),
    re.compile(rf"^/v1/runs/{RUN_PATTERN}/metrics$"),
    re.compile(rf"^/v1/runs/{RUN_PATTERN}/audit$"),
    re.compile(rf"^/v1/runs/{RUN_PATTERN}/audit/verify$"),
    re.compile(rf"^/v1/runs/{RUN_PATTERN}/learning/report$"),
    re.compile(r"^/v1/demo/scenarios$"),
)

_POST_PATTERNS = (
    re.compile(rf"^/v1/demo/scenarios/{SCENARIO_PATTERN}/(start|pause|resume|reset)$"),
)

#: Query parameters the BFF forwards. Anything else is dropped.
ALLOWED_QUERY_PARAMS: frozenset[str] = frozenset(
    {"run_id", "status", "archetype_family", "cursor", "limit", "family"}
)

MAX_BODY_BYTES = 16_384
DEMO_PATH_PREFIX = "/v1/demo/"


def is_allowed_get(path: str) -> bool:
    return any(pattern.fullmatch(path) for pattern in _GET_PATTERNS)


def is_allowed_post(path: str) -> bool:
    return any(pattern.fullmatch(path) for pattern in _POST_PATTERNS)


def is_demo_path(path: str) -> bool:
    return path.startswith(DEMO_PATH_PREFIX)


def role_for(path: str) -> str:
    """The BFF chooses the role; the browser cannot set it."""
    return "admin" if is_demo_path(path) else "viewer"

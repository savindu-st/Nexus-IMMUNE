"""Phase 5 policy loaders.

YAML is infrastructure input. Loaded values are immutable domain objects; the loader records
a content hash so a plan/approval can be replayed against the exact policy.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from immune.application.case_identity import CaseIdentityPolicy
from immune.domain.triage import (
    ControlPolicy,
    CostPolicy,
    TriagePolicy,
    ValuationPolicy,
    canonical_hash,
)

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TRIAGE = ROOT / "configs" / "policy" / "triage.v1.yaml"
DEFAULT_COSTS = ROOT / "configs" / "policy" / "costs.v1.yaml"
DEFAULT_CONTROL = ROOT / "configs" / "policy" / "control.v1.yaml"
DEFAULT_VALUATION = ROOT / "configs" / "eval" / "valuation.v1.yaml"
DEFAULT_CASE_IDENTITY = ROOT / "configs" / "policy" / "case_identity.v1.yaml"


def _load_mapping(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return raw


def load_triage_policy(path: Path | None = None) -> TriagePolicy:
    policy = TriagePolicy.from_mapping(_load_mapping(path or DEFAULT_TRIAGE))
    return replace(policy, config_hash=canonical_hash(policy.canonical_dict()))


def load_cost_policy(path: Path | None = None) -> CostPolicy:
    policy = CostPolicy.from_mapping(_load_mapping(path or DEFAULT_COSTS))
    return replace(policy, config_hash=canonical_hash(policy.canonical_dict()))


def load_control_policy(path: Path | None = None) -> ControlPolicy:
    policy = ControlPolicy.from_mapping(_load_mapping(path or DEFAULT_CONTROL))
    return replace(policy, config_hash=canonical_hash(policy.canonical_dict()))


def load_valuation_policy(path: Path | None = None) -> ValuationPolicy:
    policy = ValuationPolicy.from_mapping(_load_mapping(path or DEFAULT_VALUATION))
    return replace(policy, config_hash=canonical_hash(policy.canonical_dict()))


def load_case_identity_policy(path: Path | None = None) -> CaseIdentityPolicy:
    return CaseIdentityPolicy.from_mapping(_load_mapping(path or DEFAULT_CASE_IDENTITY))


def combined_policy_hash(
    triage: TriagePolicy, costs: CostPolicy, control: ControlPolicy | None = None
) -> str:
    body: dict[str, Any] = {
        "triage": triage.canonical_dict(),
        "costs": costs.canonical_dict(),
    }
    if control is not None:
        body["control"] = control.canonical_dict()
    return canonical_hash(body)


__all__ = [
    "DEFAULT_CASE_IDENTITY",
    "DEFAULT_CONTROL",
    "DEFAULT_COSTS",
    "DEFAULT_TRIAGE",
    "DEFAULT_VALUATION",
    "ROOT",
    "combined_policy_hash",
    "load_case_identity_policy",
    "load_control_policy",
    "load_cost_policy",
    "load_triage_policy",
    "load_valuation_policy",
]

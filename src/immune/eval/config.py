"""Phase 3 configuration loaders.

YAML is an adapter concern; the loaded values are ``immune.domain.evaluation`` value
objects. Unknown keys are rejected by the domain constructors.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from immune.domain.evaluation import (
    BudgetPolicy,
    EvaluationScenario,
    NoiseProfile,
    SplitPolicy,
    TolerancePolicy,
)
from immune.eval.manifest import hash_config

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SCENARIO = ROOT / "configs" / "scenarios" / "eval_demo.yaml"
DEFAULT_NOISE = ROOT / "configs" / "noise" / "profile-a.v1.yaml"
DEFAULT_TOLERANCES = ROOT / "configs" / "eval" / "tolerances.v1.yaml"
DEFAULT_SPLITS = ROOT / "configs" / "eval" / "splits.v1.yaml"
DEFAULT_BUDGET = ROOT / "configs" / "eval" / "budget.v1.yaml"


def _load_mapping(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return raw


def load_scenario(path: Path | None = None) -> EvaluationScenario:
    return EvaluationScenario.from_mapping(_load_mapping(path or DEFAULT_SCENARIO))


def load_noise(path: Path | None = None) -> NoiseProfile:
    return NoiseProfile.from_mapping(_load_mapping(path or DEFAULT_NOISE))


def load_tolerances(path: Path | None = None) -> TolerancePolicy:
    return TolerancePolicy.from_mapping(_load_mapping(path or DEFAULT_TOLERANCES))


def load_splits(path: Path | None = None) -> SplitPolicy:
    return SplitPolicy.from_mapping(_load_mapping(path or DEFAULT_SPLITS))


def load_budget(path: Path | None = None) -> BudgetPolicy:
    return BudgetPolicy.from_mapping(_load_mapping(path or DEFAULT_BUDGET))


def scenario_hash(scenario: EvaluationScenario) -> str:
    return hash_config(scenario.canonical_dict())


def noise_profile_hash(noise: NoiseProfile) -> str:
    return hash_config(noise.canonical_dict())


def tolerance_hash(tolerances: TolerancePolicy) -> str:
    return hash_config(tolerances.canonical_dict())


def split_hash(splits: SplitPolicy) -> str:
    return hash_config(splits.canonical_dict())


def budget_hash(budget: BudgetPolicy) -> str:
    return hash_config(budget.canonical_dict())


__all__ = [
    "DEFAULT_BUDGET",
    "DEFAULT_NOISE",
    "DEFAULT_SCENARIO",
    "DEFAULT_SPLITS",
    "DEFAULT_TOLERANCES",
    "ROOT",
    "budget_hash",
    "load_budget",
    "load_noise",
    "load_scenario",
    "load_splits",
    "load_tolerances",
    "noise_profile_hash",
    "scenario_hash",
    "split_hash",
    "tolerance_hash",
]

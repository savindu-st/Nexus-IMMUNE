"""Phase 6 policy loaders.

YAML is infrastructure input. Loaded values are immutable domain objects and carry a content
hash so a checkpoint, report or memory record can be replayed against the exact policy.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from immune.domain.learning import LearningMode, LearningPolicy, canonical_hash

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LEARNING = ROOT / "configs" / "policy" / "learning.v1.yaml"
DEFAULT_LEARNING_PROTOCOL = ROOT / "configs" / "eval" / "learning_protocol.v1.yaml"


def _load_mapping(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return raw


def load_learning_policy(path: Path | None = None) -> LearningPolicy:
    policy = LearningPolicy.from_mapping(_load_mapping(path or DEFAULT_LEARNING))
    return replace(policy, config_hash=canonical_hash(policy.canonical_dict()))


def load_learning_policy_with_mode(
    mode: LearningMode | None = None, path: Path | None = None
) -> LearningPolicy:
    """Load the policy and apply the single explicit test/evaluation override.

    Production and the API/worker default to the policy file. There is no environment
    variable or second mode source.
    """
    policy = load_learning_policy(path)
    if mode is None:
        return policy
    return replace(
        policy.with_mode(mode), config_hash=canonical_hash(policy.with_mode(mode).canonical_dict())
    )


__all__ = [
    "DEFAULT_LEARNING",
    "DEFAULT_LEARNING_PROTOCOL",
    "ROOT",
    "load_learning_policy",
    "load_learning_policy_with_mode",
]

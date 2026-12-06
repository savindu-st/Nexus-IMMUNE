"""Load the frozen Phase 2 policy files.

Configuration is infrastructure input: the application loads it once per run and records
the version and content hash. Domain code receives immutable policy values and never reads
YAML or the environment.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from immune.domain.twin_v2 import SourceClass, SourcePolicy, TwinPolicyV2

DEFAULT_POLICY_DIR = Path("configs/policy")
SOURCES_FILE = "sources.v1.yaml"
OBLIGATIONS_FILE = "obligations.v1.yaml"


def _load(path: Path) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    parsed = yaml.safe_load(raw)
    if not isinstance(parsed, dict):
        raise ValueError(f"policy file is not a mapping: {path}")
    return parsed, raw


def config_hash(policy_dir: Path | None = None) -> str:
    root = policy_dir or DEFAULT_POLICY_DIR
    digest = hashlib.sha256()
    for name in (SOURCES_FILE, OBLIGATIONS_FILE):
        digest.update((root / name).read_bytes())
    return digest.hexdigest()


def load_source_registry(policy_dir: Path | None = None) -> dict[str, SourcePolicy]:
    root = policy_dir or DEFAULT_POLICY_DIR
    raw, _ = _load(root / SOURCES_FILE)
    if str(raw.get("version")) != "sources.v1":
        raise ValueError("unsupported source policy version")
    default_lateness = int(raw.get("allowed_lateness_minutes", 15))
    registry: dict[str, SourcePolicy] = {}
    for source_id, values in dict(raw.get("sources", {})).items():
        registry[str(source_id)] = SourcePolicy(
            source_id=str(source_id),
            source_class=SourceClass(str(values["source_class"])),
            allowed_lateness=timedelta(
                minutes=int(values.get("allowed_lateness_minutes", default_lateness))
            ),
            max_idle=timedelta(minutes=int(values["max_idle_minutes"])),
            heartbeat=timedelta(minutes=int(values["heartbeat_minutes"])),
        )
    if "clock" not in registry:
        raise ValueError("the clock source must be registered")
    return registry


def load_twin_policy(policy_dir: Path | None = None) -> TwinPolicyV2:
    root = policy_dir or DEFAULT_POLICY_DIR
    raw, _ = _load(root / OBLIGATIONS_FILE)
    if str(raw.get("version")) != "obligations.v1":
        raise ValueError("unsupported obligation policy version")
    exponents = tuple(Decimal(str(value)) for value in raw["confidence_exponents"])
    if len(exponents) != 3:
        raise ValueError("confidence_exponents must contain three values")
    policy = TwinPolicyV2(
        policy_version=str(raw["policy_version"]),
        source_policy_version="sources.v1",
        obligation_policy_version=str(raw["version"]),
        putaway_due=timedelta(minutes=int(raw["putaway_due_minutes"])),
        return_due=timedelta(minutes=int(raw["return_due_minutes"])),
        count_due=timedelta(minutes=int(raw["count_due_minutes"])),
        qa_hold_due=timedelta(minutes=int(raw["qa_hold_due_minutes"])),
        quantity_tolerance_ratio=Decimal(str(raw["quantity_tolerance_ratio"])),
        quantity_tolerance_units=Decimal(str(raw["quantity_tolerance_units"])),
        count_noise_units=Decimal(str(raw["count_noise_units"])),
        temperature_max_c=Decimal(str(raw["temperature_max_c"])),
        temperature_min_excursion=timedelta(minutes=int(raw["temperature_min_excursion_minutes"])),
        tick_interval=timedelta(minutes=int(raw["tick_minutes"])),
        max_correction_replay=timedelta(days=int(raw["max_correction_replay_days"])),
        confidence_exponents=(exponents[0], exponents[1], exponents[2]),
    )
    return replace(policy, config_hash=config_hash(root))


def load_policy(
    policy_dir: Path | None = None,
) -> tuple[TwinPolicyV2, dict[str, SourcePolicy]]:
    return load_twin_policy(policy_dir), load_source_registry(policy_dir)

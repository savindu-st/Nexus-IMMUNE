"""Phase 4 detector configuration loaders.

YAML is an adapter concern; the loaded values are pure ``immune.domain.detection`` objects.
Unknown keys are rejected by the domain constructors.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from immune.domain.detection import (
    BaselineConfig,
    CalibrationConfig,
    FamiliesConfig,
    TournamentConfig,
    canonical_hash,
)

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BASELINE = ROOT / "configs" / "detectors" / "baseline.v1.yaml"
DEFAULT_FAMILIES = ROOT / "configs" / "detectors" / "families.v1.yaml"
DEFAULT_CALIBRATION = ROOT / "configs" / "detectors" / "calibration.v1.yaml"
DEFAULT_TOURNAMENT = ROOT / "configs" / "detectors" / "tournament.v1.yaml"


def _load_mapping(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return raw


def load_baseline_config(path: Path | None = None) -> BaselineConfig:
    return BaselineConfig.from_mapping(_load_mapping(path or DEFAULT_BASELINE))


def load_families_config(path: Path | None = None) -> FamiliesConfig:
    return FamiliesConfig.from_mapping(_load_mapping(path or DEFAULT_FAMILIES))


def load_calibration_config(path: Path | None = None) -> CalibrationConfig:
    return CalibrationConfig.from_mapping(_load_mapping(path or DEFAULT_CALIBRATION))


def load_tournament_config(path: Path | None = None) -> TournamentConfig:
    return TournamentConfig.from_mapping(_load_mapping(path or DEFAULT_TOURNAMENT))


def baseline_config_hash(config: BaselineConfig) -> str:
    return canonical_hash(config.canonical_dict())


def families_config_hash(config: FamiliesConfig) -> str:
    return canonical_hash(config.canonical_dict())


def calibration_config_hash(config: CalibrationConfig) -> str:
    return canonical_hash(config.canonical_dict())


def tournament_config_hash(config: TournamentConfig) -> str:
    return config.registration_hash()


__all__ = [
    "DEFAULT_BASELINE",
    "DEFAULT_CALIBRATION",
    "DEFAULT_FAMILIES",
    "DEFAULT_TOURNAMENT",
    "ROOT",
    "baseline_config_hash",
    "calibration_config_hash",
    "families_config_hash",
    "load_baseline_config",
    "load_calibration_config",
    "load_families_config",
    "load_tournament_config",
    "tournament_config_hash",
]

"""Phase 7 pre-registered protocol and campaign matrix (PRE1-PRE3, CAMP1).

The protocol is the frozen contract for the detection-holdout evaluation. It is loaded,
validated and hashed before the holdout is opened; the hash appears in the unseal record,
the campaign manifest and the final report. The campaign matrix is data: it names the
cells, it does not encode campaign logic.

Nothing in this module reads a dataset or a truth table.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from immune.eval.config import ROOT
from immune.eval.manifest import hash_config

DEFAULT_PROTOCOL = ROOT / "configs" / "eval" / "phase7_protocol.v1.yaml"
DEFAULT_CAMPAIGN = ROOT / "configs" / "eval" / "phase7_campaign.v1.yaml"

_SIGNOFF_ROLES = frozenset({"evaluation_owner", "project_owner"})
_HOLDOUT_PURPOSES = frozenset({"detection_holdout", "learning_holdout"})


def _mapping(raw: Any, *, name: str) -> Mapping[str, Any]:
    if not isinstance(raw, Mapping):
        raise ValueError(f"{name} must be a YAML mapping")
    return raw


def _text(raw: Any, *, name: str) -> str:
    if not isinstance(raw, str) or not raw:
        raise ValueError(f"{name} must be a non-empty string")
    return raw


def _integer(raw: Any, *, name: str, minimum: int = 0) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"{name} must be an integer")
    if raw < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return raw


def _mapping_copy(raw: Any, *, name: str) -> dict[str, Any]:
    return dict(_mapping(raw, name=name))


@dataclass(frozen=True, slots=True)
class Phase7Protocol:
    version: str
    status: str
    primary_metric: str
    primary_gate: Mapping[str, Any]
    recall_gate: Mapping[str, Any]
    latency_gate: Mapping[str, Any]
    count_efficiency_gate: Mapping[str, Any]
    calibration_gate: Mapping[str, Any]
    distribution_shift: Mapping[str, Any]
    multiplicity: Mapping[str, Any]
    negative_controls: tuple[str, ...]
    holdout: Mapping[str, Any]
    campaign: Mapping[str, Any]
    source_config: dict[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if self.version != "phase7-protocol.v1":
            raise ValueError("unsupported Phase 7 protocol version")
        if self.status not in {"planned", "frozen", "opened"}:
            raise ValueError("protocol status must be planned, frozen or opened")
        if not self.primary_metric:
            raise ValueError("primary_metric is required")
        if not self.negative_controls:
            raise ValueError("negative_controls must not be empty")
        roles = self.signoff_roles
        if set(roles) != _SIGNOFF_ROLES:
            raise ValueError("holdout sign-off roles must be evaluation_owner and project_owner")
        if (
            _integer(
                self.primary_gate.get("resamples", 0), name="primary_gate.resamples", minimum=1
            )
            < 1
        ):
            raise ValueError("primary_gate.resamples must be positive")
        if not 0.0 <= float(self.primary_gate.get("point_estimate_min", -1)) <= 1.0:
            raise ValueError("primary_gate.point_estimate_min must be in [0,1]")
        if self.recall_gate.get("frozen_value") in {None, ""}:
            raise ValueError("recall_gate.frozen_value must be fixed before unseal")
        if float(self.recall_gate["frozen_value"]) < float(self.recall_gate.get("floor", 0.0)):
            raise ValueError("recall_gate.frozen_value must be at or above the floor")
        if float(self.distribution_shift.get("max_precision_drop", -1)) < 0:
            raise ValueError("distribution_shift.max_precision_drop is required")
        if float(self.distribution_shift.get("max_recall_drop", -1)) < 0:
            raise ValueError("distribution_shift.max_recall_drop is required")
        allowed_controls = {"random_alarms", "shuffled_labels", "detector_free"}
        if not set(self.negative_controls) <= allowed_controls:
            raise ValueError("unknown negative control")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "status": self.status,
            "primary_metric": self.primary_metric,
            "primary_gate": dict(self.primary_gate),
            "recall_gate": dict(self.recall_gate),
            "latency_gate": dict(self.latency_gate),
            "count_efficiency_gate": dict(self.count_efficiency_gate),
            "calibration_gate": dict(self.calibration_gate),
            "distribution_shift": dict(self.distribution_shift),
            "multiplicity": dict(self.multiplicity),
            "negative_controls": list(self.negative_controls),
            "holdout": dict(self.holdout),
            "campaign": dict(self.campaign),
        }

    def protocol_hash(self) -> str:
        return hash_config(self.canonical_dict())

    @property
    def frozen(self) -> bool:
        return self.status in {"frozen", "opened"}

    @property
    def signoff_roles(self) -> tuple[str, ...]:
        roles = self.holdout.get("signoff_roles", [])
        return tuple(str(role) for role in roles)

    def require_frozen(self) -> None:
        if not self.frozen:
            raise ValueError("the Phase 7 protocol is not frozen")

    def holdout_identity(self) -> dict[str, Any]:
        identity: dict[str, Any] = {
            "split": str(self.holdout.get("split", "")),
            "primary_seed": int(self.holdout.get("primary_seed", 0)),
            "replication_seeds": [int(seed) for seed in self.holdout.get("replication_seeds", [])],
            "dataset_ids": [str(value) for value in self.holdout.get("dataset_ids", [])],
            "manifest_hashes": [str(value) for value in self.holdout.get("manifest_hashes", [])],
            "truth_hashes": [str(value) for value in self.holdout.get("truth_hashes", [])],
            "split_config_hash": str(self.holdout.get("split_config_hash", "")),
            "code_version": str(self.holdout.get("code_version", "")),
        }
        if identity["split"] != "detection_holdout":
            raise ValueError("the Phase 7 primary holdout must use the detection_holdout split")
        if identity["primary_seed"] <= 0:
            raise ValueError("a positive primary holdout seed is required")
        if len(set(identity["replication_seeds"])) != len(identity["replication_seeds"]):
            raise ValueError("replication seeds must be unique")
        return identity

    def holdout_identity_frozen(self) -> bool:
        identity = self.holdout_identity()
        lengths = {
            len(identity["dataset_ids"]),
            len(identity["manifest_hashes"]),
            len(identity["truth_hashes"]),
        }
        return bool(
            len(lengths) == 1
            and identity["dataset_ids"]
            and all(value and len(value) == 64 for value in identity["manifest_hashes"])
            and all(value and len(value) == 64 for value in identity["truth_hashes"])
            and len(identity["split_config_hash"]) == 64
            and bool(identity["code_version"])
        )

    def to_dict(self) -> dict[str, Any]:
        return {**self.canonical_dict(), "protocol_hash": self.protocol_hash()}

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> Phase7Protocol:
        allowed = {
            "version",
            "status",
            "primary_metric",
            "primary_gate",
            "recall_gate",
            "latency_gate",
            "count_efficiency_gate",
            "calibration_gate",
            "distribution_shift",
            "multiplicity",
            "negative_controls",
            "holdout",
            "campaign",
        }
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown protocol fields: {sorted(unknown)}")
        controls = raw.get("negative_controls", [])
        if not isinstance(controls, Sequence) or isinstance(controls, (str, bytes)):
            raise ValueError("negative_controls must be a list")
        return cls(
            version=_text(raw.get("version"), name="version"),
            status=_text(raw.get("status"), name="status"),
            primary_metric=_text(raw.get("primary_metric"), name="primary_metric"),
            primary_gate=_mapping_copy(raw.get("primary_gate"), name="primary_gate"),
            recall_gate=_mapping_copy(raw.get("recall_gate"), name="recall_gate"),
            latency_gate=_mapping_copy(raw.get("latency_gate"), name="latency_gate"),
            count_efficiency_gate=_mapping_copy(
                raw.get("count_efficiency_gate"), name="count_efficiency_gate"
            ),
            calibration_gate=_mapping_copy(raw.get("calibration_gate"), name="calibration_gate"),
            distribution_shift=_mapping_copy(
                raw.get("distribution_shift"), name="distribution_shift"
            ),
            multiplicity=_mapping_copy(raw.get("multiplicity"), name="multiplicity"),
            negative_controls=tuple(str(value) for value in controls),
            holdout=_mapping_copy(raw.get("holdout"), name="holdout"),
            campaign=_mapping_copy(raw.get("campaign"), name="campaign"),
            source_config=dict(raw),
        )


@dataclass(frozen=True, slots=True)
class CampaignSection:
    name: str
    scenario: str
    seeds: tuple[int, ...]
    noise_profiles: tuple[str, ...]
    arms: tuple[str, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario,
            "seeds": list(self.seeds),
            "noise_profiles": list(self.noise_profiles),
            "arms": list(self.arms),
            **{key: value for key, value in self.extra.items() if value != []},
        }


@dataclass(frozen=True, slots=True)
class CampaignMatrix:
    version: str
    protocol: str
    sections: Mapping[str, CampaignSection]
    source_config: dict[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if self.version != "phase7-campaign.v1":
            raise ValueError("unsupported Phase 7 campaign matrix version")
        if not self.sections:
            raise ValueError("campaign matrix must define at least one section")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "protocol": self.protocol,
            "sections": {
                name: section.canonical_dict() for name, section in sorted(self.sections.items())
            },
        }

    def matrix_hash(self) -> str:
        return hash_config(self.canonical_dict())

    def section(self, name: str) -> CampaignSection:
        try:
            return self.sections[name]
        except KeyError as exc:
            raise ValueError(f"unknown campaign section: {name}") from exc

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> CampaignMatrix:
        allowed = {
            "version",
            "protocol",
            "calibration",
            "self",
            "shift",
            "ablation",
            "learning",
            "triage",
            "holdout",
        }
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown campaign matrix fields: {sorted(unknown)}")
        sections: dict[str, CampaignSection] = {}
        for name in ("calibration", "self", "shift", "holdout"):
            section_raw = _mapping(raw.get(name), name=name)
            scenario = _text(section_raw.get("scenario"), name=f"{name}.scenario")
            seeds = tuple(
                _integer(seed, name=f"{name}.seeds", minimum=1)
                for seed in section_raw.get("seeds", [])
            )
            profiles = tuple(str(profile) for profile in section_raw.get("noise_profiles", []))
            arms = tuple(str(arm) for arm in section_raw.get("arms", []))
            if not seeds:
                raise ValueError(f"{name}.seeds must not be empty")
            if not profiles:
                raise ValueError(f"{name}.noise_profiles must not be empty")
            extra = {
                key: value
                for key, value in section_raw.items()
                if key not in {"scenario", "seeds", "noise_profiles", "arms"}
            }
            sections[name] = CampaignSection(
                name=name,
                scenario=scenario,
                seeds=seeds,
                noise_profiles=profiles,
                arms=arms,
                extra=extra,
            )
        for name in ("ablation", "learning", "triage"):
            section_raw = _mapping(raw.get(name), name=name)
            scenario = str(section_raw.get("scenario", ""))
            seeds = tuple(
                _integer(seed, name=f"{name}.seeds", minimum=1)
                for seed in section_raw.get("seeds", [])
            )
            profiles = tuple(
                str(profile) for profile in section_raw.get("noise_profiles", ["profile-a.v1"])
            )
            arms = tuple(str(arm) for arm in section_raw.get("arms", []))
            sections[name] = CampaignSection(
                name=name,
                scenario=scenario,
                seeds=seeds,
                noise_profiles=profiles,
                arms=arms,
                extra={
                    key: value
                    for key, value in section_raw.items()
                    if key not in {"scenario", "seeds", "noise_profiles", "arms"}
                },
            )
        return cls(
            version=_text(raw.get("version"), name="version"),
            protocol=_text(raw.get("protocol"), name="protocol"),
            sections=sections,
            source_config=dict(raw),
        )


def load_protocol(path: Path | None = None) -> Phase7Protocol:
    target = path or DEFAULT_PROTOCOL
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    return Phase7Protocol.from_mapping(_mapping(raw, name=str(target)))


def load_campaign_matrix(path: Path | None = None) -> CampaignMatrix:
    target = path or DEFAULT_CAMPAIGN
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    return CampaignMatrix.from_mapping(_mapping(raw, name=str(target)))


__all__ = [
    "DEFAULT_CAMPAIGN",
    "DEFAULT_PROTOCOL",
    "CampaignMatrix",
    "CampaignSection",
    "Phase7Protocol",
    "load_campaign_matrix",
    "load_protocol",
]

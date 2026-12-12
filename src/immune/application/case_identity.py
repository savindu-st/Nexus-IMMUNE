"""Versioned case-identity policy for duplicate-family suppression (B1).

The policy is deliberately narrow: only families that can describe the same physical
episode are merged (the same family, `missing_scan`/`quantity_mismatch`, and
`expiry_drift`/`expiry_fefo`). A merge never deletes a case or an alarm: the secondary
alarm is attached to the primary case as evidence and a `DUPLICATE` suppression record is
kept for audit. The default is disabled so existing reports and hashes are unchanged until
B4 evaluates the arm.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

_DEFAULT_GROUPS: dict[str, tuple[str, ...]] = {
    "quantity": ("missing_scan", "quantity_mismatch"),
    "expiry": ("expiry_drift", "expiry_fefo"),
}


@dataclass(frozen=True, slots=True)
class CaseIdentityPolicy:
    version: str = "case-identity.v1"
    policy_version: str = "policy.case-identity.v1"
    enabled: bool = False
    merge_window_minutes: int = 60
    family_groups: Mapping[str, tuple[str, ...]] = field(default_factory=lambda: _DEFAULT_GROUPS)

    def __post_init__(self) -> None:
        if self.merge_window_minutes < 1:
            raise ValueError("merge_window_minutes must be >= 1")
        groups = dict(self.family_groups or _DEFAULT_GROUPS)
        seen: set[str] = set()
        cleaned: dict[str, tuple[str, ...]] = {}
        for group, families in sorted(groups.items()):
            if not group:
                raise ValueError("family group name must be non-empty")
            values = tuple(str(value) for value in families)
            if not values:
                raise ValueError(f"family group {group!r} must not be empty")
            if len(values) != len(set(values)):
                raise ValueError(f"family group {group!r} has duplicates")
            overlap = seen & set(values)
            if overlap:
                raise ValueError(f"families appear in more than one group: {sorted(overlap)}")
            seen.update(values)
            cleaned[group] = values
        object.__setattr__(self, "family_groups", cleaned)

    def compatible(self, left: str | None, right: str | None) -> bool:
        if not left or not right:
            return False
        if left == right:
            return True
        if not self.enabled:
            return False
        for families in self.family_groups.values():
            if left in families and right in families:
                return True
        return False

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "policy_version": self.policy_version,
            "enabled": self.enabled,
            "merge_window_minutes": self.merge_window_minutes,
            "family_groups": {
                group: list(families) for group, families in sorted(self.family_groups.items())
            },
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> CaseIdentityPolicy:
        allowed = {"version", "policy_version", "enabled", "merge_window_minutes", "family_groups"}
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown case identity fields: {sorted(unknown)}")
        groups_raw = raw.get("family_groups", _DEFAULT_GROUPS)
        if not isinstance(groups_raw, Mapping):
            raise ValueError("family_groups must be a mapping")
        groups: dict[str, tuple[str, ...]] = {}
        for group, families in groups_raw.items():
            if not isinstance(families, list) or not all(
                isinstance(value, str) for value in families
            ):
                raise ValueError("each family group must be a list of strings")
            groups[str(group)] = tuple(families)
        enabled = raw.get("enabled", False)
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be a boolean")
        return cls(
            version=str(raw.get("version", "case-identity.v1")),
            policy_version=str(raw.get("policy_version", "policy.case-identity.v1")),
            enabled=enabled,
            merge_window_minutes=int(raw.get("merge_window_minutes", 60)),
            family_groups=groups,
        )


__all__ = ["CaseIdentityPolicy"]

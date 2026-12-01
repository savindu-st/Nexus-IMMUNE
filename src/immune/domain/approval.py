"""Approval binding primitives (architecture §7.5).

An approval is immutable and bound to
``(case_id, action_level, action_type, target_hash, parameters_hash, policy_version)`` with
an expiry. The database is the final enforcement point; these types keep the application
side honest and give tests a single construction path.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from immune.domain.events import ActionLevel, ActionType
from immune.domain.ids import validate_run_id
from immune.domain.time import ensure_utc

#: Which approval levels may authorise each control action. L3 is QA/controller;
#: L4 is manager (architecture §7.4). Adjustments need a human approval at either level.
ACTION_LEVELS_BY_TYPE: dict[ActionType, frozenset[ActionLevel]] = {
    ActionType.ADJUSTMENT: frozenset({ActionLevel.L3, ActionLevel.L4}),
    ActionType.QUARANTINE: frozenset({ActionLevel.L3}),
    ActionType.RELEASE: frozenset({ActionLevel.L3}),
    ActionType.FREEZE: frozenset({ActionLevel.L4}),
    ActionType.UNFREEZE: frozenset({ActionLevel.L4}),
}


def compatible_levels(action_type: ActionType) -> frozenset[ActionLevel]:
    return ACTION_LEVELS_BY_TYPE[action_type]


@dataclass(frozen=True, slots=True)
class ApprovalBinding:
    approval_id: UUID
    run_id: str
    case_id: UUID
    action_level: ActionLevel
    action_type: ActionType
    target_hash: bytes
    parameters_hash: bytes
    policy_version: str
    requested_by_ref: str
    approved_by_ref: str
    approved_by_role: str
    expires_at: datetime
    created_at: datetime

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        if len(self.target_hash) != 32:
            raise ValueError("target_hash must be a SHA-256 digest")
        if len(self.parameters_hash) != 32:
            raise ValueError("parameters_hash must be a SHA-256 digest")
        if not self.policy_version:
            raise ValueError("policy_version must be non-empty")
        if not self.requested_by_ref or not self.approved_by_ref:
            raise ValueError("requester and approver references must be non-empty")
        if self.requested_by_ref == self.approved_by_ref:
            raise ValueError("requester cannot approve their own action")
        ensure_utc(self.expires_at)
        ensure_utc(self.created_at)
        if self.expires_at <= self.created_at:
            raise ValueError("approval expires_at must be after created_at")
        if self.action_level not in compatible_levels(self.action_type):
            raise ValueError(f"action {self.action_type} cannot be approved at {self.action_level}")


@dataclass(frozen=True, slots=True)
class ApprovalReservation:
    approval_id: UUID
    reserved_at: datetime
    command_id: UUID
    consumed_at: datetime | None = None

    def __post_init__(self) -> None:
        ensure_utc(self.reserved_at)
        if self.consumed_at is not None:
            ensure_utc(self.consumed_at)
            if self.consumed_at < self.reserved_at:
                raise ValueError("consumption cannot precede reservation")

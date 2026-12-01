"""Role-based access control and approval eligibility (architecture §11.2).

This module is pure policy: it imports the domain only. It is the single place where the
role matrix, separation of duties and the "admin cannot approve stock writes" rule live.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from immune.domain.approval import compatible_levels
from immune.domain.errors import ApprovalPolicyError
from immune.domain.events import ActionLevel, ActionType


class Role(StrEnum):
    VIEWER = "viewer"
    SUPERVISOR = "supervisor"
    CONTROLLER = "controller"
    QA = "QA"
    MANAGER = "manager"
    ADMIN = "admin"


class Permission(StrEnum):
    READ = "read"
    ASSIGN_L1_L2 = "assign_l1_l2"
    COUNT_L2 = "count_l2"
    APPROVE_L3 = "approve_l3"
    APPROVE_L4 = "approve_l4"
    ADMIN_USERS = "admin_users"


ROLE_MATRIX: dict[Role, frozenset[Permission]] = {
    Role.VIEWER: frozenset({Permission.READ}),
    Role.SUPERVISOR: frozenset({Permission.READ, Permission.ASSIGN_L1_L2}),
    Role.CONTROLLER: frozenset({Permission.READ, Permission.COUNT_L2, Permission.APPROVE_L3}),
    Role.QA: frozenset({Permission.READ, Permission.APPROVE_L3}),
    Role.MANAGER: frozenset({Permission.READ, Permission.APPROVE_L3, Permission.APPROVE_L4}),
    Role.ADMIN: frozenset({Permission.READ, Permission.ADMIN_USERS}),
}

#: Control actions are stock writes; no admin may approve any of them.
STOCK_WRITE_ACTIONS = frozenset(ActionType)


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    action_level: ActionLevel
    action_type: ActionType
    requested_by_ref: str
    approved_by_ref: str
    approved_by_role: Role


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in ROLE_MATRIX[role]


def can_approve(role: Role, level: ActionLevel) -> bool:
    if role is Role.ADMIN:
        return False
    needed = Permission.APPROVE_L3 if level is ActionLevel.L3 else Permission.APPROVE_L4
    return needed in ROLE_MATRIX[role]


def validate_approval(request: ApprovalRequest) -> None:
    """Raise ``ApprovalPolicyError`` when an approval must be rejected.

    Rules:

    * requester and approver must differ;
    * admin cannot approve stock writes;
    * L3 requires QA or controller; L4 requires manager;
    * the action type must be allowed at the requested level.
    """
    if request.requested_by_ref == request.approved_by_ref:
        raise ApprovalPolicyError("requester cannot approve their own action")
    if request.approved_by_role is Role.ADMIN:
        raise ApprovalPolicyError("admin cannot approve stock writes")
    if not can_approve(request.approved_by_role, request.action_level):
        raise ApprovalPolicyError(
            f"role {request.approved_by_role} cannot approve {request.action_level}"
        )
    if request.action_level not in compatible_levels(request.action_type):
        raise ApprovalPolicyError(
            f"action {request.action_type} is not compatible with {request.action_level}"
        )


def role_matrix_rows() -> list[dict[str, object]]:
    """Stable, human-readable matrix used by docs and tests."""
    return [
        {
            "role": role.value,
            "read": has_permission(role, Permission.READ),
            "assign_l1_l2": has_permission(role, Permission.ASSIGN_L1_L2),
            "count_l2": has_permission(role, Permission.COUNT_L2),
            "approve_l3": has_permission(role, Permission.APPROVE_L3),
            "approve_l4": has_permission(role, Permission.APPROVE_L4),
            "admin": has_permission(role, Permission.ADMIN_USERS),
        }
        for role in Role
    ]

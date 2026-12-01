from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from immune.domain.approval import ApprovalBinding, ApprovalReservation
from immune.domain.errors import ApprovalPolicyError
from immune.domain.events import ActionLevel, ActionType
from immune.policy.rbac import (
    ApprovalRequest,
    Permission,
    Role,
    can_approve,
    has_permission,
    role_matrix_rows,
    validate_approval,
)

pytestmark = pytest.mark.unit


def test_role_matrix_matches_architecture() -> None:
    assert has_permission(Role.VIEWER, Permission.READ)
    assert not has_permission(Role.VIEWER, Permission.APPROVE_L3)
    assert has_permission(Role.SUPERVISOR, Permission.ASSIGN_L1_L2)
    assert not has_permission(Role.SUPERVISOR, Permission.APPROVE_L3)
    assert has_permission(Role.CONTROLLER, Permission.COUNT_L2)
    assert has_permission(Role.CONTROLLER, Permission.APPROVE_L3)
    assert not has_permission(Role.CONTROLLER, Permission.APPROVE_L4)
    assert has_permission(Role.QA, Permission.APPROVE_L3)
    assert has_permission(Role.MANAGER, Permission.APPROVE_L4)
    assert not has_permission(Role.ADMIN, Permission.APPROVE_L3)
    assert has_permission(Role.ADMIN, Permission.ADMIN_USERS)
    assert len(role_matrix_rows()) == len(Role)


def test_approval_eligibility() -> None:
    assert can_approve(Role.QA, ActionLevel.L3)
    assert can_approve(Role.CONTROLLER, ActionLevel.L3)
    assert can_approve(Role.MANAGER, ActionLevel.L4)
    assert not can_approve(Role.ADMIN, ActionLevel.L3)
    assert not can_approve(Role.SUPERVISOR, ActionLevel.L3)
    validate_approval(
        ApprovalRequest(
            action_level=ActionLevel.L3,
            action_type=ActionType.QUARANTINE,
            requested_by_ref="triage",
            approved_by_ref="qa-1",
            approved_by_role=Role.QA,
        )
    )


@pytest.mark.parametrize(
    "approval_request",
    [
        ApprovalRequest(
            action_level=ActionLevel.L3,
            action_type=ActionType.QUARANTINE,
            requested_by_ref="same",
            approved_by_ref="same",
            approved_by_role=Role.QA,
        ),
        ApprovalRequest(
            action_level=ActionLevel.L3,
            action_type=ActionType.QUARANTINE,
            requested_by_ref="triage",
            approved_by_ref="admin-1",
            approved_by_role=Role.ADMIN,
        ),
        ApprovalRequest(
            action_level=ActionLevel.L4,
            action_type=ActionType.FREEZE,
            requested_by_ref="triage",
            approved_by_ref="qa-1",
            approved_by_role=Role.QA,
        ),
        ApprovalRequest(
            action_level=ActionLevel.L3,
            action_type=ActionType.FREEZE,
            requested_by_ref="triage",
            approved_by_ref="controller-1",
            approved_by_role=Role.CONTROLLER,
        ),
    ],
)
def test_approval_violations(approval_request: ApprovalRequest) -> None:
    with pytest.raises(ApprovalPolicyError):
        validate_approval(approval_request)


def test_approval_binding_requires_hashes_and_ordered_times() -> None:
    now = datetime.now(tz=UTC)
    binding = ApprovalBinding(
        approval_id=uuid4(),
        run_id="run-1",
        case_id=uuid4(),
        action_level=ActionLevel.L3,
        action_type=ActionType.QUARANTINE,
        target_hash=b"a" * 32,
        parameters_hash=b"b" * 32,
        policy_version="policy.v1",
        requested_by_ref="triage",
        approved_by_ref="qa-1",
        approved_by_role="QA",
        expires_at=now + timedelta(hours=1),
        created_at=now,
    )
    assert binding.action_level is ActionLevel.L3
    with pytest.raises(ValueError):
        ApprovalBinding(
            approval_id=uuid4(),
            run_id="run-1",
            case_id=uuid4(),
            action_level=ActionLevel.L3,
            action_type=ActionType.QUARANTINE,
            target_hash=b"short",
            parameters_hash=b"b" * 32,
            policy_version="policy.v1",
            requested_by_ref="triage",
            approved_by_ref="qa-1",
            approved_by_role="QA",
            expires_at=now + timedelta(hours=1),
            created_at=now,
        )


def test_reservation_consumption_order() -> None:
    now = datetime.now(tz=UTC)
    reservation = ApprovalReservation(
        approval_id=uuid4(),
        reserved_at=now,
        command_id=uuid4(),
        consumed_at=now + timedelta(minutes=1),
    )
    assert reservation.consumed_at is not None
    with pytest.raises(ValueError):
        ApprovalReservation(
            approval_id=uuid4(),
            reserved_at=now,
            command_id=uuid4(),
            consumed_at=now - timedelta(seconds=1),
        )

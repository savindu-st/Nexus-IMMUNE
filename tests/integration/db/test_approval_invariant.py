from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import psycopg
import pytest

from tests.integration.db.support import (
    ApprovalFixture,
    consume,
    create_approval,
    insert_control_event,
    reserve,
)

pytestmark = pytest.mark.db


def _error_text(exc: psycopg.Error) -> str:
    return str(exc)


def test_control_event_without_approval_is_rejected(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    consume(db, approval)
    with pytest.raises(psycopg.Error) as caught:
        insert_control_event(db, approval, approval_id=None)
    assert "CONTROL_WITHOUT_APPROVAL" in _error_text(caught.value)


def test_control_event_before_consumption_is_rejected(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    with pytest.raises(psycopg.Error) as caught:
        insert_control_event(db, approval)
    assert "APPROVAL_NOT_CONSUMED" in _error_text(caught.value)


def test_control_event_requires_a_reservation(db: psycopg.Connection[tuple[object, ...]]) -> None:
    approval = create_approval(db)
    with pytest.raises(psycopg.Error) as caught:
        insert_control_event(db, approval)
    assert "APPROVAL_NOT_RESERVED" in _error_text(caught.value)


def test_control_event_hash_mismatch_is_rejected(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    consume(db, approval)
    with pytest.raises(psycopg.Error) as caught:
        insert_control_event(db, approval, parameters_hash=b"\xcc" * 32)
    assert "APPROVAL_HASH_MISMATCH" in _error_text(caught.value)


def test_control_event_action_type_mismatch_is_rejected(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    consume(db, approval)
    with pytest.raises(psycopg.Error) as caught:
        insert_control_event(db, approval, event_type="freeze")
    assert "APPROVAL_ACTION_MISMATCH" in _error_text(caught.value)


def test_approval_reuse_is_rejected(db: psycopg.Connection[tuple[object, ...]]) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    consume(db, approval)
    insert_control_event(db, approval)
    with pytest.raises(psycopg.Error) as caught:
        insert_control_event(db, approval)
    assert "APPROVAL_ALREADY_CONSUMED" in _error_text(caught.value)


def test_reservation_after_expiry_is_rejected(db: psycopg.Connection[tuple[object, ...]]) -> None:
    approval = create_approval(db, expires_in=timedelta(seconds=1))
    with pytest.raises(psycopg.Error) as caught:
        reserve(db, approval, reserved_at_sql="now() + interval '5 seconds'")
    assert "APPROVAL_EXPIRED" in _error_text(caught.value)


def test_reservation_before_expiry_survives_late_consumption(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    approval = create_approval(db, expires_in=timedelta(seconds=30))
    reserve(db, approval)
    consume(db, approval, consumed_at_sql="now() + interval '2 hours'")
    insert_control_event(db, approval, occurred_at_sql="now() + interval '2 hours'")
    row = db.execute(
        "SELECT consumed_at IS NOT NULL FROM triage.approval_use WHERE approval_id=%s",
        (approval.approval_id,),
    ).fetchone()
    assert row == (True,)


def test_second_reservation_for_one_approval_is_rejected(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    with pytest.raises(psycopg.errors.UniqueViolation):
        reserve(db, approval)


def test_requester_cannot_approve_their_own_action(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        create_approval(db, requested_by_ref="same-ref", approved_by_ref="same-ref")


def test_admin_cannot_approve_a_stock_write(db: psycopg.Connection[tuple[object, ...]]) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        create_approval(db, approved_by_role="admin")


@pytest.mark.parametrize(
    ("level", "action_type", "role"),
    [
        ("L3", "quarantine", "controller"),
        ("L3", "release", "manager"),
        ("L4", "freeze", "manager"),
        ("L4", "adjustment", "manager"),
        ("L3", "adjustment", "QA"),
    ],
)
def test_compatible_level_action_role_combinations_are_accepted(
    db: psycopg.Connection[tuple[object, ...]],
    level: str,
    action_type: str,
    role: str,
) -> None:
    approval = create_approval(
        db, action_level=level, action_type=action_type, approved_by_role=role
    )
    assert approval.action_level == level


@pytest.mark.parametrize(
    ("level", "action_type", "role"),
    [
        ("L4", "freeze", "QA"),
        ("L4", "freeze", "controller"),
        ("L3", "freeze", "QA"),
        ("L4", "quarantine", "manager"),
    ],
)
def test_incompatible_level_action_role_combinations_are_rejected(
    db: psycopg.Connection[tuple[object, ...]],
    level: str,
    action_type: str,
    role: str,
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        create_approval(db, action_level=level, action_type=action_type, approved_by_role=role)


def test_approvals_are_immutable(db: psycopg.Connection[tuple[object, ...]]) -> None:
    approval = create_approval(db)
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            "UPDATE triage.approval SET policy_version='policy.v2' WHERE approval_id=%s",
            (approval.approval_id,),
        )
    assert "APPROVAL_IMMUTABLE" in _error_text(caught.value)
    with pytest.raises(psycopg.Error) as caught:
        db.execute("DELETE FROM triage.approval WHERE approval_id=%s", (approval.approval_id,))
    assert "APPROVAL_IMMUTABLE" in _error_text(caught.value)


def test_approval_use_is_immutable_except_consumption(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            "UPDATE triage.approval_use SET reserved_at=now()+interval '1 second' "
            "WHERE approval_id=%s",
            (approval.approval_id,),
        )
    assert "APPROVAL_USE_IMMUTABLE" in _error_text(caught.value)
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            "DELETE FROM triage.approval_use WHERE approval_id=%s",
            (approval.approval_id,),
        )
    assert "APPROVAL_USE_IMMUTABLE" in _error_text(caught.value)


def test_consumed_approval_use_cannot_be_updated_again(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    consume(db, approval)
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            "UPDATE triage.approval_use SET consumed_at=now()+interval '1 second' "
            "WHERE approval_id=%s",
            (approval.approval_id,),
        )
    assert "APPROVAL_ALREADY_CONSUMED" in _error_text(caught.value)


def test_control_event_must_reference_same_run(db: psycopg.Connection[tuple[object, ...]]) -> None:
    approval = create_approval(db)
    reserve(db, approval)
    consume(db, approval)
    other_run = uuid4().hex[:12]
    db.execute("INSERT INTO ingestion.run (run_id) VALUES (%s)", (f"run-{other_run}",))
    # Direct insert into the other run with an approval from the first run.
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            """
            INSERT INTO ingestion.event_log (
                run_id, event_id, type, event_class, occurred_at, source_id, source_seq,
                schema_version, approval_id, control_target_hash, control_parameters_hash,
                canonical_hash, lot_id, location
            ) VALUES (
                %s,%s,'quarantine','control',now(),'control.writer',1,1,
                %s,%s,%s,%s,'LOT-1','BIN-1'
            )
            """,
            (
                f"run-{other_run}",
                uuid4(),
                approval.approval_id,
                approval.target_hash,
                approval.parameters_hash,
                b"\x33" * 32,
            ),
        )
    assert "APPROVAL_NOT_FOUND" in _error_text(caught.value)


def test_binding_hash_columns_are_required(db: psycopg.Connection[tuple[object, ...]]) -> None:
    approval: ApprovalFixture = create_approval(db)
    reserve(db, approval)
    consume(db, approval)
    with pytest.raises(psycopg.Error) as caught:
        db.execute(
            """
            INSERT INTO ingestion.event_log (
                run_id, event_id, type, event_class, occurred_at, source_id, source_seq,
                schema_version, approval_id, canonical_hash, lot_id, location
            ) VALUES (%s,%s,'quarantine','control',now(),'control.writer',9,1,%s,%s,'LOT-1','BIN-1')
            """,
            (approval.run_id, uuid4(), approval.approval_id, b"\x44" * 32),
        )
    assert "APPROVAL_HASH_MISMATCH" in _error_text(caught.value)

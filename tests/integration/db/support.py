from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import psycopg

from immune.application.canonical import audit_entry_hash

GENESIS = b"\x00" * 32


@dataclass(frozen=True)
class ApprovalFixture:
    run_id: str
    case_id: UUID
    approval_id: UUID
    command_id: UUID
    target_hash: bytes
    parameters_hash: bytes
    action_type: str = "quarantine"
    action_level: str = "L3"


def new_run_id(prefix: str = "run-test") -> str:
    return f"{prefix}-{uuid4().hex[:16]}"


def ensure_run(conn: psycopg.Connection[tuple[object, ...]], run_id: str) -> None:
    conn.execute(
        "INSERT INTO ingestion.run (run_id) VALUES (%s) ON CONFLICT (run_id) DO NOTHING",
        (run_id,),
    )


def ensure_case(conn: psycopg.Connection[tuple[object, ...]], run_id: str, case_id: UUID) -> None:
    ensure_run(conn, run_id)
    conn.execute(
        'INSERT INTO triage."case" (case_id, run_id, case_key) VALUES (%s, %s, %s)',
        (case_id, run_id, f"case-key-{case_id}"),
    )


def create_approval(
    conn: psycopg.Connection[tuple[object, ...]],
    *,
    run_id: str | None = None,
    action_level: str = "L3",
    action_type: str = "quarantine",
    approved_by_role: str = "QA",
    requested_by_ref: str = "triage",
    approved_by_ref: str = "qa-1",
    target_hash: bytes = b"\xaa" * 32,
    parameters_hash: bytes = b"\xbb" * 32,
    expires_in: timedelta = timedelta(hours=1),
    idempotency_key: str | None = None,
) -> ApprovalFixture:
    run_id = run_id or new_run_id()
    case_id = uuid4()
    approval_id = uuid4()
    command_id = uuid4()
    ensure_case(conn, run_id, case_id)
    conn.execute(
        """
        INSERT INTO triage.approval (
            approval_id, run_id, case_id, action_level, action_type, target_hash,
            parameters_hash, policy_version, requested_by_ref, approved_by_ref,
            approved_by_role, expires_at
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,'policy.v1',%s,%s,%s, now() + %s)
        """,
        (
            approval_id,
            run_id,
            case_id,
            action_level,
            action_type,
            target_hash,
            parameters_hash,
            requested_by_ref,
            approved_by_ref,
            approved_by_role,
            expires_in,
        ),
    )
    conn.execute(
        """
        INSERT INTO triage.control_command
            (command_id, run_id, approval_id, idempotency_key)
        VALUES (%s, %s, %s, %s)
        """,
        (command_id, run_id, approval_id, idempotency_key or f"idem-{uuid4().hex}"),
    )
    return ApprovalFixture(
        run_id=run_id,
        case_id=case_id,
        approval_id=approval_id,
        command_id=command_id,
        target_hash=target_hash,
        parameters_hash=parameters_hash,
        action_type=action_type,
        action_level=action_level,
    )


def reserve(
    conn: psycopg.Connection[tuple[object, ...]],
    approval: ApprovalFixture,
    *,
    reserved_at_sql: str = "now()",
) -> None:
    conn.execute(
        f"""
        INSERT INTO triage.approval_use (approval_id, reserved_at, command_id)
        VALUES (%s, {reserved_at_sql}, %s)
        """,
        (approval.approval_id, approval.command_id),
    )


def consume(
    conn: psycopg.Connection[tuple[object, ...]],
    approval: ApprovalFixture,
    *,
    consumed_at_sql: str = "now()",
) -> None:
    conn.execute(
        f"UPDATE triage.approval_use SET consumed_at = {consumed_at_sql} WHERE approval_id = %s",
        (approval.approval_id,),
    )


_MISSING = object()


def insert_control_event(
    conn: psycopg.Connection[tuple[object, ...]],
    approval: ApprovalFixture,
    *,
    source_seq: int | None = None,
    event_id: UUID | None = None,
    approval_id: UUID | object | None = _MISSING,
    target_hash: bytes | None = None,
    parameters_hash: bytes | None = None,
    event_type: str | None = None,
    occurred_at_sql: str = "now()",
) -> UUID:
    event_id = event_id or uuid4()
    resolved_approval_id = approval.approval_id if approval_id is _MISSING else approval_id
    conn.execute(
        f"""
        INSERT INTO ingestion.event_log (
            run_id, event_id, type, event_class, occurred_at, source_id, source_seq,
            schema_version, approval_id, control_target_hash, control_parameters_hash,
            canonical_hash, lot_id, location
        ) VALUES (
            %s, %s, %s, 'control', {occurred_at_sql}, 'control.writer', %s, 1, %s, %s, %s,
            %s, 'LOT-1', 'BIN-1'
        )
        """,
        (
            approval.run_id,
            event_id,
            event_type or approval.action_type,
            source_seq if source_seq is not None else uuid4().int % 1_000_000,
            resolved_approval_id,
            target_hash if target_hash is not None else approval.target_hash,
            parameters_hash if parameters_hash is not None else approval.parameters_hash,
            b"\x11" * 32,
        ),
    )
    return event_id


def insert_observation_event(
    conn: psycopg.Connection[tuple[object, ...]],
    run_id: str,
    *,
    source_id: str = "wms.receiving",
    source_seq: int = 1,
    event_id: UUID | None = None,
    canonical_hash: bytes = b"\x22" * 32,
) -> UUID:
    event_id = event_id or uuid4()
    conn.execute(
        """
        INSERT INTO ingestion.event_log (
            run_id, event_id, type, event_class, occurred_at, source_id, source_seq,
            schema_version, canonical_hash, gtin, lot_id, to_location, qty, uom
        ) VALUES (%s, %s, 'receipt', 'observation', now(), %s, %s, 1, %s,
                  '01234567890123', 'LOT-1', 'DOCK-1', 1.000, 'EA')
        """,
        (run_id, event_id, source_id, source_seq, canonical_hash),
    )
    return event_id


def append_audit_entry(
    conn: psycopg.Connection[tuple[object, ...]],
    run_id: str,
    seq: int,
    payload: bytes,
    *,
    occurred_at: datetime | None = None,
    previous_hash: bytes | None = None,
) -> bytes:
    if previous_hash is None:
        if seq == 1:
            previous_hash = GENESIS
        else:
            row = conn.execute(
                "SELECT entry_hash FROM audit.audit_log WHERE run_id=%s AND seq=%s",
                (run_id, seq - 1),
            ).fetchone()
            if row is None:
                raise AssertionError("previous audit entry missing")
            previous_hash = bytes(row[0])
    entry_hash = audit_entry_hash(previous_hash, payload)
    conn.execute(
        """
        INSERT INTO audit.audit_log (
            audit_id, run_id, seq, occurred_at, event_type, actor_role,
            payload, prev_hash, entry_hash
        ) VALUES (%s, %s, %s, %s, 'approval.created', 'triage', %s, %s, %s)
        """,
        (
            uuid4(),
            run_id,
            seq,
            occurred_at or datetime.now(tz=UTC),
            payload,
            previous_hash,
            entry_hash,
        ),
    )
    return entry_hash

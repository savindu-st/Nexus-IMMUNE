"""Roles, least-privilege grants, the control-event guard and trust boundaries.

This revision is the executable role matrix from architecture §11.2 and ADR-0009:

* ``immune_app`` is the engine: ingestion, cases, audit append; no DELETE on the event log;
  no grants on ``sim_truth``.
* ``immune_control_writer`` can reserve and consume approvals and append control events;
  it cannot mutate approvals.
* ``immune_simulator`` owns ``sim_truth`` only.
* ``immune_eval`` reads truth and engine outputs; it has no production write grants.
* ``immune_audit`` appends and reads the audit chain and approver identity only.
* ``immune_readonly`` reads cases and approvals, never approver identity or truth.

The control-event trigger enforces the zero-unapproved-write chain at the database, not in
application code.

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

ROLES = (
    "immune_app",
    "immune_control_writer",
    "immune_simulator",
    "immune_eval",
    "immune_audit",
    "immune_readonly",
)

STATEMENTS = [
    f"""
    DO $$
    BEGIN
        {" ".join(
            f"IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') "
            f"THEN CREATE ROLE {role} NOLOGIN; END IF;"
            for role in ROLES
        )}
    END
    $$
    """,
    "REVOKE ALL ON SCHEMA gateway, ingestion, triage, audit, ops, sim_truth, twin, learning, query FROM PUBLIC",
    """
    REVOKE ALL ON ALL TABLES IN SCHEMA
        gateway, ingestion, triage, audit, ops, sim_truth, twin, learning, query
    FROM PUBLIC
    """,
    """
    REVOKE ALL ON ALL SEQUENCES IN SCHEMA
        gateway, ingestion, triage, audit, ops, sim_truth, twin, learning, query
    FROM PUBLIC
    """,
    """
    REVOKE ALL ON ALL FUNCTIONS IN SCHEMA
        ingestion, triage, audit, ops
    FROM PUBLIC
    """,
    # Engine application role.
    """
    GRANT USAGE ON SCHEMA gateway, ingestion, triage, audit, ops, twin, learning, query
        TO immune_app
    """,
    "GRANT SELECT, INSERT ON gateway.api_client TO immune_app",
    "GRANT SELECT, INSERT ON ingestion.run TO immune_app",
    "GRANT SELECT, INSERT ON ingestion.event_log TO immune_app",
    "GRANT SELECT, INSERT ON ingestion.ingest_reject TO immune_app",
    "GRANT SELECT, INSERT ON ingestion.state_snapshot TO immune_app",
    "GRANT SELECT ON ingestion.raw_event_archive TO immune_app",
    "GRANT SELECT, INSERT ON triage.\"case\" TO immune_app",
    "GRANT UPDATE ON triage.\"case\" TO immune_app",
    "GRANT SELECT, INSERT ON triage.approval TO immune_app",
    "GRANT SELECT ON triage.approval_use TO immune_app",
    "GRANT SELECT, INSERT, UPDATE ON triage.control_command TO immune_app",
    "GRANT SELECT, INSERT ON audit.audit_log TO immune_app",
    "GRANT EXECUTE ON FUNCTION audit.verify_chain(text) TO immune_app",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA ingestion TO immune_app",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA triage TO immune_app",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA ops TO immune_app",
    # Control writer: only holder of WMS write credentials in later phases.
    """
    GRANT USAGE ON SCHEMA ingestion, triage, audit TO immune_control_writer
    """,
    "GRANT SELECT ON ingestion.run TO immune_control_writer",
    "GRANT SELECT, INSERT ON ingestion.event_log TO immune_control_writer",
    "GRANT SELECT ON triage.\"case\" TO immune_control_writer",
    "GRANT SELECT ON triage.approval TO immune_control_writer",
    "GRANT SELECT, INSERT, UPDATE ON triage.control_command TO immune_control_writer",
    "GRANT SELECT, INSERT ON triage.approval_use TO immune_control_writer",
    "GRANT UPDATE (consumed_at) ON triage.approval_use TO immune_control_writer",
    "GRANT SELECT, INSERT ON audit.audit_log TO immune_control_writer",
    "GRANT EXECUTE ON FUNCTION audit.verify_chain(text) TO immune_control_writer",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA ingestion TO immune_control_writer",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA triage TO immune_control_writer",
    # Simulator owns sealed truth and nothing else.
    "GRANT USAGE, CREATE ON SCHEMA sim_truth TO immune_simulator",
    # Evaluation reads truth and engine outputs, never writes production data.
    """
    GRANT USAGE ON SCHEMA sim_truth, query, triage, ingestion TO immune_eval
    """,
    "GRANT SELECT ON ALL TABLES IN SCHEMA sim_truth TO immune_eval",
    "GRANT SELECT ON triage.\"case\", triage.approval TO immune_eval",
    "GRANT SELECT ON ingestion.event_log TO immune_eval",
    # Audit sink and approver identity.
    "GRANT USAGE ON SCHEMA audit TO immune_audit",
    "GRANT SELECT, INSERT ON audit.audit_log TO immune_audit",
    "GRANT SELECT, INSERT ON audit.approval_identity TO immune_audit",
    "GRANT EXECUTE ON FUNCTION audit.verify_chain(text) TO immune_audit",
    # Read-only Query/UI role.
    "GRANT USAGE ON SCHEMA gateway, triage, query TO immune_readonly",
    "GRANT SELECT ON gateway.api_client TO immune_readonly",
    "GRANT SELECT ON triage.\"case\", triage.approval TO immune_readonly",
    # Control-event guard.
    """
    CREATE FUNCTION ingestion.enforce_control_approval() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        approval record;
        reservation record;
    BEGIN
        IF NEW.event_class <> 'control' THEN
            IF NEW.approval_id IS NOT NULL THEN
                RAISE EXCEPTION 'APPROVAL_ON_NON_CONTROL: approval_id is control-only'
                    USING ERRCODE = 'P0001';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.approval_id IS NULL THEN
            RAISE EXCEPTION 'CONTROL_WITHOUT_APPROVAL: control events require an approval'
                USING ERRCODE = 'P0001';
        END IF;
        IF NEW.control_target_hash IS NULL OR NEW.control_parameters_hash IS NULL THEN
            RAISE EXCEPTION 'APPROVAL_HASH_MISMATCH: control hashes are required'
                USING ERRCODE = 'P0001';
        END IF;
        IF EXISTS (
            SELECT 1 FROM ingestion.event_log
            WHERE run_id = NEW.run_id
              AND approval_id = NEW.approval_id
              AND event_class = 'control'
        ) THEN
            RAISE EXCEPTION 'APPROVAL_ALREADY_CONSUMED: approval reuse is forbidden'
                USING ERRCODE = 'P0001';
        END IF;

        SELECT * INTO approval
        FROM triage.approval
        WHERE approval_id = NEW.approval_id AND run_id = NEW.run_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'APPROVAL_NOT_FOUND: approval does not exist in this run'
                USING ERRCODE = 'P0001';
        END IF;
        IF approval.action_type <> NEW.type THEN
            RAISE EXCEPTION 'APPROVAL_ACTION_MISMATCH: approval is for a different action'
                USING ERRCODE = 'P0001';
        END IF;
        IF approval.target_hash <> NEW.control_target_hash
           OR approval.parameters_hash <> NEW.control_parameters_hash THEN
            RAISE EXCEPTION 'APPROVAL_HASH_MISMATCH: target or parameters do not match'
                USING ERRCODE = 'P0001';
        END IF;
        IF approval.requested_by_ref = approval.approved_by_ref THEN
            RAISE EXCEPTION 'APPROVAL_SELF_APPROVAL: requester cannot approve'
                USING ERRCODE = 'P0001';
        END IF;
        IF NOT (
            (approval.action_level = 'L3'
                AND approval.approved_by_role IN ('controller','QA','manager'))
            OR
            (approval.action_level = 'L4'
                AND approval.approved_by_role = 'manager')
        ) THEN
            RAISE EXCEPTION 'APPROVAL_ROLE_MISMATCH: role is not allowed for the level'
                USING ERRCODE = 'P0001';
        END IF;

        SELECT * INTO reservation
        FROM triage.approval_use
        WHERE approval_id = NEW.approval_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'APPROVAL_NOT_RESERVED: approval has no reservation'
                USING ERRCODE = 'P0001';
        END IF;
        IF reservation.consumed_at IS NULL THEN
            RAISE EXCEPTION 'APPROVAL_NOT_CONSUMED: approval is only reserved'
                USING ERRCODE = 'P0001';
        END IF;
        IF reservation.reserved_at >= approval.expires_at THEN
            RAISE EXCEPTION 'APPROVAL_EXPIRED: approval was reserved after expiry'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER event_log_control_approval
        BEFORE INSERT ON ingestion.event_log
        FOR EACH ROW EXECUTE FUNCTION ingestion.enforce_control_approval()
    """,
    """
    CREATE UNIQUE INDEX event_log_control_approval_idx
        ON ingestion.event_log (run_id, approval_id)
        WHERE event_class = 'control' AND approval_id IS NOT NULL
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS event_log_control_approval ON ingestion.event_log")
    op.execute("DROP FUNCTION IF EXISTS ingestion.enforce_control_approval()")
    op.execute("DROP SCHEMA IF EXISTS sim_truth CASCADE")
    for role in ROLES:
        op.execute(f"DROP ROLE IF EXISTS {role}")

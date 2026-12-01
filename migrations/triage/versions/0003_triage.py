"""triage module: minimal case, immutable approval, single-use reservation, commands.

Safety from day one (architecture §12): approvals are immutable, ``approval_use`` has one
row per approval, only consumption mutates it, and a reservation after expiry is rejected.
The control-event guard itself lives in the roles/grants migration because it needs both
ingestion and triage objects.

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA IF NOT EXISTS triage",
    """
    CREATE TABLE triage."case" (
        case_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_key text NOT NULL,
        status text NOT NULL DEFAULT 'OPEN'
            CHECK (status IN (
                'OPEN','TRIAGED','AWAITING_APPROVAL','ACTIONED',
                'CLOSED_CONFIRMED','CLOSED_REJECTED','SUPERSEDED','EXPIRED'
            )),
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        primary_archetype text,
        resolved_location_id text,
        parent_case_id uuid REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        provisional_basis boolean NOT NULL DEFAULT false,
        first_seen timestamptz,
        last_seen timestamptz,
        metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (run_id, case_key)
    )
    """,
    """
    CREATE INDEX case_open_idx
        ON triage."case" (run_id, status, created_at)
        WHERE status IN ('OPEN','TRIAGED','AWAITING_APPROVAL','ACTIONED')
    """,
    """
    CREATE TABLE triage.approval (
        approval_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        action_level text NOT NULL CHECK (action_level IN ('L3','L4')),
        action_type text NOT NULL
            CHECK (action_type IN ('adjustment','quarantine','release','freeze','unfreeze')),
        target_hash bytea NOT NULL CHECK (octet_length(target_hash) = 32),
        parameters_hash bytea NOT NULL CHECK (octet_length(parameters_hash) = 32),
        policy_version text NOT NULL,
        requested_by_ref text NOT NULL,
        approved_by_ref text NOT NULL,
        approved_by_role text NOT NULL
            CHECK (approved_by_role IN ('controller','QA','manager')),
        expires_at timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        CHECK (requested_by_ref <> approved_by_ref),
        CHECK (expires_at > created_at),
        CHECK (
            (action_level = 'L3'
                AND action_type IN ('adjustment','quarantine','release')
                AND approved_by_role IN ('controller','QA','manager'))
            OR
            (action_level = 'L4'
                AND action_type IN ('adjustment','freeze','unfreeze')
                AND approved_by_role = 'manager')
        )
    )
    """,
    """
    CREATE INDEX approval_case_idx
        ON triage.approval (run_id, case_id, created_at)
    """,
    """
    CREATE TABLE triage.control_command (
        command_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        approval_id uuid NOT NULL REFERENCES triage.approval(approval_id) ON DELETE RESTRICT,
        idempotency_key text NOT NULL UNIQUE,
        status text NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending','applied','failed','unknown','shadowed')),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE triage.approval_use (
        approval_id uuid PRIMARY KEY REFERENCES triage.approval(approval_id) ON DELETE RESTRICT,
        reserved_at timestamptz NOT NULL,
        consumed_at timestamptz,
        command_id uuid NOT NULL UNIQUE
            REFERENCES triage.control_command(command_id) ON DELETE RESTRICT,
        CHECK (consumed_at IS NULL OR consumed_at >= reserved_at)
    )
    """,
    """
    CREATE FUNCTION triage.reject_approval_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'APPROVAL_IMMUTABLE: approvals cannot be updated or deleted'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER approval_immutable
        BEFORE UPDATE OR DELETE ON triage.approval
        FOR EACH ROW EXECUTE FUNCTION triage.reject_approval_change()
    """,
    """
    CREATE FUNCTION triage.guard_approval_use() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        expiry timestamptz;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'APPROVAL_USE_IMMUTABLE: reservations cannot be deleted'
                USING ERRCODE = 'P0001';
        END IF;

        IF TG_OP = 'UPDATE' THEN
            IF OLD.consumed_at IS NOT NULL THEN
                RAISE EXCEPTION 'APPROVAL_ALREADY_CONSUMED: approval reuse is forbidden'
                    USING ERRCODE = 'P0001';
            END IF;
            IF NEW.approval_id <> OLD.approval_id
               OR NEW.reserved_at <> OLD.reserved_at
               OR NEW.command_id <> OLD.command_id THEN
                RAISE EXCEPTION 'APPROVAL_USE_IMMUTABLE: only consumption may change'
                    USING ERRCODE = 'P0001';
            END IF;
            IF NEW.consumed_at IS NULL THEN
                RAISE EXCEPTION 'APPROVAL_USE_IMMUTABLE: consumption cannot be cleared'
                    USING ERRCODE = 'P0001';
            END IF;
            IF NEW.consumed_at < OLD.reserved_at THEN
                RAISE EXCEPTION 'APPROVAL_USE_IMMUTABLE: consumption precedes reservation'
                    USING ERRCODE = 'P0001';
            END IF;
            RETURN NEW;
        END IF;

        SELECT expires_at INTO expiry
        FROM triage.approval
        WHERE approval_id = NEW.approval_id;

        IF expiry IS NULL THEN
            RAISE EXCEPTION 'APPROVAL_NOT_FOUND: reservation references an unknown approval'
                USING ERRCODE = 'P0001';
        END IF;
        IF NEW.reserved_at >= expiry THEN
            RAISE EXCEPTION 'APPROVAL_EXPIRED: reservations must precede expiry'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER approval_use_guard
        BEFORE INSERT OR UPDATE OR DELETE ON triage.approval_use
        FOR EACH ROW EXECUTE FUNCTION triage.guard_approval_use()
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS triage CASCADE")

"""Phase 5 triage and control: plans, approvals, tasks, outcomes, saga and audit.

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

STATEMENTS = [
    # ---------------------------------------------------------------- case fields
    """
    ALTER TABLE triage."case"
        ADD COLUMN lot_id text,
        ADD COLUMN zone_id text,
        ADD COLUMN window_start timestamptz,
        ADD COLUMN window_end timestamptz,
        ADD COLUMN episode_count integer NOT NULL DEFAULT 1
            CHECK (episode_count >= 1),
        ADD COLUMN closed_at timestamptz,
        ADD COLUMN close_reason text
            CHECK (close_reason IS NULL OR close_reason IN
                ('confirmed','rejected','superseded','expired','cooldown')),
        ADD COLUMN cooldown_until timestamptz,
        ADD COLUMN severity numeric(12,6),
        ADD COLUMN priority numeric(18,6),
        ADD COLUMN last_plan_id uuid,
        ADD COLUMN action text
            CHECK (action IS NULL OR action IN
                ('L1_observe','L2_count','L3_quarantine','L4_freeze')),
        ADD COLUMN execution_mode text
            CHECK (execution_mode IS NULL OR execution_mode IN ('shadow','assisted')),
        ADD COLUMN suppression_reason text,
        ADD COLUMN suppression_expires_at timestamptz,
        ADD COLUMN approval_due_at timestamptz
    """,
    """
    DO $$
    BEGIN
        IF EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'case_run_id_case_key_key'
              AND conrelid = 'triage."case"'::regclass
        ) THEN
            ALTER TABLE triage."case" DROP CONSTRAINT case_run_id_case_key_key;
        END IF;
    END
    $$
    """,
    """
    CREATE UNIQUE INDEX case_active_key_idx
        ON triage."case" (run_id, case_key)
        WHERE status IN ('OPEN','TRIAGED','AWAITING_APPROVAL','ACTIONED')
    """,
    # ---------------------------------------------------------------- plans
    """
    CREATE TABLE triage.plan (
        plan_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        shift_key text NOT NULL,
        shift_start timestamptz NOT NULL,
        shift_end timestamptz NOT NULL,
        revision integer NOT NULL CHECK (revision >= 1),
        previous_plan_id uuid REFERENCES triage.plan(plan_id) ON DELETE RESTRICT,
        policy_version text NOT NULL,
        policy_hash bytea NOT NULL CHECK (octet_length(policy_hash) = 32),
        capacity jsonb NOT NULL,
        created_at timestamptz NOT NULL,
        UNIQUE (run_id, shift_key, revision)
    )
    """,
    """
    CREATE INDEX plan_run_shift_idx
        ON triage.plan (run_id, shift_start, revision)
    """,
    """
    CREATE TABLE triage.plan_item (
        plan_id uuid NOT NULL REFERENCES triage.plan(plan_id) ON DELETE RESTRICT,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        disposition text NOT NULL CHECK (disposition IN ('selected','deferred','suppressed')),
        rank integer NOT NULL CHECK (rank >= 0),
        priority numeric(18,6) NOT NULL CHECK (priority >= 0),
        benefit_cents bigint NOT NULL,
        adjusted_benefit_cents bigint NOT NULL,
        minutes integer NOT NULL CHECK (minutes >= 0),
        action text NOT NULL
            CHECK (action IN ('L1_observe','L2_count','L3_quarantine','L4_freeze')),
        reason text NOT NULL,
        severity numeric(12,6) NOT NULL,
        probability numeric(9,6) NOT NULL CHECK (probability >= 0 AND probability <= 1),
        value_at_risk_cents bigint NOT NULL CHECK (value_at_risk_cents >= 0),
        cost_none_cents bigint NOT NULL,
        cost_action_cents bigint NOT NULL,
        expires_at timestamptz NOT NULL,
        near_tie boolean NOT NULL DEFAULT false,
        capacity_overrun boolean NOT NULL DEFAULT false,
        alternatives jsonb NOT NULL DEFAULT '[]'::jsonb,
        PRIMARY KEY (plan_id, case_id)
    )
    """,
    """
    CREATE INDEX plan_item_case_idx ON triage.plan_item (case_id, plan_id)
    """,
    # ---------------------------------------------------------------- links/outcomes/tasks
    """
    CREATE TABLE triage.case_link (
        link_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        parent_case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        child_case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        relation text NOT NULL CHECK (relation IN ('child','reopen','contradiction','recurrence')),
        created_at timestamptz NOT NULL,
        CHECK (parent_case_id <> child_case_id),
        UNIQUE (parent_case_id, child_case_id, relation)
    )
    """,
    """
    CREATE TABLE triage.case_outcome (
        outcome_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        outcome text NOT NULL
            CHECK (outcome IN ('confirmed','rejected','inconclusive','duplicate','superseded')),
        reason_code text,
        source text NOT NULL CHECK (source IN ('human','sim_operator')),
        approval_id uuid,
        task_id uuid,
        recorded_at timestamptz NOT NULL,
        UNIQUE (case_id)
    )
    """,
    """
    CREATE TABLE triage.action_task (
        task_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        plan_id uuid NOT NULL REFERENCES triage.plan(plan_id) ON DELETE RESTRICT,
        action text NOT NULL
            CHECK (action IN ('L1_observe','L2_count','L3_quarantine','L4_freeze')),
        assigned_role text NOT NULL CHECK (assigned_role IN ('controller','QA','manager')),
        status text NOT NULL DEFAULT 'open'
            CHECK (status IN ('open','claimed','done','cancelled','expired')),
        due_at timestamptz NOT NULL,
        outcome_id uuid,
        version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
        created_at timestamptz NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (plan_id, case_id, action)
    )
    """,
    """
    CREATE TABLE triage.case_decision (
        decision_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        idempotency_key text NOT NULL,
        request_hash bytea NOT NULL CHECK (octet_length(request_hash) = 32),
        decision text NOT NULL CHECK (decision IN ('approve','reject','outcome')),
        approval_id uuid,
        command_id uuid,
        created_at timestamptz NOT NULL,
        UNIQUE (run_id, idempotency_key)
    )
    """,
    """
    CREATE TABLE triage.event_sequence (
        run_id text NOT NULL,
        source_id text NOT NULL,
        last_seq bigint NOT NULL DEFAULT 0 CHECK (last_seq >= 0),
        PRIMARY KEY (run_id, source_id)
    )
    """,
    """
    CREATE TABLE triage.suppression (
        suppression_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_key text NOT NULL,
        case_id uuid REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        alarm_id uuid,
        reason text NOT NULL,
        starts_at timestamptz NOT NULL,
        expires_at timestamptz NOT NULL,
        released_at timestamptz,
        CHECK (expires_at > starts_at)
    )
    """,
    """
    CREATE INDEX suppression_run_time_idx
        ON triage.suppression (run_id, starts_at, expires_at)
    """,
    """
    CREATE TABLE triage.reconciliation (
        reconciliation_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        command_id uuid NOT NULL REFERENCES triage.control_command(command_id)
            ON DELETE RESTRICT,
        reason_code text NOT NULL,
        status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
        resolution_code text,
        opened_at timestamptz NOT NULL,
        resolved_at timestamptz,
        UNIQUE (command_id, reason_code)
    )
    """,
    # ---------------------------------------------------------------- approval/control extensions
    """
    ALTER TABLE triage.approval ADD COLUMN plan_id uuid
        REFERENCES triage.plan(plan_id) ON DELETE RESTRICT
    """,
    """
    ALTER TABLE triage.control_command
        ADD COLUMN case_id uuid REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        ADD COLUMN plan_id uuid REFERENCES triage.plan(plan_id) ON DELETE RESTRICT,
        ADD COLUMN mode text CHECK (mode IS NULL OR mode IN ('shadow','assisted')),
        ADD COLUMN action text
            CHECK (action IS NULL OR action IN
                ('L1_observe','L2_count','L3_quarantine','L4_freeze')),
        ADD COLUMN action_level text CHECK (action_level IS NULL OR action_level IN ('L3','L4')),
        ADD COLUMN action_type text,
        ADD COLUMN target_hash bytea CHECK (target_hash IS NULL OR octet_length(target_hash) = 32),
        ADD COLUMN parameters_hash bytea
            CHECK (parameters_hash IS NULL OR octet_length(parameters_hash) = 32),
        ADD COLUMN payload jsonb NOT NULL DEFAULT '{}'::jsonb,
        ADD COLUMN attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        ADD COLUMN external_ref text,
        ADD COLUMN error_code text,
        ADD COLUMN reserved_at timestamptz,
        ADD COLUMN applied_at timestamptz,
        ADD COLUMN reconciled_at timestamptz
    """,
    """
    CREATE INDEX control_command_pending_idx
        ON triage.control_command (run_id, status, created_at)
        WHERE status IN ('pending','unknown')
    """,
    # ---------------------------------------------------------------- guards
    """
    CREATE OR REPLACE FUNCTION triage.reject_triage_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'TRIAGE_IMMUTABLE: immutable triage records cannot be changed'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER plan_immutable
        BEFORE UPDATE OR DELETE ON triage.plan
        FOR EACH ROW EXECUTE FUNCTION triage.reject_triage_change()
    """,
    """
    CREATE TRIGGER plan_item_immutable
        BEFORE UPDATE OR DELETE ON triage.plan_item
        FOR EACH ROW EXECUTE FUNCTION triage.reject_triage_change()
    """,
    """
    CREATE TRIGGER case_link_immutable
        BEFORE UPDATE OR DELETE ON triage.case_link
        FOR EACH ROW EXECUTE FUNCTION triage.reject_triage_change()
    """,
    """
    CREATE TRIGGER case_outcome_immutable
        BEFORE UPDATE OR DELETE ON triage.case_outcome
        FOR EACH ROW EXECUTE FUNCTION triage.reject_triage_change()
    """,
    """
    CREATE TRIGGER case_decision_immutable
        BEFORE UPDATE OR DELETE ON triage.case_decision
        FOR EACH ROW EXECUTE FUNCTION triage.reject_triage_change()
    """,
    """
    CREATE FUNCTION triage.guard_case_status() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.status = OLD.status THEN
            RETURN NEW;
        END IF;
        IF NOT (
            (OLD.status = 'OPEN' AND NEW.status IN ('TRIAGED','SUPERSEDED'))
            OR (OLD.status = 'TRIAGED' AND NEW.status IN
                ('AWAITING_APPROVAL','ACTIONED','EXPIRED','SUPERSEDED'))
            OR (OLD.status = 'AWAITING_APPROVAL' AND NEW.status IN
                ('ACTIONED','CLOSED_REJECTED','EXPIRED','SUPERSEDED'))
            OR (OLD.status = 'ACTIONED' AND NEW.status IN
                ('CLOSED_CONFIRMED','CLOSED_REJECTED'))
        ) THEN
            RAISE EXCEPTION 'INVALID_CASE_TRANSITION: % -> %', OLD.status, NEW.status
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER case_status_guard
        BEFORE UPDATE ON triage."case"
        FOR EACH ROW EXECUTE FUNCTION triage.guard_case_status()
    """,
    """
    CREATE FUNCTION triage.guard_control_state() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            RETURN NEW;
        END IF;
        IF OLD.status = NEW.status THEN
            RETURN NEW;
        END IF;
        IF OLD.status IN ('applied','failed','shadowed') THEN
            RAISE EXCEPTION 'CONTROL_STATE_TERMINAL: terminal command cannot change state'
                USING ERRCODE = 'P0001';
        END IF;
        IF OLD.status = 'unknown' AND NEW.status NOT IN ('applied','failed') THEN
            RAISE EXCEPTION 'CONTROL_STATE_INVALID: unknown may only reconcile'
                USING ERRCODE = 'P0001';
        END IF;
        IF OLD.status = 'pending' AND NEW.status NOT IN
            ('applied','failed','unknown','shadowed') THEN
            RAISE EXCEPTION 'CONTROL_STATE_INVALID: invalid pending transition'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER control_command_state_guard
        BEFORE UPDATE ON triage.control_command
        FOR EACH ROW EXECUTE FUNCTION triage.guard_control_state()
    """,
    """
    CREATE FUNCTION triage.guard_task_state() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.status = OLD.status THEN
            RETURN NEW;
        END IF;
        IF OLD.status IN ('done','cancelled','expired') THEN
            RAISE EXCEPTION 'TASK_STATE_TERMINAL: terminal task cannot change state'
                USING ERRCODE = 'P0001';
        END IF;
        IF OLD.status = 'open' AND NEW.status NOT IN
            ('claimed','done','cancelled','expired') THEN
            RAISE EXCEPTION 'TASK_STATE_INVALID: invalid open transition'
                USING ERRCODE = 'P0001';
        END IF;
        IF OLD.status = 'claimed' AND NEW.status NOT IN
            ('done','cancelled','expired') THEN
            RAISE EXCEPTION 'TASK_STATE_INVALID: invalid claimed transition'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER action_task_state_guard
        BEFORE UPDATE ON triage.action_task
        FOR EACH ROW EXECUTE FUNCTION triage.guard_task_state()
    """,
    """
    CREATE FUNCTION triage.guard_reconciliation_state() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.status = 'resolved' AND NEW.status <> 'resolved' THEN
            RAISE EXCEPTION 'RECONCILIATION_TERMINAL: resolved reconciliation cannot reopen'
                USING ERRCODE = 'P0001';
        END IF;
        IF NEW.status = 'resolved' AND NEW.resolution_code IS NULL THEN
            RAISE EXCEPTION 'RECONCILIATION_RESOLUTION_REQUIRED: resolution code required'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER reconciliation_state_guard
        BEFORE UPDATE ON triage.reconciliation
        FOR EACH ROW EXECUTE FUNCTION triage.guard_reconciliation_state()
    """,
    # ---------------------------------------------------------------- grants
    """
    GRANT SELECT, INSERT ON triage.plan, triage.plan_item, triage.case_link,
        triage.case_outcome, triage.action_task, triage.case_decision,
        triage.event_sequence, triage.suppression, triage.reconciliation
        TO immune_app
    """,
    "GRANT UPDATE ON triage.action_task, triage.reconciliation TO immune_app",
    "GRANT UPDATE ON triage.event_sequence TO immune_app",
    "GRANT SELECT ON triage.control_command TO immune_readonly",
    "GRANT SELECT ON triage.plan, triage.plan_item, triage.case_link, triage.case_outcome,"
    " triage.action_task, triage.reconciliation TO immune_readonly",
    "GRANT SELECT ON triage.plan, triage.plan_item, triage.case_outcome, triage.action_task,"
    " triage.case_decision, triage.reconciliation, triage.control_command TO immune_eval",
    "GRANT SELECT ON triage.plan, triage.plan_item TO immune_control_writer",
    "GRANT INSERT ON triage.reconciliation TO immune_control_writer",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA triage TO immune_app",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS reconciliation_state_guard ON triage.reconciliation;
        DROP TRIGGER IF EXISTS action_task_state_guard ON triage.action_task;
        DROP TRIGGER IF EXISTS control_command_state_guard ON triage.control_command;
        DROP TRIGGER IF EXISTS case_status_guard ON triage."case";
        DROP FUNCTION IF EXISTS triage.guard_reconciliation_state();
        DROP FUNCTION IF EXISTS triage.guard_task_state();
        DROP FUNCTION IF EXISTS triage.guard_control_state();
        DROP FUNCTION IF EXISTS triage.guard_case_status();
        DROP TRIGGER IF EXISTS case_decision_immutable ON triage.case_decision;
        DROP TRIGGER IF EXISTS case_outcome_immutable ON triage.case_outcome;
        DROP TRIGGER IF EXISTS case_link_immutable ON triage.case_link;
        DROP TRIGGER IF EXISTS plan_item_immutable ON triage.plan_item;
        DROP TRIGGER IF EXISTS plan_immutable ON triage.plan;
        DROP FUNCTION IF EXISTS triage.reject_triage_change();
        ALTER TABLE triage.control_command
            DROP COLUMN IF EXISTS reconciled_at,
            DROP COLUMN IF EXISTS applied_at,
            DROP COLUMN IF EXISTS reserved_at,
            DROP COLUMN IF EXISTS error_code,
            DROP COLUMN IF EXISTS external_ref,
            DROP COLUMN IF EXISTS attempts,
            DROP COLUMN IF EXISTS payload,
            DROP COLUMN IF EXISTS parameters_hash,
            DROP COLUMN IF EXISTS target_hash,
            DROP COLUMN IF EXISTS action_type,
            DROP COLUMN IF EXISTS action_level,
            DROP COLUMN IF EXISTS action,
            DROP COLUMN IF EXISTS mode,
            DROP COLUMN IF EXISTS plan_id,
            DROP COLUMN IF EXISTS case_id;
        ALTER TABLE triage.approval DROP COLUMN IF EXISTS plan_id;
        DROP TABLE IF EXISTS triage.reconciliation;
        DROP TABLE IF EXISTS triage.suppression;
        DROP TABLE IF EXISTS triage.event_sequence;
        DROP TABLE IF EXISTS triage.case_decision;
        DROP TABLE IF EXISTS triage.action_task;
        DROP TABLE IF EXISTS triage.case_outcome;
        DROP TABLE IF EXISTS triage.case_link;
        DROP TABLE IF EXISTS triage.plan_item;
        DROP TABLE IF EXISTS triage.plan;
        DROP INDEX IF EXISTS triage.case_active_key_idx;
        ALTER TABLE triage."case"
            ADD CONSTRAINT case_run_id_case_key_key UNIQUE (run_id, case_key);
        ALTER TABLE triage."case"
            DROP COLUMN IF EXISTS approval_due_at,
            DROP COLUMN IF EXISTS suppression_expires_at,
            DROP COLUMN IF EXISTS suppression_reason,
            DROP COLUMN IF EXISTS execution_mode,
            DROP COLUMN IF EXISTS action,
            DROP COLUMN IF EXISTS last_plan_id,
            DROP COLUMN IF EXISTS priority,
            DROP COLUMN IF EXISTS severity,
            DROP COLUMN IF EXISTS cooldown_until,
            DROP COLUMN IF EXISTS close_reason,
            DROP COLUMN IF EXISTS closed_at,
            DROP COLUMN IF EXISTS episode_count,
            DROP COLUMN IF EXISTS window_end,
            DROP COLUMN IF EXISTS window_start,
            DROP COLUMN IF EXISTS zone_id,
            DROP COLUMN IF EXISTS lot_id;
        """
    )

"""audit module: append-only, hash-chained audit log and approver identity isolation.

The chain is enforced on insert: ``prev_hash`` must match the previous entry (genesis is 32
zero bytes) and ``entry_hash`` must equal SHA-256 of ``prev_hash || payload``. Updates and
deletes are rejected. ``verify_chain(run_id)`` recomputes the whole run.

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE EXTENSION IF NOT EXISTS pgcrypto",
    "CREATE SCHEMA IF NOT EXISTS audit",
    """
    CREATE TABLE audit.audit_log (
        audit_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        seq bigint NOT NULL CHECK (seq >= 1),
        occurred_at timestamptz NOT NULL,
        event_type text NOT NULL,
        actor_role text NOT NULL,
        payload bytea NOT NULL,
        prev_hash bytea NOT NULL CHECK (octet_length(prev_hash) = 32),
        entry_hash bytea NOT NULL CHECK (octet_length(entry_hash) = 32),
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (run_id, seq)
    )
    """,
    """
    CREATE INDEX audit_log_run_seq_idx ON audit.audit_log (run_id, seq)
    """,
    """
    CREATE FUNCTION audit.enforce_chain() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        expected_prev bytea;
    BEGIN
        IF NEW.seq = 1 THEN
            expected_prev := decode(repeat('00', 32), 'hex');
        ELSE
            SELECT entry_hash INTO expected_prev
            FROM audit.audit_log
            WHERE run_id = NEW.run_id AND seq = NEW.seq - 1;
            IF expected_prev IS NULL THEN
                RAISE EXCEPTION 'AUDIT_CHAIN_GAP: previous entry is missing'
                    USING ERRCODE = 'P0001';
            END IF;
        END IF;
        IF NEW.prev_hash <> expected_prev THEN
            RAISE EXCEPTION 'AUDIT_CHAIN_BROKEN: prev_hash does not match the chain'
                USING ERRCODE = 'P0001';
        END IF;
        IF NEW.entry_hash <> digest(NEW.prev_hash || NEW.payload, 'sha256') THEN
            RAISE EXCEPTION 'AUDIT_HASH_MISMATCH: entry_hash is not canonical'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER audit_chain
        BEFORE INSERT ON audit.audit_log
        FOR EACH ROW EXECUTE FUNCTION audit.enforce_chain()
    """,
    """
    CREATE FUNCTION audit.reject_audit_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'AUDIT_APPEND_ONLY: audit rows cannot be updated or deleted'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER audit_append_only
        BEFORE UPDATE OR DELETE ON audit.audit_log
        FOR EACH ROW EXECUTE FUNCTION audit.reject_audit_change()
    """,
    """
    CREATE FUNCTION audit.verify_chain(p_run_id text) RETURNS boolean
    LANGUAGE plpgsql STABLE AS $$
    DECLARE
        entry record;
        expected_prev bytea := decode(repeat('00', 32), 'hex');
        expected_seq bigint := 1;
        recalculated bytea;
    BEGIN
        FOR entry IN
            SELECT * FROM audit.audit_log WHERE run_id = p_run_id ORDER BY seq
        LOOP
            IF entry.seq <> expected_seq THEN
                RETURN false;
            END IF;
            IF entry.prev_hash <> expected_prev THEN
                RETURN false;
            END IF;
            recalculated := digest(entry.prev_hash || entry.payload, 'sha256');
            IF entry.entry_hash <> recalculated THEN
                RETURN false;
            END IF;
            expected_prev := entry.entry_hash;
            expected_seq := expected_seq + 1;
        END LOOP;
        RETURN true;
    END;
    $$
    """,
    """
    CREATE TABLE audit.approval_identity (
        approval_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        identity_ref text NOT NULL,
        role text NOT NULL CHECK (role IN ('controller','QA','manager')),
        access_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS audit CASCADE")

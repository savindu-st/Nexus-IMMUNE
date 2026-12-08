"""Phase 6 learning: labels, fitness, memory, checkpoints, family state and audits.

Revision ID: 0017
Revises: 0016
"""

from __future__ import annotations

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

TABLES = (
    "learning.fitness",
    "learning.credit",
    "learning.signature_memory",
    "learning.calibration_stats",
    "learning.audit_sample",
    "learning.audit_label",
    "learning.checkpoint",
    "learning.candidate",
    "learning.family_state",
    "learning.retirement",
)

STATEMENTS = [
    # ---------------------------------------------------------------- fitness
    """
    CREATE TABLE learning.fitness (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        family text NOT NULL,
        artifact_id text NOT NULL,
        tp bigint NOT NULL DEFAULT 0 CHECK (tp >= 0),
        fp bigint NOT NULL DEFAULT 0 CHECK (fp >= 0),
        excluded_inconclusive bigint NOT NULL DEFAULT 0 CHECK (excluded_inconclusive >= 0),
        excluded_duplicate bigint NOT NULL DEFAULT 0 CHECK (excluded_duplicate >= 0),
        excluded_superseded bigint NOT NULL DEFAULT 0 CHECK (excluded_superseded >= 0),
        value_tp_cents bigint NOT NULL DEFAULT 0 CHECK (value_tp_cents >= 0),
        value_fp_cents bigint NOT NULL DEFAULT 0 CHECK (value_fp_cents >= 0),
        last_label_at timestamptz,
        version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
        PRIMARY KEY (run_id, family, artifact_id)
    )
    """,
    # ---------------------------------------------------------------- credit
    """
    CREATE TABLE learning.credit (
        credit_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        case_id uuid NOT NULL REFERENCES triage."case"(case_id) ON DELETE RESTRICT,
        outcome_id uuid NOT NULL REFERENCES triage.case_outcome(outcome_id) ON DELETE RESTRICT,
        family text NOT NULL,
        artifact_id text NOT NULL,
        role text NOT NULL CHECK (role IN ('highest_pi','contributor')),
        probability numeric(9,6) NOT NULL CHECK (probability >= 0 AND probability <= 1),
        score numeric(18,6),
        outcome text NOT NULL CHECK (outcome IN
            ('confirmed','rejected','inconclusive','duplicate','superseded')),
        credit_kind text NOT NULL CHECK (credit_kind IN ('tp','fp','excluded')),
        weight numeric(9,6) NOT NULL CHECK (weight >= 0 AND weight <= 1),
        attribution_rule text NOT NULL,
        recorded_at timestamptz NOT NULL,
        value_at_risk_cents bigint NOT NULL DEFAULT 0 CHECK (value_at_risk_cents >= 0),
        false_positive_cents bigint NOT NULL DEFAULT 0 CHECK (false_positive_cents >= 0),
        UNIQUE (outcome_id, family, artifact_id, role)
    )
    """,
    """
    CREATE INDEX credit_run_time_idx ON learning.credit (run_id, recorded_at, credit_id)
    """,
    # ---------------------------------------------------------------- memory
    """
    CREATE TABLE learning.signature_memory (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        archetype_family text NOT NULL,
        sku_family text NOT NULL,
        zone_key text NOT NULL,
        shift_type text NOT NULL,
        detector_family text NOT NULL,
        hit_count bigint NOT NULL DEFAULT 0 CHECK (hit_count >= 0),
        last_outcome text CHECK (last_outcome IS NULL OR last_outcome IN
            ('confirmed','rejected','inconclusive','duplicate','superseded')),
        last_outcome_at timestamptz,
        last_outcome_id uuid,
        last_case_id uuid,
        prefill_action text,
        prefill_level text,
        severity_uplift numeric(9,6) NOT NULL DEFAULT 0
            CHECK (severity_uplift >= 0 AND severity_uplift <= 1),
        version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
        PRIMARY KEY (run_id, archetype_family, sku_family, zone_key, shift_type,
                     detector_family)
    )
    """,
    # ---------------------------------------------------------------- calibration
    """
    CREATE TABLE learning.calibration_stats (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        family text NOT NULL,
        artifact_id text NOT NULL,
        bin_index integer NOT NULL CHECK (bin_index >= 0 AND bin_index < 100),
        lower numeric(9,6) NOT NULL CHECK (lower >= 0 AND lower <= 1),
        upper numeric(9,6) NOT NULL CHECK (upper >= 0 AND upper <= 1),
        positives bigint NOT NULL DEFAULT 0 CHECK (positives >= 0),
        negatives bigint NOT NULL DEFAULT 0 CHECK (negatives >= 0),
        version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
        PRIMARY KEY (run_id, family, artifact_id, bin_index),
        CHECK (lower < upper)
    )
    """,
    # ---------------------------------------------------------------- audits
    """
    CREATE TABLE learning.audit_sample (
        sample_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        shift_key text NOT NULL,
        stratum text NOT NULL,
        value_bucket text NOT NULL,
        zone_risk text NOT NULL,
        confidence_bucket text NOT NULL,
        archetype_family text NOT NULL,
        gtin text NOT NULL,
        location_key text NOT NULL,
        zone_key text NOT NULL,
        selection_probability numeric(9,6) NOT NULL
            CHECK (selection_probability > 0 AND selection_probability <= 1),
        selected_at timestamptz NOT NULL,
        due_at timestamptz NOT NULL,
        status text NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending','completed','censored')),
        owner_role text NOT NULL,
        label_id uuid,
        frame_size bigint NOT NULL DEFAULT 1 CHECK (frame_size >= 1),
        UNIQUE (run_id, shift_key, gtin, location_key)
    )
    """,
    """
    CREATE INDEX audit_sample_status_idx
        ON learning.audit_sample (run_id, shift_key, status, due_at)
    """,
    """
    CREATE TABLE learning.audit_label (
        label_id uuid PRIMARY KEY,
        sample_id uuid NOT NULL UNIQUE
            REFERENCES learning.audit_sample(sample_id) ON DELETE RESTRICT,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        outcome text NOT NULL CHECK (outcome IN ('confirmed','rejected','inconclusive')),
        source text NOT NULL CHECK (source IN ('human','sim_operator')),
        stratum text NOT NULL,
        value_bucket text NOT NULL,
        zone_risk text NOT NULL,
        confidence_bucket text NOT NULL,
        archetype_family text NOT NULL,
        selection_probability numeric(9,6) NOT NULL
            CHECK (selection_probability > 0 AND selection_probability <= 1),
        recorded_at timestamptz NOT NULL
    )
    """,
    # ---------------------------------------------------------------- checkpoints
    """
    CREATE TABLE learning.checkpoint (
        checkpoint_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        simulated_day date NOT NULL,
        status text NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending','completed','skipped','failed')),
        window_start timestamptz NOT NULL,
        window_end timestamptz NOT NULL,
        seed bigint NOT NULL,
        config_hash bytea NOT NULL CHECK (octet_length(config_hash) = 32),
        policy_version text NOT NULL,
        candidates_evaluated integer NOT NULL DEFAULT 0
            CHECK (candidates_evaluated >= 0),
        summary jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        completed_at timestamptz,
        failure_reason text,
        UNIQUE (run_id, simulated_day),
        CHECK (window_end > window_start)
    )
    """,
    """
    CREATE TABLE learning.candidate (
        candidate_id uuid PRIMARY KEY,
        checkpoint_id uuid NOT NULL
            REFERENCES learning.checkpoint(checkpoint_id) ON DELETE RESTRICT,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        family text NOT NULL,
        base_artifact_id text NOT NULL,
        candidate_artifact_id text NOT NULL,
        mutation jsonb NOT NULL,
        seed bigint NOT NULL,
        support bigint NOT NULL CHECK (support >= 0),
        fitness numeric(9,6) NOT NULL CHECK (fitness >= 0 AND fitness <= 1),
        cost_fitness numeric(9,6) NOT NULL CHECK (cost_fitness >= 0 AND cost_fitness <= 1),
        false_positive_rate numeric(9,6) NOT NULL
            CHECK (false_positive_rate >= 0 AND false_positive_rate <= 1),
        compute_seconds numeric(18,6) NOT NULL CHECK (compute_seconds >= 0),
        decision text NOT NULL CHECK (decision IN ('promoted','rejected','skipped')),
        reason_code text NOT NULL CHECK (reason_code IN
            ('passed','low_support','fitness_margin','false_positive_budget','compute_cap',
             'no_active_artifact','family_retired','disabled')),
        UNIQUE (checkpoint_id, family, candidate_artifact_id)
    )
    """,
    # ---------------------------------------------------------------- family state
    """
    CREATE TABLE learning.family_state (
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        family text NOT NULL,
        state text NOT NULL DEFAULT 'active' CHECK (state IN ('active','retired')),
        active_artifact_id text,
        precision numeric(9,6) CHECK (precision IS NULL OR (precision >= 0 AND precision <= 1)),
        evaluations bigint NOT NULL DEFAULT 0 CHECK (evaluations >= 0),
        reason text CHECK (reason IS NULL OR reason ~ '^[a-z][a-z0-9_]{0,63}$'),
        updated_at timestamptz,
        version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
        PRIMARY KEY (run_id, family)
    )
    """,
    """
    CREATE TABLE learning.retirement (
        retirement_id uuid PRIMARY KEY,
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        family text NOT NULL,
        action text NOT NULL CHECK (action IN ('retire','reinstate')),
        reason text NOT NULL CHECK (reason ~ '^[a-z][a-z0-9_]{0,63}$'),
        actor_role text NOT NULL,
        created_at timestamptz NOT NULL
    )
    """,
    # ---------------------------------------------------------------- promotion reasons
    """
    ALTER TABLE twin.detector_promotion
        DROP CONSTRAINT IF EXISTS detector_promotion_reason_code_check
    """,
    """
    ALTER TABLE twin.detector_promotion
        ADD CONSTRAINT detector_promotion_reason_code_check CHECK (reason_code IN (
            'tournament_selection','rollback','manual_review','bootstrap',
            'learning_checkpoint','retirement'
        ))
    """,
    # ---------------------------------------------------------------- guards
    """
    CREATE OR REPLACE FUNCTION learning.reject_learning_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'LEARNING_IMMUTABLE: immutable learning records cannot be changed'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER credit_immutable
        BEFORE UPDATE OR DELETE ON learning.credit
        FOR EACH ROW EXECUTE FUNCTION learning.reject_learning_change()
    """,
    """
    CREATE TRIGGER audit_label_immutable
        BEFORE UPDATE OR DELETE ON learning.audit_label
        FOR EACH ROW EXECUTE FUNCTION learning.reject_learning_change()
    """,
    """
    CREATE TRIGGER candidate_immutable
        BEFORE UPDATE OR DELETE ON learning.candidate
        FOR EACH ROW EXECUTE FUNCTION learning.reject_learning_change()
    """,
    """
    CREATE TRIGGER retirement_immutable
        BEFORE UPDATE OR DELETE ON learning.retirement
        FOR EACH ROW EXECUTE FUNCTION learning.reject_learning_change()
    """,
    """
    CREATE OR REPLACE FUNCTION learning.guard_learning_version() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            RETURN NEW;
        END IF;
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'LEARNING_VERSION: mutable learning aggregates cannot be deleted'
                USING ERRCODE = 'P0001';
        END IF;
        IF NEW.version <> OLD.version + 1 THEN
            RAISE EXCEPTION 'LEARNING_VERSION: version must increment by one'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER fitness_version_guard
        BEFORE INSERT OR UPDATE OR DELETE ON learning.fitness
        FOR EACH ROW EXECUTE FUNCTION learning.guard_learning_version()
    """,
    """
    CREATE TRIGGER signature_memory_version_guard
        BEFORE INSERT OR UPDATE OR DELETE ON learning.signature_memory
        FOR EACH ROW EXECUTE FUNCTION learning.guard_learning_version()
    """,
    """
    CREATE TRIGGER calibration_stats_version_guard
        BEFORE INSERT OR UPDATE OR DELETE ON learning.calibration_stats
        FOR EACH ROW EXECUTE FUNCTION learning.guard_learning_version()
    """,
    """
    CREATE TRIGGER family_state_version_guard
        BEFORE INSERT OR UPDATE OR DELETE ON learning.family_state
        FOR EACH ROW EXECUTE FUNCTION learning.guard_learning_version()
    """,
    """
    CREATE OR REPLACE FUNCTION learning.guard_audit_sample() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'AUDIT_SAMPLE_IMMUTABLE: audit samples cannot be deleted'
                USING ERRCODE = 'P0001';
        END IF;
        IF NEW.sample_id <> OLD.sample_id
           OR NEW.run_id <> OLD.run_id
           OR NEW.shift_key <> OLD.shift_key
           OR NEW.stratum <> OLD.stratum
           OR NEW.value_bucket <> OLD.value_bucket
           OR NEW.zone_risk <> OLD.zone_risk
           OR NEW.confidence_bucket <> OLD.confidence_bucket
           OR NEW.archetype_family <> OLD.archetype_family
           OR NEW.gtin <> OLD.gtin
           OR NEW.location_key <> OLD.location_key
           OR NEW.zone_key <> OLD.zone_key
           OR NEW.selection_probability <> OLD.selection_probability
           OR NEW.selected_at <> OLD.selected_at
           OR NEW.due_at <> OLD.due_at
           OR NEW.owner_role <> OLD.owner_role
           OR NEW.frame_size <> OLD.frame_size THEN
            RAISE EXCEPTION 'AUDIT_SAMPLE_IMMUTABLE: only status and label link may change'
                USING ERRCODE = 'P0001';
        END IF;
        IF OLD.status IN ('completed','censored') AND NEW.status <> OLD.status THEN
            RAISE EXCEPTION 'AUDIT_SAMPLE_TERMINAL: terminal audit samples cannot change'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER audit_sample_guard
        BEFORE UPDATE OR DELETE ON learning.audit_sample
        FOR EACH ROW EXECUTE FUNCTION learning.guard_audit_sample()
    """,
    """
    CREATE OR REPLACE FUNCTION learning.guard_checkpoint() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'CHECKPOINT_IMMUTABLE: checkpoints cannot be deleted'
                USING ERRCODE = 'P0001';
        END IF;
        IF NEW.checkpoint_id <> OLD.checkpoint_id
           OR NEW.run_id <> OLD.run_id
           OR NEW.simulated_day <> OLD.simulated_day
           OR NEW.window_start <> OLD.window_start
           OR NEW.window_end <> OLD.window_end
           OR NEW.seed <> OLD.seed
           OR NEW.config_hash <> OLD.config_hash
           OR NEW.policy_version <> OLD.policy_version
           OR NEW.created_at <> OLD.created_at THEN
            RAISE EXCEPTION 'CHECKPOINT_IMMUTABLE: only terminal fields may change'
                USING ERRCODE = 'P0001';
        END IF;
        IF OLD.status <> 'pending' AND NEW.status <> OLD.status THEN
            RAISE EXCEPTION 'CHECKPOINT_TERMINAL: terminal checkpoints cannot change status'
                USING ERRCODE = 'P0001';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER checkpoint_guard
        BEFORE UPDATE OR DELETE ON learning.checkpoint
        FOR EACH ROW EXECUTE FUNCTION learning.guard_checkpoint()
    """,
    # ---------------------------------------------------------------- grants
    "GRANT USAGE ON SCHEMA learning TO immune_app, immune_readonly, immune_eval",
    """
    GRANT SELECT, INSERT ON learning.fitness, learning.credit,
        learning.signature_memory, learning.calibration_stats, learning.audit_sample,
        learning.audit_label, learning.checkpoint, learning.candidate,
        learning.family_state, learning.retirement TO immune_app
    """,
    """
    GRANT UPDATE ON learning.fitness, learning.signature_memory,
        learning.calibration_stats, learning.audit_sample, learning.checkpoint,
        learning.family_state TO immune_app
    """,
    """
    GRANT SELECT ON learning.fitness, learning.credit, learning.signature_memory,
        learning.calibration_stats, learning.audit_sample, learning.audit_label,
        learning.checkpoint, learning.candidate, learning.family_state,
        learning.retirement TO immune_readonly
    """,
    """
    GRANT SELECT ON learning.fitness, learning.credit, learning.signature_memory,
        learning.calibration_stats, learning.audit_sample, learning.audit_label,
        learning.checkpoint, learning.candidate, learning.family_state,
        learning.retirement TO immune_eval
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS checkpoint_guard ON learning.checkpoint;
        DROP TRIGGER IF EXISTS audit_sample_guard ON learning.audit_sample;
        DROP TRIGGER IF EXISTS family_state_version_guard ON learning.family_state;
        DROP TRIGGER IF EXISTS calibration_stats_version_guard ON learning.calibration_stats;
        DROP TRIGGER IF EXISTS signature_memory_version_guard ON learning.signature_memory;
        DROP TRIGGER IF EXISTS fitness_version_guard ON learning.fitness;
        DROP TRIGGER IF EXISTS retirement_immutable ON learning.retirement;
        DROP TRIGGER IF EXISTS candidate_immutable ON learning.candidate;
        DROP TRIGGER IF EXISTS audit_label_immutable ON learning.audit_label;
        DROP TRIGGER IF EXISTS credit_immutable ON learning.credit;
        DROP FUNCTION IF EXISTS learning.guard_checkpoint();
        DROP FUNCTION IF EXISTS learning.guard_audit_sample();
        DROP FUNCTION IF EXISTS learning.guard_learning_version();
        DROP FUNCTION IF EXISTS learning.reject_learning_change();
        DROP TABLE IF EXISTS learning.retirement;
        DROP TABLE IF EXISTS learning.family_state;
        DROP TABLE IF EXISTS learning.candidate;
        DROP TABLE IF EXISTS learning.checkpoint;
        DROP TABLE IF EXISTS learning.audit_label;
        DROP TABLE IF EXISTS learning.audit_sample;
        DROP TABLE IF EXISTS learning.calibration_stats;
        DROP TABLE IF EXISTS learning.signature_memory;
        DROP TABLE IF EXISTS learning.credit;
        DROP TABLE IF EXISTS learning.fitness;
        """
    )
    op.execute(
        """
        ALTER TABLE twin.detector_promotion
            DROP CONSTRAINT IF EXISTS detector_promotion_reason_code_check
        """
    )
    op.execute(
        """
        ALTER TABLE twin.detector_promotion
            ADD CONSTRAINT detector_promotion_reason_code_check CHECK (reason_code IN (
                'tournament_selection','rollback','manual_review','bootstrap'
            )) NOT VALID
        """
    )

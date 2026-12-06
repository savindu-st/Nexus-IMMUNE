"""Phase 4 detection persistence (D4.10, EVID4, REG1–REG5).

Immutable baseline profiles, content-addressed detector artifacts, an active-pointer
registry, append-only promotion/rollback history, calibration summaries and immutable
alarms. No foreign key crosses into ``sim_truth``: artifact IDs are opaque content hashes.
The registry row is the only mutable pointer.

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

STATEMENTS = [
    """
    CREATE TABLE twin.baseline_profile (
        profile_id text PRIMARY KEY CHECK (length(profile_id) = 64),
        run_id text NOT NULL REFERENCES ingestion.run(run_id) ON DELETE RESTRICT,
        family text NOT NULL,
        version text NOT NULL,
        feature_schema_hash text NOT NULL CHECK (length(feature_schema_hash) = 64),
        training_manifest_hash text NOT NULL CHECK (length(training_manifest_hash) = 64),
        training_split text NOT NULL,
        params jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX baseline_profile_run_idx
        ON twin.baseline_profile (run_id, family, created_at)
    """,
    """
    CREATE TABLE twin.detector_artifact (
        artifact_id text PRIMARY KEY CHECK (length(artifact_id) = 64),
        family text NOT NULL CHECK (family IN (
            'baseline','innate','residual_z','poisson_residual','isolation_forest',
            'mcd','lof','dwell_sequence','v_detector'
        )),
        version text NOT NULL,
        scope text NOT NULL DEFAULT 'run',
        feature_schema_version text NOT NULL,
        training_manifest_hash text NOT NULL CHECK (length(training_manifest_hash) = 64),
        training_split text NOT NULL,
        code_version text NOT NULL,
        dependency_lock_hash text NOT NULL CHECK (length(dependency_lock_hash) = 64),
        manifest_json jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX detector_artifact_family_idx
        ON twin.detector_artifact (family, scope, created_at)
    """,
    """
    CREATE TABLE twin.detector_registry (
        family text NOT NULL,
        scope text NOT NULL DEFAULT 'run',
        artifact_id text NOT NULL REFERENCES twin.detector_artifact(artifact_id)
            ON DELETE RESTRICT,
        version text NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (family, scope)
    )
    """,
    """
    CREATE TABLE twin.detector_promotion (
        promotion_id uuid PRIMARY KEY,
        family text NOT NULL,
        scope text NOT NULL DEFAULT 'run',
        from_artifact_id text,
        to_artifact_id text NOT NULL,
        reason_code text NOT NULL CHECK (reason_code IN (
            'tournament_selection','rollback','manual_review','bootstrap'
        )),
        actor_role text NOT NULL CHECK (actor_role IN (
            'system','detection_engineer','admin','evaluation'
        )),
        promoted_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX detector_promotion_family_idx
        ON twin.detector_promotion (family, scope, promoted_at, promotion_id)
    """,
    """
    CREATE TABLE twin.calibration (
        calibration_id text PRIMARY KEY CHECK (length(calibration_id) = 64),
        family text NOT NULL,
        artifact_id text NOT NULL,
        split text NOT NULL,
        method text NOT NULL CHECK (method IN ('platt','isotonic','none')),
        positives bigint NOT NULL CHECK (positives >= 0),
        negatives bigint NOT NULL CHECK (negatives >= 0),
        intercept numeric(18,6) NOT NULL,
        slope numeric(18,6) NOT NULL,
        brier numeric(18,6) NOT NULL CHECK (brier >= 0 AND brier <= 1),
        ece numeric(18,6) NOT NULL CHECK (ece >= 0 AND ece <= 1),
        bins jsonb NOT NULL,
        params jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        CHECK (positives + negatives > 0)
    )
    """,
    """
    CREATE TABLE triage.alarm (
        alarm_id uuid PRIMARY KEY,
        run_id text NOT NULL,
        family text NOT NULL CHECK (family IN (
            'innate','residual_z','poisson_residual','isolation_forest',
            'mcd','lof','dwell_sequence','v_detector'
        )),
        archetype_family text NOT NULL CHECK (archetype_family IN (
            'phantom_receipt','wrong_location','sku_substitution','negative_available',
            'duplicate_serial','cold_chain','expiry_drift','recurring_shrink',
            'quantity_mismatch','missing_scan','data_gap'
        )),
        gtin text NOT NULL,
        location_key text NOT NULL,
        zone_key text,
        lot_id text,
        score numeric(18,6) NOT NULL,
        calibrated_probability numeric(9,6) NOT NULL
            CHECK (calibrated_probability >= 0 AND calibrated_probability <= 1),
        artifact_id text NOT NULL,
        feature_window_ids uuid[] NOT NULL DEFAULT '{}'::uuid[],
        feature_versions bigint[] NOT NULL DEFAULT '{}'::bigint[],
        feature_schema_version text NOT NULL,
        state_revision bigint NOT NULL CHECK (state_revision >= 0),
        state_hash text NOT NULL CHECK (length(state_hash) = 64),
        raised_at timestamptz NOT NULL,
        provisional boolean NOT NULL DEFAULT true,
        opens_case boolean NOT NULL DEFAULT true,
        evidence_json jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        CHECK (array_length(feature_window_ids, 1) IS NULL
            OR array_length(feature_window_ids, 1) = array_length(feature_versions, 1))
    )
    """,
    """
    CREATE INDEX alarm_run_time_idx
        ON triage.alarm (run_id, raised_at, alarm_id)
    """,
    """
    CREATE INDEX alarm_family_time_idx
        ON triage.alarm (family, raised_at)
    """,
    """
    CREATE FUNCTION twin.reject_detection_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'DETECTION_IMMUTABLE: detector records cannot be updated or deleted'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER baseline_profile_immutable
        BEFORE UPDATE OR DELETE ON twin.baseline_profile
        FOR EACH ROW EXECUTE FUNCTION twin.reject_detection_change()
    """,
    """
    CREATE TRIGGER detector_artifact_immutable
        BEFORE UPDATE OR DELETE ON twin.detector_artifact
        FOR EACH ROW EXECUTE FUNCTION twin.reject_detection_change()
    """,
    """
    CREATE TRIGGER calibration_immutable
        BEFORE UPDATE OR DELETE ON twin.calibration
        FOR EACH ROW EXECUTE FUNCTION twin.reject_detection_change()
    """,
    """
    CREATE TRIGGER detector_promotion_immutable
        BEFORE UPDATE OR DELETE ON twin.detector_promotion
        FOR EACH ROW EXECUTE FUNCTION twin.reject_detection_change()
    """,
    """
    CREATE FUNCTION triage.reject_alarm_change() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'ALARM_IMMUTABLE: alarms cannot be updated or deleted'
            USING ERRCODE = 'P0001';
    END;
    $$
    """,
    """
    CREATE TRIGGER alarm_immutable
        BEFORE UPDATE OR DELETE ON triage.alarm
        FOR EACH ROW EXECUTE FUNCTION triage.reject_alarm_change()
    """,
    """
    CREATE FUNCTION twin.guard_detector_registry() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'REGISTRY_IMMUTABLE: registry rows cannot be deleted'
                USING ERRCODE = 'P0001';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.family <> OLD.family OR NEW.scope <> OLD.scope THEN
                RAISE EXCEPTION 'REGISTRY_IMMUTABLE: only the active pointer may change'
                    USING ERRCODE = 'P0001';
            END IF;
            IF NEW.artifact_id = OLD.artifact_id AND NEW.version = OLD.version THEN
                RAISE EXCEPTION 'REGISTRY_IMMUTABLE: no-op registry update'
                    USING ERRCODE = 'P0001';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER detector_registry_guard
        BEFORE UPDATE OR DELETE ON twin.detector_registry
        FOR EACH ROW EXECUTE FUNCTION twin.guard_detector_registry()
    """,
    # Least privilege. Engine roles never receive DELETE on detector tables.
    """
    GRANT SELECT, INSERT, UPDATE ON
        twin.detector_registry
        TO immune_app
    """,
    """
    GRANT SELECT, INSERT ON
        twin.baseline_profile, twin.detector_artifact, twin.calibration,
        twin.detector_promotion
        TO immune_app
    """,
    """
    GRANT SELECT, INSERT ON triage.alarm TO immune_app
    """,
    """
    GRANT SELECT ON
        twin.detector_registry, twin.calibration, twin.detector_artifact,
        twin.baseline_profile, triage.alarm
        TO immune_readonly, immune_eval
    """,
    """
    REVOKE ALL ON
        twin.baseline_profile, twin.detector_artifact, twin.detector_registry,
        twin.detector_promotion, twin.calibration, triage.alarm
        FROM immune_simulator, immune_control_writer, immune_audit
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS detector_registry_guard ON twin.detector_registry")
    op.execute("DROP FUNCTION IF EXISTS twin.guard_detector_registry()")
    op.execute("DROP TRIGGER IF EXISTS alarm_immutable ON triage.alarm")
    op.execute("DROP FUNCTION IF EXISTS triage.reject_alarm_change()")
    op.execute("DROP TRIGGER IF EXISTS detector_promotion_immutable ON twin.detector_promotion")
    op.execute("DROP TRIGGER IF EXISTS calibration_immutable ON twin.calibration")
    op.execute("DROP TRIGGER IF EXISTS detector_artifact_immutable ON twin.detector_artifact")
    op.execute("DROP TRIGGER IF EXISTS baseline_profile_immutable ON twin.baseline_profile")
    op.execute("DROP FUNCTION IF EXISTS twin.reject_detection_change()")
    op.execute("DROP TABLE IF EXISTS triage.alarm")
    op.execute("DROP TABLE IF EXISTS twin.calibration")
    op.execute("DROP TABLE IF EXISTS twin.detector_promotion")
    op.execute("DROP TABLE IF EXISTS twin.detector_registry")
    op.execute("DROP TABLE IF EXISTS twin.detector_artifact")
    op.execute("DROP TABLE IF EXISTS twin.baseline_profile")

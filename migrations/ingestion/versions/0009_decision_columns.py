"""ingestion module: decision-event columns.

Decision events (`approval`, `rejection`, `outcome`) are appended to the same log and carry
case/action references and enumerated reasons. They are not stock bindings, so the decision
approval reference is a separate column from the control-only ``approval_id``. The original
control binding check remains strict.

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

STATEMENTS = [
    "ALTER TABLE ingestion.event_log ADD COLUMN case_id uuid",
    "ALTER TABLE ingestion.event_log ADD COLUMN decision_approval_id uuid",
    """
    ALTER TABLE ingestion.event_log
        ADD COLUMN action_level text
            CHECK (action_level IS NULL OR action_level IN ('L3','L4'))
    """,
    """
    ALTER TABLE ingestion.event_log
        ADD COLUMN action_type text
            CHECK (action_type IS NULL OR action_type IN (
                'adjustment','quarantine','release','freeze','unfreeze'
            ))
    """,
    "ALTER TABLE ingestion.event_log ADD COLUMN policy_version text",
    """
    ALTER TABLE ingestion.event_log
        ADD COLUMN reason_code text
            CHECK (reason_code IS NULL OR reason_code IN (
                'insufficient_evidence','capacity','safety','expired','duplicate','policy',
                'count_matched','count_variance','wrong_location','cold_chain','data_gap','reconciled'
            ))
    """,
    """
    ALTER TABLE ingestion.event_log
        ADD COLUMN outcome text
            CHECK (outcome IS NULL OR outcome IN (
                'confirmed','rejected','inconclusive','duplicate','superseded'
            ))
    """,
    """
    CREATE INDEX event_log_decision_case_idx
        ON ingestion.event_log (run_id, case_id, occurred_at)
        WHERE case_id IS NOT NULL
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ingestion.event_log_decision_case_idx")
    for column in (
        "outcome",
        "reason_code",
        "policy_version",
        "action_type",
        "action_level",
        "decision_approval_id",
        "case_id",
    ):
        op.execute(f"ALTER TABLE ingestion.event_log DROP COLUMN IF EXISTS {column}")

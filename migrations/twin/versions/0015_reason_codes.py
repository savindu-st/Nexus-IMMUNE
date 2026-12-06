"""Phase 4 reason codes on evidence and shadow records.

Migration ``0014`` added the detection tables but the Phase 1 evidence/shadow CHECK
constraints still listed only the original eight reason codes. Persisting an expiry-drift,
recurring-shrink or quantity-mismatch alarm therefore failed even though the detector result
was valid. This revision widens the enumerated constraints without weakening immutability or
grants.

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

_OLD_REASONS = (
    "missing_scan",
    "phantom_receipt",
    "wrong_location",
    "sku_substitution",
    "cold_chain",
    "duplicate_serial",
    "negative_available",
    "data_gap",
)
_NEW_REASONS = _OLD_REASONS + (
    "recurring_shrink",
    "expiry_drift",
    "quantity_mismatch",
)


def _list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.execute(
        "ALTER TABLE triage.evidence_card "
        "DROP CONSTRAINT IF EXISTS evidence_card_reason_code_check"
    )
    op.execute(
        "ALTER TABLE triage.evidence_card "
        f"ADD CONSTRAINT evidence_card_reason_code_check CHECK (reason_code IN ({_list(_NEW_REASONS)}))"
    )
    op.execute(
        "ALTER TABLE triage.shadow_action "
        "DROP CONSTRAINT IF EXISTS shadow_action_reason_code_check"
    )
    op.execute(
        "ALTER TABLE triage.shadow_action "
        f"ADD CONSTRAINT shadow_action_reason_code_check CHECK (reason_code IN ({_list(_NEW_REASONS)}))"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE triage.shadow_action "
        "DROP CONSTRAINT IF EXISTS shadow_action_reason_code_check"
    )
    op.execute(
        "ALTER TABLE triage.shadow_action "
        f"ADD CONSTRAINT shadow_action_reason_code_check CHECK (reason_code IN ({_list(_OLD_REASONS)}))"
    )
    op.execute(
        "ALTER TABLE triage.evidence_card "
        "DROP CONSTRAINT IF EXISTS evidence_card_reason_code_check"
    )
    op.execute(
        "ALTER TABLE triage.evidence_card "
        f"ADD CONSTRAINT evidence_card_reason_code_check CHECK (reason_code IN ({_list(_OLD_REASONS)}))"
    )

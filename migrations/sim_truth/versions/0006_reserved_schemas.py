"""Reserved schemas for later phases.

``sim_truth`` is created here and deliberately has no engine grants; the simulator owns it
and the evaluation runner reads it. ``twin``, ``learning`` and ``query`` are reserved so
their boundaries exist from the start.

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA IF NOT EXISTS sim_truth",
    "CREATE SCHEMA IF NOT EXISTS twin",
    "CREATE SCHEMA IF NOT EXISTS learning",
    "CREATE SCHEMA IF NOT EXISTS query",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for schema in ("query", "learning", "twin", "sim_truth"):
        op.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")

"""Persist project-scoped semantic capability decision proposals."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8b6d2f4c1a90"
down_revision: str | None = "7a3c9f1d2b60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_capabilities",
        sa.Column(
            "decision_proposals",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default="[]",
        ),
    )
    op.alter_column("project_capabilities", "decision_proposals", server_default=None)


def downgrade() -> None:
    op.drop_column("project_capabilities", "decision_proposals")

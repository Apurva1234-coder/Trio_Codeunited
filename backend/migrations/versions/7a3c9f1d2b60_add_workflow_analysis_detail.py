"""Persist workflow information, rules, transitions, recovery, and acceptance detail."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "7a3c9f1d2b60"
down_revision: Union[str, None] = "5df8a3c91b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for name in (
        "required_information",
        "business_rules",
        "state_transitions",
        "recovery_paths",
        "acceptance_criteria",
    ):
        op.add_column(
            "project_workflows",
            sa.Column(
                name,
                sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
                nullable=False,
                server_default="[]",
            ),
        )
        op.alter_column("project_workflows", name, server_default=None)


def downgrade() -> None:
    for name in (
        "acceptance_criteria",
        "recovery_paths",
        "state_transitions",
        "business_rules",
        "required_information",
    ):
        op.drop_column("project_workflows", name)

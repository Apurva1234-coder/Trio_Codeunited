"""Link persisted workflows to canonical project goals.

Revision ID: 4d5c6a8b2e10
Revises: 9df72ab3c001
"""

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "4d5c6a8b2e10"
down_revision: Union[str, Sequence[str], None] = "9df72ab3c001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.add_column("project_workflows", sa.Column("related_goal_ids", json_type, nullable=True))
    op.execute(sa.text("UPDATE project_workflows SET related_goal_ids = '[]' WHERE related_goal_ids IS NULL"))
    op.alter_column("project_workflows", "related_goal_ids", nullable=False)


def downgrade() -> None:
    bind = op.get_bind()
    values = bind.execute(sa.text("SELECT related_goal_ids FROM project_workflows")).scalars()
    if any(bool(json.loads(value) if isinstance(value, str) else value) for value in values):
        raise RuntimeError("Workflow-to-goal links exist; export or remove them before downgrading.")
    op.drop_column("project_workflows", "related_goal_ids")

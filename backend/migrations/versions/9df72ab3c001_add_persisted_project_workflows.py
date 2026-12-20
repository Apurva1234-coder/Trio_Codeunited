"""Persist evidence-backed user workflows.

Revision ID: 9df72ab3c001
Revises: 5c5f9e2e1c74
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "9df72ab3c001"
down_revision: Union[str, Sequence[str], None] = "5c5f9e2e1c74"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.create_table(
        "project_workflows",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("identity_key", sa.String(length=240), nullable=False),
        sa.Column("actor", sa.String(length=160), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("trigger", sa.Text(), nullable=False),
        sa.Column("preconditions", json_type, nullable=False),
        sa.Column("steps", json_type, nullable=False),
        sa.Column("expected_outcome", sa.Text(), nullable=False),
        sa.Column("alternatives", json_type, nullable=False),
        sa.Column("failure_scenarios", json_type, nullable=False),
        sa.Column("related_requirement_ids", json_type, nullable=False),
        sa.Column("evidence", json_type, nullable=False),
        sa.Column("uncertainty_reason", sa.Text(), nullable=True),
        sa.Column("origin", sa.String(length=24), nullable=False),
        sa.Column("manual_fields", json_type, nullable=False),
        sa.Column("review_state", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "identity_key", name="uq_project_workflow_identity"),
    )
    op.create_index("ix_project_workflows_project_id", "project_workflows", ["project_id"])


def downgrade() -> None:
    bind = op.get_bind()
    count = bind.execute(sa.text("SELECT count(*) FROM project_workflows")).scalar_one()
    if count:
        raise RuntimeError("Project workflow data exists; export or explicitly remove it before downgrading.")
    op.drop_index("ix_project_workflows_project_id", table_name="project_workflows")
    op.drop_table("project_workflows")

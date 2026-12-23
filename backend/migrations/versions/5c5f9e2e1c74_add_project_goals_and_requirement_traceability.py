"""Add evidence-backed project goals and requirement traceability.

Revision ID: 5c5f9e2e1c74
Revises: a18c4d62b7f1
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5c5f9e2e1c74"
down_revision: Union[str, Sequence[str], None] = "a18c4d62b7f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.create_table(
        "project_goals",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("identity_key", sa.String(length=240), nullable=False),
        sa.Column("goal_type", sa.String(length=24), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("evidence", json_type, nullable=False),
        sa.Column("uncertainty_reason", sa.Text(), nullable=True),
        sa.Column("origin", sa.String(length=24), nullable=False),
        sa.Column("manual_fields", json_type, nullable=False),
        sa.Column("review_state", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "identity_key", name="uq_project_goal_identity"),
    )
    op.create_index("ix_project_goals_project_id", "project_goals", ["project_id"])
    with op.batch_alter_table("requirements") as batch_op:
        batch_op.add_column(sa.Column("parent_goal_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_requirements_parent_goal_id_project_goals",
            "project_goals",
            ["parent_goal_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_requirements_parent_goal_id", ["parent_goal_id"])


def downgrade() -> None:
    bind = op.get_bind()
    goals = bind.execute(sa.text("SELECT count(*) FROM project_goals")).scalar_one()
    references = bind.execute(
        sa.text("SELECT count(*) FROM requirements WHERE parent_goal_id IS NOT NULL")
    ).scalar_one()
    if goals or references:
        raise RuntimeError(
            "Project goal or traceability data exists; export it or explicitly remove it before downgrading."
        )
    with op.batch_alter_table("requirements") as batch_op:
        batch_op.drop_index("ix_requirements_parent_goal_id")
        batch_op.drop_constraint(
            "fk_requirements_parent_goal_id_project_goals", type_="foreignkey"
        )
        batch_op.drop_column("parent_goal_id")
    op.drop_index("ix_project_goals_project_id", table_name="project_goals")
    op.drop_table("project_goals")

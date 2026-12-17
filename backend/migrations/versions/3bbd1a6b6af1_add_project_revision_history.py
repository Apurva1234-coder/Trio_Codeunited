"""Add project state revisions and append-only change records.

Revision ID: 3bbd1a6b6af1
Revises: dd0ce2fad7b1
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3bbd1a6b6af1"
down_revision: str | None = "dd0ce2fad7b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("state_revision", sa.Integer(), server_default="0", nullable=False),
    )
    op.alter_column("projects", "state_revision", server_default=None)
    op.create_table(
        "project_changes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(length=24), nullable=False),
        sa.Column("operation_type", sa.String(length=48), nullable=False),
        sa.Column("actor_id", sa.String(length=36), nullable=True),
        sa.Column("affected_ids", json_type, nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "revision", name="uq_project_change_revision"),
    )
    op.create_index("ix_project_changes_project_id", "project_changes", ["project_id"])


def downgrade() -> None:
    connection = op.get_bind()
    change_count = connection.execute(sa.text("SELECT count(*) FROM project_changes")).scalar_one()
    if change_count:
        raise RuntimeError(
            "Project change history contains data. Export it before downgrading this migration."
        )
    op.drop_index("ix_project_changes_project_id", table_name="project_changes")
    op.drop_table("project_changes")
    op.drop_column("projects", "state_revision")

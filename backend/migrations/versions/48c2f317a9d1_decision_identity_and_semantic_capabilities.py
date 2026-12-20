"""persist requirement kinds and semantic capability proposals

Revision ID: 48c2f317a9d1
Revises: ea891eeb1a2c
Create Date: 2026-12-18
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "48c2f317a9d1"
down_revision: Union[str, None] = "ea891eeb1a2c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.add_column(
        "requirements",
        sa.Column("kind", sa.String(length=24), nullable=False, server_default="requirement"),
    )
    op.add_column(
        "project_capabilities",
        sa.Column("label", sa.String(length=160), nullable=False, server_default=""),
    )
    op.add_column(
        "project_capabilities",
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "project_capabilities",
        sa.Column("evidence", json_type, nullable=False, server_default="[]"),
    )
    op.add_column(
        "project_capabilities",
        sa.Column("review_state", sa.String(length=24), nullable=False, server_default="clear"),
    )
    op.alter_column("requirements", "kind", server_default=None)
    op.alter_column("project_capabilities", "label", server_default=None)
    op.alter_column("project_capabilities", "description", server_default=None)
    op.alter_column("project_capabilities", "evidence", server_default=None)
    op.alter_column("project_capabilities", "review_state", server_default=None)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(
        sa.text("SELECT count(*) FROM project_capabilities WHERE provenance LIKE 'ai_%'")
    ).scalar_one():
        raise RuntimeError(
            "AI-proposed capability records exist; export or explicitly remove them before downgrade."
        )
    op.drop_column("project_capabilities", "review_state")
    op.drop_column("project_capabilities", "evidence")
    op.drop_column("project_capabilities", "description")
    op.drop_column("project_capabilities", "label")
    op.drop_column("requirements", "kind")

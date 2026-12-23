"""extend architecture proposals

Revision ID: c9a6b1704e21
Revises: 04af9aadd50d
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c9a6b1704e21"
down_revision: Union[str, None] = "04af9aadd50d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.add_column(
        "architecture_components",
        sa.Column("category", sa.String(length=32), server_default="other", nullable=False),
    )
    op.add_column(
        "architecture_components",
        sa.Column("evidence", json_type, server_default="[]", nullable=False),
    )
    op.drop_constraint(
        "ck_project_relationship_type", "project_relationships", type_="check"
    )
    op.create_check_constraint(
        "ck_project_relationship_type",
        "project_relationships",
        "relationship_type IN ('requires', 'depends_on', 'optional_depends_on', 'conditional_on', 'integrates_with', 'enables', 'blocks', 'conflicts')",
    )
    op.alter_column("architecture_components", "category", server_default=None)
    op.alter_column("architecture_components", "evidence", server_default=None)


def downgrade() -> None:
    bind = op.get_bind()
    new_edges = bind.execute(
        sa.text(
            "SELECT count(*) FROM project_relationships WHERE relationship_type IN "
            "('optional_depends_on', 'conditional_on', 'integrates_with')"
        )
    ).scalar_one()
    custom_proposals = bind.execute(
        sa.text(
            "SELECT count(*) FROM architecture_components "
            "WHERE category <> 'other' OR evidence <> '[]'"
        )
    ).scalar_one()
    if new_edges or custom_proposals:
        raise RuntimeError(
            "Extended architecture proposal data exists; export or explicitly remove it before downgrade."
        )
    op.drop_constraint(
        "ck_project_relationship_type", "project_relationships", type_="check"
    )
    op.create_check_constraint(
        "ck_project_relationship_type",
        "project_relationships",
        "relationship_type IN ('requires', 'depends_on', 'enables', 'blocks', 'conflicts')",
    )
    op.drop_column("architecture_components", "evidence")
    op.drop_column("architecture_components", "category")

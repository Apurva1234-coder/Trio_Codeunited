"""persist active architecture support and review issues

Revision ID: ea891eeb1a2c
Revises: c9a6b1704e21
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "ea891eeb1a2c"
down_revision: Union[str, None] = "c9a6b1704e21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.add_column(
        "architecture_components",
        sa.Column("active_requirement_ids", json_type, nullable=False, server_default="[]"),
    )
    op.add_column(
        "architecture_components",
        sa.Column("review_issues", json_type, nullable=False, server_default="[]"),
    )
    op.add_column(
        "questionnaire_shares",
        sa.Column("question_snapshot", json_type, nullable=False, server_default="[]"),
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text(
            "UPDATE architecture_components AS c SET active_requirement_ids = COALESCE(("
            "SELECT jsonb_agg(r.id) FROM requirements AS r "
            "WHERE r.project_id = c.project_id "
            "AND r.id IN (SELECT jsonb_array_elements_text(COALESCE(c.requirement_ids, '[]'::jsonb))) "
            "AND r.applicability = 'applicable' AND r.disposition = 'included'"
            "), '[]'::jsonb) WHERE c.active IS TRUE"
        ))
    else:
        import json

        requirement_ids = sa.text(
            "SELECT id FROM requirements WHERE project_id=:project_id "
            "AND id IN :ids AND applicability='applicable' AND disposition='included'"
        ).bindparams(sa.bindparam("ids", expanding=True))
        component_table = sa.table(
            "architecture_components", sa.column("id", sa.String()),
            sa.column("active_requirement_ids", json_type),
        )
        for row in bind.execute(sa.text(
            "SELECT id, project_id, requirement_ids FROM architecture_components WHERE active = 1"
        )):
            ids = row.requirement_ids or []
            if isinstance(ids, str):
                ids = json.loads(ids)
            valid_ids = bind.execute(requirement_ids, {"project_id": row.project_id, "ids": ids}).scalars().all() if ids else []
            bind.execute(
                component_table.update().where(component_table.c.id == row.id)
                .values(active_requirement_ids=valid_ids)
            )
    op.alter_column("architecture_components", "active_requirement_ids", server_default=None)
    op.alter_column("architecture_components", "review_issues", server_default=None)
    op.alter_column("questionnaire_shares", "question_snapshot", server_default=None)


def downgrade() -> None:
    op.drop_column("questionnaire_shares", "question_snapshot")
    op.drop_column("architecture_components", "review_issues")
    op.drop_column("architecture_components", "active_requirement_ids")

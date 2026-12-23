"""Add applicability and derivation provenance to canonical requirements.

Revision ID: a18c4d62b7f1
Revises: cee3b9e7948d
Create Date: 2026-12-17
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a18c4d62b7f1"
down_revision: Union[str, Sequence[str], None] = "cee3b9e7948d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.add_column(
        "requirements",
        sa.Column("applicability", sa.String(length=24), nullable=False, server_default="applicable"),
    )
    op.add_column(
        "requirements",
        sa.Column("activation_reason", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "requirements",
        sa.Column("parent_requirement_ids", json_type, nullable=False, server_default="[]"),
    )
    op.add_column(
        "requirements",
        sa.Column("parent_capability_keys", json_type, nullable=False, server_default="[]"),
    )
    op.add_column("requirements", sa.Column("canonical_value", json_type, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    populated = bind.execute(
        sa.text(
            "SELECT count(*) FROM requirements "
            "WHERE applicability <> 'applicable' OR activation_reason <> '' "
            "OR parent_requirement_ids <> '[]' OR parent_capability_keys <> '[]' "
            "OR canonical_value IS NOT NULL"
        )
    ).scalar_one()
    if populated:
        raise RuntimeError(
            "Requirement applicability or derivation data exists; export or explicitly remove it before downgrading."
        )
    op.drop_column("requirements", "canonical_value")
    op.drop_column("requirements", "parent_capability_keys")
    op.drop_column("requirements", "parent_requirement_ids")
    op.drop_column("requirements", "activation_reason")
    op.drop_column("requirements", "applicability")

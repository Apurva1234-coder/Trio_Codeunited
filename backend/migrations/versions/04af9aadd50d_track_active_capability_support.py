"""track active capability support

Revision ID: 04af9aadd50d
Revises: 4d5c6a8b2e10
Create Date: 2026-12-18 00:06:23.638675
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '04af9aadd50d'
down_revision: Union[str, None] = '4d5c6a8b2e10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.add_column(
        "requirements",
        sa.Column("active_parent_capability_keys", json_type, nullable=False, server_default="[]"),
    )
    op.execute(
        "UPDATE requirements SET active_parent_capability_keys = parent_capability_keys "
        "WHERE applicability = 'applicable' AND parent_capability_keys <> '[]'"
    )


def downgrade() -> None:
    bind = op.get_bind()
    populated = bind.execute(
        sa.text("SELECT count(*) FROM requirements WHERE active_parent_capability_keys <> '[]'")
    ).scalar_one()
    if populated:
        raise RuntimeError(
            "Active capability provenance exists; export or explicitly remove it before downgrading."
        )
    op.drop_column("requirements", "active_parent_capability_keys")

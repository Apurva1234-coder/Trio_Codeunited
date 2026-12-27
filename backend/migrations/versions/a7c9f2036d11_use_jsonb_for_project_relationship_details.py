"""Use PostgreSQL JSONB for persisted relationship details."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a7c9f2036d11"
down_revision = "c82e94d5f031"
branch_labels = None
depends_on = None


def _alter_json_type(column: str, target_type: sa.types.TypeEngine, cast: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.alter_column(
        "project_relationships",
        column,
        existing_type=sa.JSON(),
        server_default=None,
    )
    op.alter_column(
        "project_relationships",
        column,
        existing_type=sa.JSON(),
        type_=target_type,
        postgresql_using=f"{column}::{cast}",
        existing_nullable=False,
    )
    default = "'{}'::jsonb" if column == "dependency_details" else "'[]'::jsonb"
    if isinstance(target_type, postgresql.JSON) and not isinstance(target_type, postgresql.JSONB):
        default = "'{}'::json" if column == "dependency_details" else "'[]'::json"
    op.alter_column(
        "project_relationships",
        column,
        existing_type=target_type,
        server_default=sa.text(default),
        existing_nullable=False,
    )


def upgrade() -> None:
    _alter_json_type("dependency_details", postgresql.JSONB(), "jsonb")
    _alter_json_type("revision_history", postgresql.JSONB(), "jsonb")


def downgrade() -> None:
    _alter_json_type("dependency_details", postgresql.JSON(), "json")
    _alter_json_type("revision_history", postgresql.JSON(), "json")

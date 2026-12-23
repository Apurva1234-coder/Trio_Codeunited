"""Store dependency rule, applicability and supporting evidence."""

import sqlalchemy as sa
from alembic import op

revision = "c82e94d5f031"
down_revision = "b61d83c4e920"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_relationships", sa.Column(
        "dependency_details", sa.JSON(), nullable=False, server_default="{}"
    ))
    op.add_column("project_relationships", sa.Column(
        "active", sa.Boolean(), nullable=False, server_default=sa.true()
    ))
    op.add_column("project_relationships", sa.Column(
        "revision_history", sa.JSON(), nullable=False, server_default="[]"
    ))


def downgrade() -> None:
    count = op.get_bind().scalar(sa.text(
        "SELECT count(*) FROM project_relationships WHERE active = false OR revision_history != '[]'"
    ))
    if count:
        raise RuntimeError("Relationship history must be retained before downgrading.")
    op.drop_column("project_relationships", "revision_history")
    op.drop_column("project_relationships", "active")
    op.drop_column("project_relationships", "dependency_details")

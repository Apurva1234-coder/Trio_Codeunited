"""Record component applicability and support data-flow relationships."""

import sqlalchemy as sa
from alembic import op

revision = "b61d83c4e920"
down_revision = "9ab470ca51d3"
branch_labels = None
depends_on = None

OLD_TYPES = "'requires', 'depends_on', 'optional_depends_on', 'conditional_on', 'integrates_with', 'enables', 'blocks', 'conflicts'"
NEW_TYPES = OLD_TYPES + ", 'communicates_with', 'reads_from', 'writes_to'"


def upgrade() -> None:
    op.add_column(
        "architecture_components",
        sa.Column("applicability", sa.String(24), nullable=False, server_default="undecided"),
    )
    with op.batch_alter_table("project_relationships") as batch:
        batch.drop_constraint("ck_project_relationship_type", type_="check")
        batch.create_check_constraint("ck_project_relationship_type", f"relationship_type IN ({NEW_TYPES})")


def downgrade() -> None:
    count = op.get_bind().scalar(sa.text(
        "SELECT count(*) FROM project_relationships WHERE relationship_type IN "
        "('communicates_with', 'reads_from', 'writes_to')"
    ))
    if count:
        raise RuntimeError("Remove or migrate data-flow relationships before downgrading.")
    with op.batch_alter_table("project_relationships") as batch:
        batch.drop_constraint("ck_project_relationship_type", type_="check")
        batch.create_check_constraint("ck_project_relationship_type", f"relationship_type IN ({OLD_TYPES})")
    op.drop_column("architecture_components", "applicability")

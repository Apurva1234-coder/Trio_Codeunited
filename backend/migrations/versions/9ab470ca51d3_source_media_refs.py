import sqlalchemy as sa
from alembic import op

revision = "9ab470ca51d3"
down_revision = "8b6d2f4c1a90"


def upgrade() -> None:
    op.add_column("sources", sa.Column("media_refs", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("sources", "media_refs")

"""Store structured conflict evidence and resolution history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "ba71c908e412"
down_revision = "91b6e4a203cf"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("requirement_conflicts", sa.Column(
        "review_details", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False, server_default=sa.text("'{}'"),
    ))


def downgrade():
    op.drop_column("requirement_conflicts", "review_details")

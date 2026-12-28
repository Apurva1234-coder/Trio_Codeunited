"""Preserve per-answer validation outcomes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "c83a91e72d40"
down_revision = "ba71c908e412"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("questionnaire_answers", sa.Column(
        "validation_result", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True
    ))


def downgrade():
    op.drop_column("questionnaire_answers", "validation_result")

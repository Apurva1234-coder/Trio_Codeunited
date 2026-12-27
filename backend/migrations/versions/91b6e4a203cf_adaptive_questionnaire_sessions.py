"""Add isolated adaptive questionnaire sessions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "91b6e4a203cf"
down_revision = "476584583d61"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "adaptive_questionnaire_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("share_id", sa.String(36), sa.ForeignKey("questionnaire_shares.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("answers", json_type, nullable=False),
        sa.Column("history", json_type, nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("submission_key", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("share_id"),
    )


def downgrade():
    raise RuntimeError("Adaptive session history must be retained. Restore from a backup to roll back.")

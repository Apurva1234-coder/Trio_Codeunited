"""Add distributed security counters, processing leases and consent records."""
import sqlalchemy as sa
from alembic import op

revision = "d91a40f7c623"
down_revision = "c83a91e72d40"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("security_counters",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_security_counters_expires_at", "security_counters", ["expires_at"])
    op.create_table("processing_leases",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("owner", sa.String(36), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_processing_leases_expires_at", "processing_leases", ["expires_at"])
    op.create_table("processing_consents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("actor_key", sa.String(64), nullable=False),
        sa.Column("scope_key", sa.String(64), nullable=False),
        sa.Column("notice_version", sa.String(32), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_processing_consents_actor_key", "processing_consents", ["actor_key"])


def downgrade():
    op.drop_table("processing_consents")
    op.drop_table("processing_leases")
    op.drop_table("security_counters")

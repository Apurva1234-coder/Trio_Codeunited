"""Add translation cache and questionnaire language provenance.

Revision ID: 5df8a3c91b20
Revises: 48c2f317a9d1
Create Date: 2026-12-18
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5df8a3c91b20"
down_revision: Union[str, None] = "48c2f317a9d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "questionnaire_shares",
        sa.Column("initial_language", sa.String(length=8), nullable=False, server_default="en"),
    )
    op.alter_column("questionnaire_shares", "initial_language", server_default=None)
    op.add_column(
        "questionnaire_answers",
        sa.Column("language_code", sa.String(length=8), nullable=False, server_default="en"),
    )
    op.add_column("questionnaire_answers", sa.Column("translated_text", sa.Text(), nullable=True))
    op.add_column(
        "questionnaire_answers",
        sa.Column("translation_status", sa.String(length=24), nullable=False, server_default="not_needed"),
    )
    op.add_column(
        "questionnaire_answers", sa.Column("translation_model", sa.String(length=160), nullable=True)
    )
    op.add_column(
        "questionnaire_answers", sa.Column("corrected_translation", sa.Text(), nullable=True)
    )
    op.add_column(
        "questionnaire_answers", sa.Column("translation_corrected_by", sa.String(length=36), nullable=True)
    )
    op.create_foreign_key(
        "fk_questionnaire_answers_translation_corrected_by_users",
        "questionnaire_answers",
        "users",
        ["translation_corrected_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "questionnaire_answers",
        sa.Column("translation_corrected_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.alter_column("questionnaire_answers", "language_code", server_default=None)
    op.alter_column("questionnaire_answers", "translation_status", server_default=None)
    op.create_table(
        "translation_cache",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("cache_key", sa.String(length=64), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("source_language", sa.String(length=8), nullable=False),
        sa.Column("target_language", sa.String(length=8), nullable=False),
        sa.Column("model_version", sa.String(length=160), nullable=False),
        sa.Column("preprocessing_version", sa.String(length=80), nullable=False),
        sa.Column("terminology_version", sa.String(length=160), nullable=False),
        sa.Column("translated_text", sa.Text(), nullable=False),
        sa.Column("inference_latency_ms", sa.Integer(), nullable=True),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "cache_key", name="uq_project_translation_cache_key"),
    )
    op.create_index("ix_translation_cache_project_id", "translation_cache", ["project_id"])
    op.alter_column("translation_cache", "hit_count", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_translation_cache_project_id", table_name="translation_cache")
    op.drop_table("translation_cache")
    op.drop_column("questionnaire_answers", "translation_corrected_at")
    op.drop_constraint(
        "fk_questionnaire_answers_translation_corrected_by_users",
        "questionnaire_answers",
        type_="foreignkey",
    )
    op.drop_column("questionnaire_answers", "translation_corrected_by")
    op.drop_column("questionnaire_answers", "corrected_translation")
    op.drop_column("questionnaire_answers", "translation_model")
    op.drop_column("questionnaire_answers", "translation_status")
    op.drop_column("questionnaire_answers", "translated_text")
    op.drop_column("questionnaire_answers", "language_code")
    op.drop_column("questionnaire_shares", "initial_language")

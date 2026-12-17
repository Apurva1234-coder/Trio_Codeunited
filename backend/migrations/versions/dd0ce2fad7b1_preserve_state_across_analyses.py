"""Preserve canonical project state and separate immutable analysis outputs.

Revision ID: dd0ce2fad7b1
Revises: d98c0af3cab7
Create Date: 2026-12-17
"""

import json
import re
import unicodedata
import uuid
from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "dd0ce2fad7b1"
down_revision: str | None = "d98c0af3cab7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _identity(title: str) -> str:
    value = unicodedata.normalize("NFKD", title.casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    tokens = []
    for token in re.sub(r"[^a-z0-9]+", " ", value).split():
        if token in {"feature", "functionality", "function", "support", "system", "component"}:
            continue
        if token.endswith("ies") and len(token) > 4:
            token = token[:-3] + "y"
        elif token.endswith("s") and len(token) > 3:
            token = token[:-1]
        tokens.append(token)
    return " ".join(tokens)[:240]


def _backfill_project_drafts(connection) -> None:
    latest_by_table: dict[str, dict[str, tuple[datetime, str]]] = {
        "analysis_runs": {},
        "analysis_cache": {},
    }
    entries = []
    for table in ("analysis_runs", "analysis_cache"):
        rows = (
            connection.execute(
                sa.text(
                    f"SELECT id, project_id, result, created_at FROM {table} ORDER BY created_at"
                )
            )
            .mappings()
            .all()
        )
        entries.extend((row["created_at"], table, row) for row in rows)
    for _, table, row in sorted(entries, key=lambda entry: entry[0]):
        result = row["result"] or {}
        edited = result.get("edited_text") if isinstance(result, dict) else None
        if edited is not None:
            previous = latest_by_table[table].get(row["project_id"])
            if previous is None or row["created_at"] >= previous[0]:
                latest_by_table[table][row["project_id"]] = (row["created_at"], edited)
        if isinstance(result, dict) and "edited_text" in result:
            cleaned = dict(result)
            cleaned.pop("edited_text", None)
            connection.execute(
                sa.text(f"UPDATE {table} SET result = CAST(:result AS jsonb) WHERE id = :id"),
                {"result": json.dumps(cleaned), "id": row["id"]},
            )
    project_ids = set(latest_by_table["analysis_runs"]) | set(latest_by_table["analysis_cache"])
    for project_id in project_ids:
        # Brief updates wrote the current draft into the latest run and every cache row.
        # Prefer run data if legacy records disagree; caches may have stale values.
        entry = (
            latest_by_table["analysis_runs"].get(project_id)
            or latest_by_table["analysis_cache"][project_id]
        )
        _, edited_text = entry
        connection.execute(
            sa.text(
                "INSERT INTO brief_drafts (id, project_id, edited_text, revision, updated_at) "
                "VALUES (:id, :project_id, :edited_text, 1, CURRENT_TIMESTAMP)"
            ),
            {"id": str(uuid.uuid4()), "project_id": project_id, "edited_text": edited_text},
        )


def _backfill_sources(connection) -> None:
    sources = (
        connection.execute(
            sa.text("SELECT id, project_id, created_at FROM sources ORDER BY created_at")
        )
        .mappings()
        .all()
    )
    grouped: dict[str, list] = {}
    for source in sources:
        grouped.setdefault(source["project_id"], []).append(source)
    analyses = (
        connection.execute(sa.text("SELECT id, project_id, created_at FROM analysis_runs"))
        .mappings()
        .all()
    )
    for analysis in analyses:
        candidates = grouped.get(analysis["project_id"], [])
        if not candidates:
            continue
        nearest = min(
            candidates,
            key=lambda source: abs((analysis["created_at"] - source["created_at"]).total_seconds()),
        )
        connection.execute(
            sa.text("UPDATE analysis_runs SET source_id = :source_id WHERE id = :id"),
            {"source_id": nearest["id"], "id": analysis["id"]},
        )


def _backfill_requirement_evidence(connection) -> None:
    valid_sources = {row[0] for row in connection.execute(sa.text("SELECT id FROM sources")).all()}
    requirements = (
        connection.execute(
            sa.text("SELECT id, title, category, origin, evidence FROM requirements")
        )
        .mappings()
        .all()
    )
    seen: set[tuple[str, str, str]] = set()
    for requirement in requirements:
        evidence = requirement["evidence"] or []
        if not isinstance(evidence, list):
            continue
        for item in evidence:
            if not isinstance(item, dict) or item.get("source_id") not in valid_sources:
                continue
            quote = item.get("quote")
            if not isinstance(quote, str) or not quote:
                continue
            key = (requirement["id"], item["source_id"], quote)
            if key in seen:
                continue
            seen.add(key)
            start = max(0, int(item.get("start_offset") or 0))
            end = max(start, int(item.get("end_offset") or start + len(quote)))
            connection.execute(
                sa.text(
                    "INSERT INTO requirement_evidence "
                    "(id, requirement_id, source_id, quote, start_offset, end_offset, verified, created_at) "
                    "VALUES (:id, :requirement_id, :source_id, :quote, :start_offset, :end_offset, :verified, CURRENT_TIMESTAMP)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "requirement_id": requirement["id"],
                    "source_id": item["source_id"],
                    "quote": quote,
                    "start_offset": start,
                    "end_offset": end,
                    "verified": bool(item.get("verified", True)),
                },
            )


def upgrade() -> None:
    op.create_table(
        "brief_drafts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("edited_text", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_brief_drafts_project_id", "brief_drafts", ["project_id"], unique=True)

    op.create_table(
        "requirement_conflicts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=False),
        sa.Column("previous_disposition", sa.String(length=24), nullable=False),
        sa.Column("incoming_disposition", sa.String(length=24), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("resolution_status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["requirement_id"], ["requirements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_requirement_conflicts_requirement_id", "requirement_conflicts", ["requirement_id"]
    )
    op.create_index("ix_requirement_conflicts_source_id", "requirement_conflicts", ["source_id"])

    op.create_table(
        "requirement_evidence",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=False),
        sa.Column("end_offset", sa.Integer(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["requirement_id"], ["requirements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "requirement_id", "source_id", "quote", name="uq_requirement_evidence_quote"
        ),
    )
    op.create_index(
        "ix_requirement_evidence_requirement_id", "requirement_evidence", ["requirement_id"]
    )
    op.create_index("ix_requirement_evidence_source_id", "requirement_evidence", ["source_id"])

    op.add_column("analysis_runs", sa.Column("source_id", sa.String(length=36), nullable=True))
    op.create_index("ix_analysis_runs_source_id", "analysis_runs", ["source_id"])
    op.create_foreign_key(
        "fk_analysis_runs_source_id_sources",
        "analysis_runs",
        "sources",
        ["source_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("requirements", sa.Column("identity_key", sa.String(length=240), nullable=True))
    op.add_column(
        "requirements",
        sa.Column(
            "manual_fields",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
    )
    op.add_column("requirements", sa.Column("disposition", sa.String(length=24), nullable=True))
    op.add_column("requirements", sa.Column("review_state", sa.String(length=24), nullable=True))

    connection = op.get_bind()
    _backfill_requirement_evidence(connection)
    _backfill_sources(connection)
    _backfill_project_drafts(connection)

    for row in connection.execute(sa.text("SELECT id, title, origin FROM requirements")).mappings():
        connection.execute(
            sa.text(
                "UPDATE requirements SET identity_key = :identity_key, manual_fields = CAST(:manual_fields AS jsonb), "
                "disposition = 'included', review_state = 'clear' WHERE id = :id"
            ),
            {
                "id": row["id"],
                "identity_key": _identity(row["title"]),
                "manual_fields": json.dumps(
                    ["title", "status"] if row["origin"] == "manual" else []
                ),
            },
        )

    op.alter_column("requirements", "identity_key", nullable=False)
    op.alter_column("requirements", "manual_fields", nullable=False)
    op.alter_column("requirements", "disposition", nullable=False)
    op.alter_column("requirements", "review_state", nullable=False)
    op.create_index("ix_requirements_identity_key", "requirements", ["identity_key"])


def downgrade() -> None:
    op.drop_index("ix_requirements_identity_key", table_name="requirements")
    op.drop_column("requirements", "review_state")
    op.drop_column("requirements", "disposition")
    op.drop_column("requirements", "manual_fields")
    op.drop_column("requirements", "identity_key")
    op.drop_constraint("fk_analysis_runs_source_id_sources", "analysis_runs", type_="foreignkey")
    op.drop_index("ix_analysis_runs_source_id", table_name="analysis_runs")
    op.drop_column("analysis_runs", "source_id")
    op.drop_index("ix_requirement_evidence_source_id", table_name="requirement_evidence")
    op.drop_index("ix_requirement_evidence_requirement_id", table_name="requirement_evidence")
    op.drop_table("requirement_evidence")
    op.drop_index("ix_requirement_conflicts_source_id", table_name="requirement_conflicts")
    op.drop_index("ix_requirement_conflicts_requirement_id", table_name="requirement_conflicts")
    op.drop_table("requirement_conflicts")
    op.drop_index("ix_brief_drafts_project_id", table_name="brief_drafts")
    op.drop_table("brief_drafts")

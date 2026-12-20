"""Record the current persisted state as a baseline revision for existing projects.

Revision ID: 8a1d821b0c3e
Revises: 3bbd1a6b6af1
Create Date: 2026-12-17
"""

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "8a1d821b0c3e"
down_revision: str | None = "3bbd1a6b6af1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    connection = op.get_bind()
    legacy_projects = connection.execute(
        sa.text(
            """
            SELECT p.id
            FROM projects AS p
            WHERE p.state_revision = 0
              AND NOT EXISTS (
                SELECT 1 FROM project_changes AS c WHERE c.project_id = p.id
              )
            ORDER BY p.id
            """
        )
    ).scalars().all()

    for project_id in legacy_projects:
        affected_ids = {project_id}
        for table_name in ("sources", "requirements", "analysis_runs", "brief_drafts"):
            ids = connection.execute(
                sa.text(f"SELECT id FROM {table_name} WHERE project_id = :project_id"),
                {"project_id": project_id},
            ).scalars()
            affected_ids.update(ids)

        connection.execute(
            sa.text("UPDATE projects SET state_revision = 1 WHERE id = :project_id"),
            {"project_id": project_id},
        )
        connection.execute(
            sa.text(
                """
                INSERT INTO project_changes
                    (id, project_id, revision, origin, operation_type, affected_ids, summary, created_at)
                VALUES
                    (:id, :project_id, 1, 'migration', 'baseline_imported', CAST(:affected_ids AS jsonb),
                     'Captured existing project records as the initial revision baseline.', :created_at)
                """
            ),
            {
                "id": str(uuid.uuid4()),
                "project_id": project_id,
                "affected_ids": json.dumps(sorted(affected_ids)),
                "created_at": datetime.now(UTC),
            },
        )


def downgrade() -> None:
    # Baseline events are historical audit records; retain them on downgrade.
    pass

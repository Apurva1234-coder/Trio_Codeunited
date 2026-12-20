from sqlalchemy.orm import Session

from app.models import Project, ProjectChange, Requirement

SCOPE_CHANGE_OPERATIONS = {
    "source_added",
    "requirements_reconciled",
    "requirement_updated",
    "architecture_component_reviewed",
    "capability_reviewed",
    "brief_draft_updated",
    "client_answers_reconciled",
    "client_translation_corrected",
    "workflow_updated",
}


def record_project_change(
    db: Session,
    project: Project,
    *,
    origin: str,
    operation_type: str,
    affected_ids: list[str],
    summary: str,
) -> ProjectChange:
    project.state_revision += 1
    if operation_type in SCOPE_CHANGE_OPERATIONS:
        project.scope_revision += 1
    change = ProjectChange(
        project_id=project.id,
        revision=project.state_revision,
        origin=origin,
        operation_type=operation_type,
        affected_ids=sorted(set(affected_ids)),
        summary=summary,
    )
    db.add(change)
    db.flush()
    return change


def requirement_state_signature(rows: list[Requirement]) -> tuple:
    """Return a stable signature for requirement changes within one transaction."""
    values = []
    for row in rows:
        conflicts = tuple(
            sorted(
                (
                    item.id,
                    item.previous_disposition,
                    item.incoming_disposition,
                    item.summary,
                    item.resolution_status,
                )
                for item in row.conflicts
            )
        )
        values.append(
            (
                row.id,
                row.identity_key,
                row.title,
                row.description,
                row.category,
                row.status,
                row.kind,
                row.parent_goal_id,
                row.applicability,
                row.importance,
                row.decision_owner,
                tuple(
                    sorted(
                        (
                            item.get("source_id"),
                            item.get("quote"),
                            item.get("start_offset"),
                            item.get("end_offset"),
                        )
                        for item in (row.evidence or [])
                    )
                ),
                row.uncertainty_reason,
                row.activation_reason,
                tuple(sorted(row.parent_requirement_ids or [])),
                tuple(sorted(row.parent_capability_keys or [])),
                tuple(sorted(row.active_parent_capability_keys or [])),
                str(row.canonical_value),
                row.origin,
                tuple(sorted(row.manual_fields or [])),
                row.disposition,
                row.review_state,
                conflicts,
            )
        )
    return tuple(sorted(values, key=lambda item: item[0]))

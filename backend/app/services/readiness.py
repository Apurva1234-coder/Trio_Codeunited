from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    ArchitectureComponent,
    BriefDraft,
    Project,
    ProjectApproval,
    ProjectApprovalLink,
    ProjectWorkflow,
    Requirement,
)
from app.services.architecture import project_graph

WEIGHTS = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def project_readiness(db: Session, project: Project, graph: dict | None = None) -> dict:
    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == project.id)
    ).all()
    applicable = [
        row for row in requirements
        if row.disposition != "excluded" and row.applicability == "applicable"
    ]
    total_weight = sum(WEIGHTS.get(row.importance, 2) for row in applicable)
    category_weights: dict[str, list[int]] = {}
    for row in applicable:
        category = row.category or "general"
        category_weights.setdefault(category, [0, 0])
        weight = WEIGHTS.get(row.importance, 2)
        category_weights[category][0] += weight
        if row.status == "confirmed" and row.review_state == "clear" and row.origin != "inferred":
            category_weights[category][1] += weight
    resolved_weight = sum(
        WEIGHTS.get(row.importance, 2)
        for row in applicable
        if row.status == "confirmed" and row.review_state == "clear" and row.origin != "inferred"
    )
    completeness = round(100 * resolved_weight / total_weight, 1) if total_weight else 0.0

    graph = graph if graph is not None else project_graph(db, project.id)
    root_blockers = {}
    for item in graph["blockers"]:
        root_blockers.setdefault(item.get("root_id") or item.get("requirement_id") or item.get("root_component_id"), item)
    components = db.scalars(
        select(ArchitectureComponent).where(
            ArchitectureComponent.project_id == project.id,
            ArchitectureComponent.active.is_(True),
        )
    ).all()
    component_states = Counter(
        node["readiness_status"]
        for node in graph["nodes"] if node["type"] == "component"
    )
    assessed_components = sum(
        row.applicability != "not_applicable" and row.status != "rejected" for row in components
    )
    architecture_readiness = (
        round(100 * component_states.get("ready_to_develop", 0) / assessed_components, 1)
        if assessed_components else None
    )
    workflows = db.scalars(
        select(ProjectWorkflow).where(ProjectWorkflow.project_id == project.id)
    ).all()
    applicable_workflows = [row for row in workflows if row.review_state != "rejected"]
    workflow_coverage = (
        round(100 * sum(row.review_state == "accepted" for row in applicable_workflows) / len(applicable_workflows), 1)
        if applicable_workflows else None
    )
    unresolved = [
        {"id": row.id, "title": row.title, "status": row.status, "importance": row.importance}
        for row in applicable
        if row.status != "confirmed" or row.review_state != "clear"
    ]
    conflicts = any(row.review_state == "required" for row in applicable)
    draft = db.scalar(select(BriefDraft).where(BriefDraft.project_id == project.id))
    approvals = db.scalars(
        select(ProjectApproval)
        .join(ProjectApprovalLink, ProjectApprovalLink.id == ProjectApproval.link_id)
        .where(ProjectApprovalLink.project_id == project.id)
        .order_by(ProjectApproval.created_at.desc())
    ).all()
    current_approval = "pending"
    if approvals:
        approval = approvals[0]
        if approval.scope_revision != project.scope_revision or approval.brief_draft_revision != (draft.revision if draft else None):
            current_approval = "stale"
        else:
            current_approval = approval.decision
    from app.services.readiness_scores import readiness_scores

    return {
        "scores": readiness_scores(graph, requirements),
        "project_id": project.id,
        "project_revision": project.state_revision,
        "requirement_completeness": completeness,
        "category_readiness": [
            {
                "category": category,
                "completeness": round(100 * values[1] / values[0], 1) if values[0] else 0.0,
                "resolved_weight": values[1],
                "total_weight": values[0],
            }
            for category, values in sorted(category_weights.items())
        ],
        "architecture_readiness": architecture_readiness,
        "workflow_coverage": workflow_coverage,
        "workflow_count": len(applicable_workflows),
        "reviewed_workflow_count": sum(row.review_state == "accepted" for row in applicable_workflows),
        "development_ready": (
            completeness >= 100
            and bool(assessed_components)
            and component_states.get("ready_to_develop", 0) == assessed_components
            and not graph["blockers"]
            and not conflicts
            and not unresolved
            and current_approval == "approved"
            and (workflow_coverage is None or workflow_coverage == 100)
        ),
        "architecture_component_states": dict(component_states),
        "confirmed_count": sum(row.status == "confirmed" for row in applicable),
        "unclear_count": sum(row.status == "unclear" for row in applicable),
        "missing_count": sum(row.status == "missing" for row in applicable),
        "critical_blockers": list(root_blockers.values()),
        "active_root_blocker_count": len(root_blockers),
        "unresolved_decisions": unresolved,
        "current_scope_approval": current_approval,
    }

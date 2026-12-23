"""Architecture and dependency exploration using the pre-blocker view projection.

This projection is reserved for those two views. Blockers and traceability
continue to use the canonical intelligence graph.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    ArchitectureComponent,
    ClarificationQuestion,
    ProjectCapability,
    ProjectRelationship,
    QuestionnaireDraft,
    Requirement,
)
from app.services.architecture import _component_readiness, _is_unresolved_prerequisite
from app.services.dependency_intelligence import dependency_view, hard_adjacency
from app.services.semantic_entities import entity_role


def project_exploration_graph(db: Session, project_id: str) -> dict:
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    capabilities = db.scalars(select(ProjectCapability).where(
        ProjectCapability.project_id == project_id, ProjectCapability.active.is_(True)
    )).all()
    components = db.scalars(select(ArchitectureComponent).where(
        ArchitectureComponent.project_id == project_id, ArchitectureComponent.active.is_(True)
    )).all()
    edges = db.scalars(select(ProjectRelationship).where(
        ProjectRelationship.project_id == project_id, ProjectRelationship.active.is_(True)
    )).all()
    draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
    active_questions = db.scalars(
        select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id,
            ClarificationQuestion.active.is_(True),
        )
    ).all() if draft else []
    questions_by_requirement: dict[str, list[dict[str, str]]] = {}
    for question in active_questions:
        for requirement_id in question.related_requirement_ids or []:
            questions_by_requirement.setdefault(requirement_id, []).append({
                "id": question.id,
                "text": question.text,
            })
    requirements_by_id = {row.id: row for row in requirements}
    component_labels = {row.id: row.label for row in components}
    components_by_id = {row.id: row for row in components}
    edge_records = [row.__dict__ for row in edges]
    active_ids = {row.id for row in components if row.status != "rejected" and row.applicability != "not_applicable"}
    dependents = hard_adjacency(edge_records, active_ids)
    direct_blockers = [
        edge for edge in edges
        if edge.target_type == "component"
        and edge.source_type == "requirement"
        and (
            edge.blocking
            or edge.relationship_type == "requires"
            and edge.source_id in requirements_by_id
            and _is_unresolved_prerequisite(requirements_by_id[edge.source_id])
        )
        and edge.target_id in components_by_id
        and components_by_id[edge.target_id].status != "rejected"
        and components_by_id[edge.target_id].applicability != "not_applicable"
    ]
    blockers_by_key: dict[tuple[str, str], dict] = {}
    for root in direct_blockers:
        queue = [(root.target_id, [root.target_id])]
        visited = {root.target_id}
        while queue:
            component_id, path = queue.pop(0)
            if component_id not in component_labels:
                continue
            explanation = root.explanation
            if len(path) > 1:
                labels = [component_labels[item] for item in path if item in component_labels]
                explanation += (
                    f" This also blocks {component_labels[component_id]} because it depends on "
                    + " → ".join(labels[:-1]) + "."
                )
            blockers_by_key[(component_id, root.source_id)] = {
                "component_id": component_id,
                "requirement_id": root.source_id,
                "root_component_id": None,
                "explanation": explanation,
                "dependency_path": path,
                "questions": questions_by_requirement.get(root.source_id, []),
            }
            for dependent_id in sorted(dependents.get(component_id, [])):
                if dependent_id not in visited:
                    visited.add(dependent_id)
                    queue.append((dependent_id, [*path, dependent_id]))
    blocked_component_ids = {item["component_id"] for item in blockers_by_key.values()}
    base_states = {
        component_id: _component_readiness(row, requirements_by_id, component_id in blocked_component_ids)
        for component_id, row in components_by_id.items()
    }
    # An unresolved hard prerequisite component blocks its downstream dependents even
    # when the prerequisite's own uncertainty is not represented by a requirement edge.
    for root_id, root_state in base_states.items():
        root = components_by_id[root_id]
        if root_state not in {"blocked", "awaiting_clarification", "unassessed", "rejected"}:
            continue
        if any(item.get("component_id") == root_id for item in blockers_by_key.values()):
            # A precise unresolved requirement already explains this root component;
            # avoid adding a second, less actionable component-level cause.
            continue
        if root_state in {"ready_to_develop", "rejected"}:
            if root_state == "rejected":
                pass
            elif not root.review_issues:
                continue
        if root_state == "ready_to_develop":
            continue
        root_reason = next((
            issue.get("reason", issue.get("title", "Component requires review."))
            for issue in (root.review_issues or [])
            if issue.get("status", "open") == "open" and issue.get("blocks_development", True)
        ), f"{root.label} is {root_state.replace('_', ' ')} and is a hard prerequisite.")
        root_requirement_ids = [
            requirement_id for requirement_id in (root.active_requirement_ids or [])
            if requirement_id in requirements_by_id
            and _is_unresolved_prerequisite(requirements_by_id[requirement_id])
        ]
        root_questions = list({
            question["id"]: question
            for requirement_id in root_requirement_ids
            for question in questions_by_requirement.get(requirement_id, [])
        }.values())
        queue = [(child, [root_id, child]) for child in sorted(dependents.get(root_id, []))]
        visited = {root_id}
        while queue:
            component_id, path = queue.pop(0)
            if component_id in visited or component_id not in components_by_id:
                continue
            visited.add(component_id)
            blockers_by_key[(component_id, f"component:{root_id}")] = {
                "component_id": component_id,
                "requirement_id": root_requirement_ids[0] if root_requirement_ids else None,
                "root_component_id": root_id,
                "explanation": f"{root_reason} This blocks {components_by_id[component_id].label} through the hard dependency path.",
                "dependency_path": path,
                "questions": root_questions,
            }
            blocked_component_ids.add(component_id)
            for dependent_id in sorted(dependents.get(component_id, [])):
                queue.append((dependent_id, [*path, dependent_id]))
    blockers = sorted(
        blockers_by_key.values(),
        key=lambda item: (item["component_id"], item.get("requirement_id") or item.get("root_component_id") or ""),
    )
    blocked_component_ids = {item["component_id"] for item in blockers}
    nodes = [
        {"id": row.id, "type": "requirement", "label": row.title, "status": row.status,
         "description": row.description, "provenance": row.origin, "source_requirement_ids": [row.id],
         "entity_role": entity_role({"title": row.title, "description": row.description,
                                     "category": row.category, "kind": row.kind, "status": row.status}),
         "evidence": row.evidence or []}
        for row in requirements
    ] + [
        {"id": row.id, "type": "capability", "label": row.label or row.capability_key.replace("_", " ").title(),
         "status": "proposed", "review_status": row.review_state, "entity_role": "capability",
         "description": row.description or "A proposed capability inferred from linked project information; it is not a client-approved requirement.",
         "evidence": row.evidence or [], "provenance": row.provenance,
         "decision_proposals": row.decision_proposals or [],
         "source_requirement_ids": row.requirement_ids}
        for row in capabilities
    ] + [
        {"id": row.id, "type": "component", "component_key": row.component_key, "label": row.label,
         "status": _component_readiness(row, requirements_by_id, row.id in blocked_component_ids),
         "readiness_status": _component_readiness(row, requirements_by_id, row.id in blocked_component_ids),
         "review_status": row.status,
         "entity_role": "software_component", "applicability": row.applicability,
         "related_questions": list({
             question["id"]: question
             for requirement_id in (row.active_requirement_ids or [])
             for question in questions_by_requirement.get(requirement_id, [])
         }.values()),
         "description": row.description, "category": row.category,
         "evidence": row.evidence or [], "provenance": row.provenance,
         "source_requirement_ids": row.active_requirement_ids or [],
         "historical_requirement_ids": row.requirement_ids or [],
         "review_issues": row.review_issues or [], "manually_reviewed": row.manually_reviewed}
        for row in components
    ]
    return {
        "nodes": nodes,
        "edges": [{
            "id": edge.id, "source": edge.source_id, "target": edge.target_id,
            "source_type": edge.source_type, "target_type": edge.target_type,
            "type": edge.relationship_type, "blocking": edge.blocking,
            "explanation": edge.explanation, "dependency_details": edge.dependency_details or {},
        } for edge in edges],
        "blockers": blockers,
        "dependency_view": dependency_view(active_ids, edge_records),
    }

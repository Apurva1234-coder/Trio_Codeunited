"""Project-scoped impact projection using the existing dependency adjacency."""
from collections import deque

from sqlalchemy import select

from app.models import ProjectRelationship, ProjectWorkflow, QuestionnaireDraft
from app.services.architecture import project_graph
from app.services.dependency_intelligence import hard_adjacency


def change_impact(db, project_id, requirement_ids):
    affected = set(requirement_ids)
    graph = project_graph(db, project_id)
    edges = db.scalars(select(ProjectRelationship).where(
        ProjectRelationship.project_id == project_id, ProjectRelationship.active.is_(True))).all()
    raw = [{"source_type": e.source_type, "source_id": e.source_id, "target_type": e.target_type,
            "target_id": e.target_id, "relationship_type": e.relationship_type,
            "dependency_details": e.dependency_details or {}} for e in edges]
    nodes = graph["nodes"]
    components = {n["id"]: n for n in nodes if n["type"] == "component"}
    direct = {cid for cid, node in components.items()
              if affected.intersection(node.get("source_requirement_ids", []))}
    for edge in raw:
        if edge["source_type"] == "requirement" and edge["source_id"] in affected and edge["target_type"] == "component":
            direct.add(edge["target_id"])
    adjacency = hard_adjacency(raw, set(components))
    paths = {cid: [cid] for cid in direct if cid in components}
    queue = deque(sorted(paths))
    while queue:
        current = queue.popleft()
        for child in sorted(adjacency.get(current, ())):
            if child not in paths:
                paths[child] = [*paths[current], child]
                queue.append(child)
    contextual = [{"source": e["source_id"], "target": e["target_id"], "type": e["relationship_type"]}
                  for e in raw if e["relationship_type"] in {"optional_depends_on", "conditional_on", "integrates_with"}
                  and (e["source_id"] in paths or e["target_id"] in paths)]
    workflows = db.scalars(select(ProjectWorkflow).where(ProjectWorkflow.project_id == project_id)).all()
    draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
    return {"requirement_ids": sorted(affected), "component_paths": [
        {"id": cid, "label": components[cid].get("label", cid), "path": path}
        for cid, path in sorted(paths.items()) if cid in components],
        "capability_ids": sorted(n["id"] for n in nodes if n["type"] == "capability" and
                                 affected.intersection(n.get("source_requirement_ids", []))),
        "workflow_ids": sorted(w.id for w in workflows if affected.intersection(w.related_requirement_ids or [])),
        "question_ids": sorted(q.id for q in (draft.questions if draft else []) if q.active and
                               affected.intersection(q.related_requirement_ids or [])),
        "blockers": [b for b in graph["blockers"] if b.get("requirement_id") in affected or b.get("component_id") in paths],
        "contextual_edges": contextual}

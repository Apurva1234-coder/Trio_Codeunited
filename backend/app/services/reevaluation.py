"""Compare persisted project assessments within the reconciliation transaction."""

from sqlalchemy import select

from app.models import Requirement
from app.services.architecture import project_graph
from app.services.readiness import project_readiness


def assessment_snapshot(db, project):
    readiness = project_readiness(db, project)
    graph = project_graph(db, project.id)
    rows = db.scalars(select(Requirement).where(Requirement.project_id == project.id)).all()
    return {
        "overall": readiness["scores"]["overall"],
        "modules": {item["id"]: item for item in readiness["scores"]["modules"]},
        "requirements": {row.id: {"title": row.title, "status": row.status,
                                   "review": row.review_state, "disposition": row.disposition}
                         for row in rows},
        "blockers": {str((item["component_id"], item.get("root_component_id"),
                          item.get("requirement_id"))): item for item in graph["blockers"]},
        "components": {node["id"]: node for node in graph["nodes"] if node["type"] == "component"},
        "edges": {edge["id"]: edge for edge in graph["edges"]},
    }


def assessment_changes(before, after):
    def changes(section):
        old, new = before[section], after[section]
        return [{"id": key, "before": old.get(key), "after": new.get(key)}
                for key in sorted(old.keys() | new.keys()) if old.get(key) != new.get(key)]

    return {
        "previous_readiness": before["overall"], "updated_readiness": after["overall"],
        "modules": changes("modules"), "requirements": changes("requirements"),
        "components": changes("components"), "relationships": changes("edges"),
        "resolved_blockers": [value for key, value in before["blockers"].items()
                              if key not in after["blockers"]],
        "current_blockers": list(after["blockers"].values()),
        "new_blockers": [value for key, value in after["blockers"].items()
                         if key not in before["blockers"]],
    }

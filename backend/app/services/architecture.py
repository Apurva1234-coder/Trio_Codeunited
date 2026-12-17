from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import (
    AnalysisRun,
    ArchitectureComponent,
    Project,
    ProjectCapability,
    ProjectRelationship,
    Requirement,
)
from app.registries.service import (
    CAPABILITY_REGISTRY,
    COMPONENT_REGISTRY,
    capabilities_for_requirements,
)


def _edge_key(edge: dict) -> tuple:
    return tuple(edge[key] for key in ("source_type", "source_id", "target_type", "target_id", "relationship_type"))


def _component_readiness(component, requirements_by_id: dict[str, Requirement], blocked: bool) -> str:
    if component.status == "rejected":
        return "rejected"
    if blocked:
        return "blocked"
    supporting = [requirements_by_id[item] for item in component.requirement_ids or [] if item in requirements_by_id]
    if not supporting:
        return "unassessed"
    if any(
        row.status != "confirmed"
        or row.applicability != "applicable"
        or row.disposition != "included"
        or row.review_state != "clear"
        for row in supporting
    ):
        return "awaiting_clarification"
    if component.status != "approved":
        return "awaiting_developer_review"
    return "ready_to_develop"


def resolve_project_architecture(
    db: Session,
    project: Project,
    domain_key: str | None = None,
    domain_keys: list[str] | tuple[str, ...] | None = None,
) -> tuple[bool, list[str]]:
    """Persist a deterministic logical architecture from current canonical requirements."""
    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == project.id)
    ).all()
    latest_analysis = db.scalar(
        select(AnalysisRun).where(AnalysisRun.project_id == project.id)
        .order_by(AnalysisRun.created_at.desc())
    )
    if domain_keys is None:
        stored_domains = (latest_analysis.result or {}).get("domain_keys") if latest_analysis else None
        if stored_domains:
            domain_keys = stored_domains
        else:
            domain_keys = [
                domain_key
                or ((latest_analysis.result or {}).get("project_type", "general") if latest_analysis else "general")
            ]
    domain_keys = set(domain_keys)
    requirement_data = []
    for row in requirements:
        item = {
            "id": row.id,
            "title": row.title,
            "description": row.description,
            "category": row.category,
            "status": row.status,
            "applicability": row.applicability,
            "disposition": row.disposition,
            "evidence": row.evidence or [],
        }
        requirement_data.append(item)
    active_evidence = [
        item for item in requirement_data
        if item["status"] != "missing"
        and item["applicability"] == "applicable"
        and item["disposition"] not in {"excluded", "conflicting"}
        and item["evidence"]
    ]
    derived_requirements = [
        row for row in requirements
        if row.applicability == "applicable" and row.disposition not in {"excluded", "conflicting"}
    ]
    capability_keys = capabilities_for_requirements(active_evidence) | {
        key for row in derived_requirements for key in (row.active_parent_capability_keys or [])
    }
    requirement_ids_by_capability: dict[str, list[str]] = {key: [] for key in capability_keys}
    # Keep the trace from a normalized capability to every supporting canonical requirement.
    for item in active_evidence:
        text = " ".join(str(item.get(field, "")) for field in ("title", "description", "category")).casefold()
        text += " " + " ".join(str(evidence.get("quote", "")) for evidence in item["evidence"] if isinstance(evidence, dict)).casefold()
        for definition in CAPABILITY_REGISTRY.capabilities:
            if definition.key in capability_keys and any(alias.casefold() in text for alias in [definition.label, *definition.aliases]):
                requirement_ids_by_capability[definition.key].append(item["id"])
    for row in derived_requirements:
        for key in row.active_parent_capability_keys or []:
            if key in requirement_ids_by_capability:
                requirement_ids_by_capability[key].append(row.id)

    existing_capabilities = {
        row.capability_key: row for row in db.scalars(
            select(ProjectCapability).where(ProjectCapability.project_id == project.id)
        ).all()
    }
    changed_ids: list[str] = []
    for row in existing_capabilities.values():
        active = row.capability_key in capability_keys
        if row.active != active:
            row.active = active
            changed_ids.append(row.id)
    for key in sorted(capability_keys):
        ids = sorted(set(requirement_ids_by_capability[key]))
        row = existing_capabilities.get(key)
        if row is None:
            row = ProjectCapability(project_id=project.id, capability_key=key, requirement_ids=ids)
            db.add(row)
            db.flush()
            existing_capabilities[key] = row
            changed_ids.append(row.id)
        elif not row.active or sorted(row.requirement_ids or []) != ids:
            row.requirement_ids = ids
            row.active = True
            changed_ids.append(row.id)

    definitions = {
        item.key: item for item in COMPONENT_REGISTRY.components
        if domain_keys.intersection(item.trigger_domains) or capability_keys.intersection(item.trigger_capabilities)
    }
    existing_components = {
        row.component_key: row for row in db.scalars(
            select(ArchitectureComponent).where(ArchitectureComponent.project_id == project.id)
        ).all()
    }
    component_requirement_ids: dict[str, set[str]] = {key: set() for key in definitions}
    for key, definition in definitions.items():
        for capability in definition.trigger_capabilities:
            component_requirement_ids[key].update(requirement_ids_by_capability.get(capability, []))
        row = existing_components.get(key)
        if row is None:
            row = ArchitectureComponent(
                project_id=project.id, component_key=key, label=definition.label,
                description=definition.description, requirement_ids=sorted(component_requirement_ids[key]),
            )
            db.add(row)
            db.flush()
            existing_components[key] = row
            changed_ids.append(row.id)
        else:
            desired_ids = sorted(component_requirement_ids[key])
            if not row.active or row.requirement_ids != desired_ids:
                row.active = True
                row.requirement_ids = desired_ids
                changed_ids.append(row.id)
            # Reviewed labels/descriptions are human decisions and survive registry refresh.
            elif not row.manually_reviewed:
                row.label = definition.label
                row.description = definition.description
    for key, row in existing_components.items():
        if key not in definitions and row.active and not row.manually_reviewed:
            row.active = False
            changed_ids.append(row.id)

    req_by_identity: dict[str, list[Requirement]] = {}
    for row in requirements:
        identity = row.identity_key or requirement_identity(row.title)
        req_by_identity.setdefault(identity, []).append(row)
    req_by_id = {row.id: row for row in requirements}
    edge_values: dict[tuple, dict] = {}
    for key, ids in requirement_ids_by_capability.items():
        capability = existing_capabilities[key]
        for requirement_id in ids:
            requirement = req_by_id[requirement_id]
            derived = key in (requirement.active_parent_capability_keys or [])
            edge = {
                "source_type": "requirement", "source_id": requirement_id,
                "target_type": "capability", "target_id": capability.id,
                "relationship_type": "enables", "blocking": False,
                "explanation": (
                    f"This decision was derived from the activated {key.replace('_', ' ')} capability rule."
                    if derived else "This verified requirement supports the capability."
                ), "provenance": "registry" if derived else "evidence",
            }
            edge_values[_edge_key(edge)] = edge
    for key, definition in definitions.items():
        component = existing_components[key]
        for capability_key in definition.trigger_capabilities:
            capability = existing_capabilities.get(capability_key)
            if capability and capability.active:
                edge = {
                    "source_type": "capability", "source_id": capability.id,
                    "target_type": "component", "target_id": component.id,
                    "relationship_type": "enables", "blocking": False,
                    "explanation": "The requested capability calls for this logical component.", "provenance": "registry",
                }
                edge_values[_edge_key(edge)] = edge
        for prerequisite in definition.depends_on:
            if prerequisite in definitions:
                parent = existing_components[prerequisite]
                edge = {
                    "source_type": "component", "source_id": parent.id,
                    "target_type": "component", "target_id": component.id,
                    "relationship_type": "depends_on", "blocking": False,
                    "explanation": f"{definition.label} uses {parent.label} when both are in scope.", "provenance": "registry",
                }
                edge_values[_edge_key(edge)] = edge
        for identity in definition.blocked_by_requirement_identities:
            for requirement in req_by_identity.get(identity, []):
                if (
                    requirement.status not in {"missing", "unclear"}
                    or requirement.applicability != "applicable"
                    or requirement.disposition in {"excluded", "conflicting"}
                ):
                    continue
                edge = {
                    "source_type": "requirement", "source_id": requirement.id,
                    "target_type": "component", "target_id": component.id,
                    "relationship_type": "blocks", "blocking": True,
                    "explanation": f"Resolve “{requirement.title}” before finalizing {component.label}.", "provenance": "registry",
                }
                edge_values[_edge_key(edge)] = edge

    valid_nodes = (
        {("requirement", row.id) for row in requirements}
        | {("capability", row.id) for row in existing_capabilities.values() if row.active}
        | {("component", row.id) for row in existing_components.values() if row.active}
    )
    dangling = [
        key for key, edge in edge_values.items()
        if (edge["source_type"], edge["source_id"]) not in valid_nodes
        or (edge["target_type"], edge["target_id"]) not in valid_nodes
    ]
    if dangling:
        raise ValueError("Architecture relationships contain references outside the active project graph.")

    existing_edges = db.scalars(
        select(ProjectRelationship).where(ProjectRelationship.project_id == project.id)
    ).all()
    current_by_key = {_edge_key(row.__dict__): row for row in existing_edges}
    wanted_keys = set(edge_values)
    for key, row in current_by_key.items():
        if key not in wanted_keys:
            db.delete(row)
            changed_ids.append(row.id)
    for key, edge in edge_values.items():
        row = current_by_key.get(key)
        if row is None:
            row = ProjectRelationship(
                id=str(uuid5(NAMESPACE_URL, f"briefready:{project.id}:{'|'.join(key)}")),
                project_id=project.id, **edge,
            )
            db.add(row)
            changed_ids.append(row.id)
        elif any(getattr(row, field) != edge[field] for field in edge if field not in {"source_type", "source_id", "target_type", "target_id", "relationship_type"}):
            for field, value in edge.items():
                setattr(row, field, value)
            changed_ids.append(row.id)
    return bool(changed_ids), sorted(set(changed_ids))


def project_graph(db: Session, project_id: str) -> dict:
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    capabilities = db.scalars(select(ProjectCapability).where(
        ProjectCapability.project_id == project_id, ProjectCapability.active.is_(True)
    )).all()
    components = db.scalars(select(ArchitectureComponent).where(
        ArchitectureComponent.project_id == project_id, ArchitectureComponent.active.is_(True)
    )).all()
    edges = db.scalars(select(ProjectRelationship).where(ProjectRelationship.project_id == project_id)).all()
    component_labels = {row.id: row.label for row in components}
    dependents: dict[str, list[str]] = {}
    for edge in edges:
        if edge.relationship_type == "depends_on" and edge.source_type == edge.target_type == "component":
            dependents.setdefault(edge.source_id, []).append(edge.target_id)
    direct_blockers = [
        edge for edge in edges
        if edge.blocking and edge.target_type == "component" and edge.source_type == "requirement"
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
                "explanation": explanation,
                "dependency_path": path,
            }
            for dependent_id in sorted(dependents.get(component_id, [])):
                if dependent_id not in visited:
                    visited.add(dependent_id)
                    queue.append((dependent_id, [*path, dependent_id]))
    blockers = sorted(
        blockers_by_key.values(),
        key=lambda item: (item["component_id"], item["requirement_id"]),
    )
    blocked_component_ids = {item["component_id"] for item in blockers}
    requirements_by_id = {row.id: row for row in requirements}
    nodes = [
        {"id": row.id, "type": "requirement", "label": row.title, "status": row.status,
         "description": row.description, "provenance": row.origin, "source_requirement_ids": [row.id]}
        for row in requirements
    ] + [
        {"id": row.id, "type": "capability", "label": row.capability_key.replace("_", " ").title(),
         "status": "proposed", "review_status": "not_reviewed",
         "description": "A proposed capability inferred from linked project information; it is not a client-approved requirement.",
         "provenance": row.provenance, "source_requirement_ids": row.requirement_ids}
        for row in capabilities
    ] + [
        {"id": row.id, "type": "component", "label": row.label,
         "status": _component_readiness(row, requirements_by_id, row.id in blocked_component_ids),
         "readiness_status": _component_readiness(row, requirements_by_id, row.id in blocked_component_ids),
         "review_status": row.status,
         "description": row.description, "provenance": row.provenance,
         "source_requirement_ids": row.requirement_ids, "manually_reviewed": row.manually_reviewed}
        for row in components
    ]
    return {
        "nodes": nodes,
        "edges": [{
            "id": edge.id, "source": edge.source_id, "target": edge.target_id,
            "source_type": edge.source_type, "target_type": edge.target_type,
            "type": edge.relationship_type, "blocking": edge.blocking,
            "explanation": edge.explanation,
        } for edge in edges],
        "blockers": blockers,
    }

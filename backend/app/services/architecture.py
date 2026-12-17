from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import (
    AnalysisRun,
    ArchitectureComponent,
    ClarificationQuestion,
    Project,
    ProjectCapability,
    ProjectRelationship,
    QuestionnaireDraft,
    Requirement,
)
from app.registries.service import (
    CAPABILITY_REGISTRY,
    COMPONENT_REGISTRY,
    capabilities_for_requirements,
)
from app.schemas import AnalysisCandidate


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


def _is_unresolved_prerequisite(requirement: Requirement) -> bool:
    """Return whether a linked prerequisite still needs a human decision or review."""
    if requirement.applicability != "applicable" or requirement.disposition == "excluded":
        return False
    return (
        requirement.status != "confirmed"
        or requirement.disposition == "conflicting"
        or requirement.review_state != "clear"
    )


def verify_architecture_candidates(
    candidate: AnalysisCandidate,
    source_id: str,
    source_text: str,
    candidate_to_requirement: dict[str, str],
) -> tuple[list[dict], list[dict[str, str]]]:
    """Validate Gemini component proposals against source and canonical project references."""
    registry_keys = {item.key for item in COMPONENT_REGISTRY.components}
    raw_by_key = {item.key: item for item in candidate.architecture_components}
    accepted: dict[str, dict] = {}
    review: list[dict[str, str]] = []
    for item in candidate.architecture_components:
        if item.key in registry_keys:
            review.append({
                "title": item.label,
                "reason": "This proposal duplicates a registered component and was left to deterministic registry resolution.",
            })
            continue
        support_ids = sorted({
            candidate_to_requirement[requirement_identity(title)]
            for title in item.supporting_requirement_titles
            if requirement_identity(title) in candidate_to_requirement
        })
        unknown_support = [
            title for title in item.supporting_requirement_titles
            if requirement_identity(title) not in candidate_to_requirement
        ]
        if unknown_support or not support_ids:
            review.append({
                "title": item.label,
                "reason": "The proposal did not link exclusively to validated project requirements and was not persisted.",
            })
            continue
        evidence = []
        for citation in item.evidence:
            quote = citation.quote.strip()
            offset = source_text.find(quote) if quote else -1
            if offset >= 0:
                evidence.append({
                    "source_id": source_id,
                    "quote": quote,
                    "start_offset": offset,
                    "end_offset": offset + len(quote),
                    "verified": True,
                })
        if not evidence:
            review.append({
                "title": item.label,
                "reason": "No exact source quotation was verified; the component proposal was not persisted.",
            })
            continue
        required_ids = []
        unknown_decisions = []
        for title in item.required_decision_titles:
            identity = requirement_identity(title)
            requirement_id = candidate_to_requirement.get(identity)
            if requirement_id:
                required_ids.append(requirement_id)
            else:
                unknown_decisions.append(title)
        if unknown_decisions:
            review.append({
                "title": item.label,
                "reason": "Unknown prerequisite decisions were omitted: " + ", ".join(unknown_decisions),
            })
        accepted[item.key] = {
            "key": item.key,
            "label": item.label.strip(),
            "description": item.description.strip(),
            "category": item.category,
            "requirement_ids": support_ids,
            "required_decision_ids": sorted(set(required_ids)),
            "evidence": evidence,
            "dependencies": [],
        }

    # Candidate-to-candidate prerequisite cycles are not persisted. Keep the component
    # suggestions themselves available for human review.
    hard_edges: dict[str, set[str]] = {key: set() for key in accepted}
    for key, item in accepted.items():
        raw = raw_by_key[key]
        for dependency in raw.dependencies:
            if dependency.relationship_type == "depends_on" and dependency.component_key in accepted:
                hard_edges[dependency.component_key].add(key)
    indegree = {key: 0 for key in accepted}
    for targets in hard_edges.values():
        for target in targets:
            indegree[target] += 1
    ready = [key for key, count in indegree.items() if count == 0]
    visited: set[str] = set()
    while ready:
        key = ready.pop()
        visited.add(key)
        for target in hard_edges[key]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    cyclic = set(accepted) - visited
    if cyclic:
        review.append({
            "title": "Architecture dependencies",
            "reason": "Cyclic hard dependencies were omitted from the proposed component relationships: "
            + ", ".join(sorted(cyclic)),
        })

    known_targets = registry_keys | set(accepted)
    for key, item in accepted.items():
        raw = raw_by_key[key]
        for dependency in raw.dependencies:
            target = dependency.component_key
            if target == key or target not in known_targets:
                review.append({
                    "title": item["label"],
                    "reason": f"Unresolved component dependency '{target}' was omitted.",
                })
                continue
            if dependency.relationship_type == "depends_on" and (
                key in cyclic or target in cyclic
            ):
                continue
            item["dependencies"].append({
                "component_key": target,
                "relationship_type": dependency.relationship_type,
                "explanation": dependency.explanation.strip(),
            })
    return list(accepted.values()), review


def resolve_project_architecture(
    db: Session,
    project: Project,
    domain_key: str | None = None,
    domain_keys: list[str] | tuple[str, ...] | None = None,
    component_candidates: list[dict] | None = None,
) -> tuple[bool, list[str]]:
    """Persist a deterministic logical architecture from current canonical requirements."""
    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == project.id)
    ).all()
    canonical_by_id = {row.id: row for row in requirements}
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
                row.category = "other"
    custom_rows: dict[str, ArchitectureComponent] = {}
    refreshed_custom_ids: set[str] = set()
    for candidate in component_candidates or []:
        key = f"custom_{candidate['key']}"
        row = existing_components.get(key)
        if row is None:
            row = ArchitectureComponent(
                project_id=project.id,
                component_key=key,
                label=candidate["label"],
                description=candidate["description"],
                category=candidate["category"],
                evidence=candidate["evidence"],
                status="proposed",
                provenance="ai",
                manually_reviewed=False,
                active=True,
                requirement_ids=candidate["requirement_ids"],
            )
            db.add(row)
            db.flush()
            existing_components[key] = row
            changed_ids.append(row.id)
        elif row.provenance == "ai":
            if not row.manually_reviewed:
                refreshed_custom_ids.add(row.id)
            if row.status != "rejected":
                if not row.active and row.status == "approved":
                    # A previously approved proposal that returns after losing all active
                    # support requires review against the new project state.
                    row.status = "proposed"
                    changed_ids.append(row.id)
                row.active = True
                if not row.manually_reviewed:
                    values = {
                        "label": candidate["label"],
                        "description": candidate["description"],
                        "category": candidate["category"],
                    }
                    for field, value in values.items():
                        if getattr(row, field) != value:
                            setattr(row, field, value)
                            changed_ids.append(row.id)
                    combined_ids = sorted(set(row.requirement_ids or []) | set(candidate["requirement_ids"]))
                    combined_evidence = list(row.evidence or [])
                    known_evidence = {
                        (item.get("source_id"), item.get("quote")) for item in combined_evidence
                    }
                    combined_evidence.extend(
                        item for item in candidate["evidence"]
                        if (item.get("source_id"), item.get("quote")) not in known_evidence
                    )
                    if combined_ids != sorted(row.requirement_ids or []):
                        row.requirement_ids = combined_ids
                        changed_ids.append(row.id)
                    if combined_evidence != (row.evidence or []):
                        row.evidence = combined_evidence
                        changed_ids.append(row.id)
        if row.provenance == "ai":
            custom_rows[candidate["key"]] = row
    for key, row in existing_components.items():
        if row.provenance == "ai":
            active_support = any(
                requirement_id in canonical_by_id
                and canonical_by_id[requirement_id].applicability == "applicable"
                and canonical_by_id[requirement_id].disposition != "excluded"
                for requirement_id in row.requirement_ids or []
            )
            should_be_active = active_support and row.status != "rejected"
            if row.active != should_be_active:
                row.active = should_be_active
                changed_ids.append(row.id)
        if (
            key not in definitions
            and row.provenance == "registry"
            and row.active
            and not row.manually_reviewed
        ):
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
    for candidate in component_candidates or []:
        component = custom_rows.get(candidate["key"])
        if not component or not component.active or component.status == "rejected":
            continue
        if component.manually_reviewed:
            # Developer-reviewed relationships are retained from the persisted graph.
            continue
        for requirement_id in candidate["requirement_ids"]:
            if requirement_id not in req_by_id:
                continue
            edge = {
                "source_type": "requirement", "source_id": requirement_id,
                "target_type": "component", "target_id": component.id,
                "relationship_type": "enables", "blocking": False,
                "explanation": "The proposed logical component is supported by this validated requirement.",
                "provenance": "ai",
            }
            edge_values[_edge_key(edge)] = edge
        for requirement_id in candidate["required_decision_ids"]:
            if requirement_id not in req_by_id:
                continue
            edge = {
                "source_type": "requirement", "source_id": requirement_id,
                "target_type": "component", "target_id": component.id,
                "relationship_type": "requires", "blocking": False,
                "explanation": "This project decision may be required before finalizing the proposed component.",
                "provenance": "ai",
            }
            edge_values[_edge_key(edge)] = edge
        for dependency in candidate["dependencies"]:
            dependency_key = dependency["component_key"]
            target = custom_rows.get(dependency_key) or existing_components.get(dependency_key)
            if not target or not target.active or target.status == "rejected":
                continue
            edge = {
                "source_type": "component", "source_id": target.id,
                "target_type": "component", "target_id": component.id,
                "relationship_type": dependency["relationship_type"], "blocking": False,
                "explanation": dependency["explanation"], "provenance": "ai",
            }
            edge_values[_edge_key(edge)] = edge
    for key, definition in definitions.items():
        component = existing_components[key]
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
                    not _is_unresolved_prerequisite(requirement)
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
    custom_component_ids = {
        row.id for row in existing_components.values() if row.provenance == "ai"
    }
    active_component_ids = {
        row.id for row in existing_components.values() if row.active and row.status != "rejected"
    }
    for row in existing_edges:
        if row.provenance != "ai":
            continue
        if not custom_component_ids.intersection(
            {row.source_id, row.target_id} if row.source_type == "component" or row.target_type == "component" else set()
        ):
            continue
        if refreshed_custom_ids.intersection({row.source_id, row.target_id}):
            continue
        if row.source_type == "component" and row.source_id not in active_component_ids:
            continue
        if row.target_type == "component" and row.target_id not in active_component_ids:
            continue
        edge_values[_edge_key(row.__dict__)] = {
            field: getattr(row, field)
            for field in (
                "source_type", "source_id", "target_type", "target_id",
                "relationship_type", "blocking", "explanation", "provenance",
            )
        }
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
    dependents: dict[str, list[str]] = {}
    for edge in edges:
        if edge.relationship_type == "depends_on" and edge.source_type == edge.target_type == "component":
            dependents.setdefault(edge.source_id, []).append(edge.target_id)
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
                "questions": questions_by_requirement.get(root.source_id, []),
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
         "description": row.description, "category": row.category,
         "evidence": row.evidence or [], "provenance": row.provenance,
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

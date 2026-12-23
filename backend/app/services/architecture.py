import re
from types import SimpleNamespace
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
    ProjectWorkflow,
    QuestionnaireDraft,
    Requirement,
)
from app.registries.service import (
    CAPABILITY_REGISTRY,
    COMPONENT_REGISTRY,
    capabilities_for_requirements,
    capability_keys_for_requirement,
)
from app.schemas import AnalysisCandidate, ArchitectureComponentCandidate
from app.services.dependency_intelligence import (
    cyclic_hard_edges,
    dependency_edges,
    dependency_view,
    explicit_prerequisite,
    hard_adjacency,
    verified_requirement,
)
from app.services.semantic_entities import entity_role, valid_component_label


def _edge_key(edge: dict) -> tuple:
    return tuple(edge[key] for key in ("source_type", "source_id", "target_type", "target_id", "relationship_type"))


def _cyclic_nodes(edges: list[dict]) -> set[str]:
    """Return component nodes in strongly connected hard-dependency cycles."""
    graph: dict[str, list[str]] = {}
    for edge in edges:
        if (edge.get("source_type") == edge.get("target_type") == "component"
                and edge.get("relationship_type") in {"depends_on", "requires"}):
            graph.setdefault(edge["source_id"], []).append(edge["target_id"])
            graph.setdefault(edge["target_id"], [])
    index = 0
    stack: list[str] = []
    on_stack: set[str] = set()
    indexes: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    cyclic: set[str] = set()

    def visit(node: str) -> None:
        nonlocal index
        indexes[node] = lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for target in graph[node]:
            if target not in indexes:
                visit(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in on_stack:
                lowlinks[node] = min(lowlinks[node], indexes[target])
        if lowlinks[node] == indexes[node]:
            group = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                group.append(member)
                if member == node:
                    break
            if len(group) > 1 or node in graph[node]:
                cyclic.update(group)

    for node in graph:
        if node not in indexes:
            visit(node)
    return cyclic


def _component_readiness(component, requirements_by_id: dict[str, Requirement], blocked: bool) -> str:
    if component.status == "rejected":
        return "rejected"
    if getattr(component, "applicability", "applicable") == "not_applicable":
        return "not_applicable"
    if blocked:
        return "blocked"
    if any(
        issue.get("status", "open") == "open" and issue.get("blocks_development", True)
        for issue in (getattr(component, "review_issues", None) or [])
    ):
        return "blocked"
    active_ids = getattr(component, "active_requirement_ids", None)
    if active_ids is None:
        active_ids = component.requirement_ids or []
    # Decisions affect readiness through explicit blocking edges. A related
    # decision can remain open while independent implementation proceeds.
    supporting = [
        requirements_by_id[item] for item in active_ids
        if item in requirements_by_id and requirements_by_id[item].kind != "decision"
    ]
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
    if getattr(component, "applicability", "applicable") in {"conditional", "undecided"}:
        return "awaiting_clarification"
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
    *,
    excluded_ids: frozenset[str] = frozenset(),
) -> tuple[list[dict], list[dict[str, str]]]:
    """Validate Gemini component proposals against source and canonical project references."""
    registry_keys = {item.key for item in COMPONENT_REGISTRY.components}
    registry_labels = {requirement_identity(item.label) for item in COMPONENT_REGISTRY.components}
    accepted_labels: set[str] = set()
    raw_by_key = {item.key: item for item in candidate.architecture_components}
    accepted: dict[str, dict] = {}
    review: list[dict[str, str]] = []
    for item in candidate.architecture_components:
        if not valid_component_label(item.label):
            review.append({"title": item.label, "reason": "This label does not describe a software component."})
            continue
        label_identity = requirement_identity(item.label)
        if item.key in registry_keys or label_identity in registry_labels or label_identity in accepted_labels:
            review.append({
                "title": item.label,
                "reason": "This proposal duplicates a registered component and was left to deterministic registry resolution.",
            })
            continue
        nonfunctional_titles = {
            requirement_identity(req.title) for req in candidate.requirements
            if entity_role(req.model_dump(mode="json")) != "functional_requirement"
        }
        support_ids = sorted({
            candidate_to_requirement[requirement_identity(title)]
            for title in item.supporting_requirement_titles
            if requirement_identity(title) in candidate_to_requirement
            and requirement_identity(title) not in nonfunctional_titles
        })
        unknown_support = [
            title for title in item.supporting_requirement_titles
            if requirement_identity(title) not in candidate_to_requirement
            or requirement_identity(title) in nonfunctional_titles
        ]
        if unknown_support or not support_ids:
            review.append({
                "title": item.label,
                "reason": "The proposal did not link exclusively to validated project requirements and was not persisted.",
            })
            continue
        if excluded_ids.intersection(support_ids):
            review.append({
                "title": item.label,
                "reason": "The proposal relies on an explicitly excluded requirement.",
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
        component_issues = []
        for title in item.required_decision_titles:
            identity = requirement_identity(title)
            requirement_id = candidate_to_requirement.get(identity)
            if requirement_id:
                required_ids.append(requirement_id)
            else:
                unknown_decisions.append(title)
        if unknown_decisions:
            component_issues.append({
                "key": "unknown_decision:" + ":".join(sorted(unknown_decisions)),
                "kind": "unknown_decision",
                "title": "Unresolved prerequisite decision",
                "reason": "The component refers to decisions that are not in the canonical project requirements: "
                + ", ".join(unknown_decisions),
                "status": "open",
                "blocks_development": False,
            })
            review.append({
                "title": item.label,
                "reason": "Unknown prerequisite decisions need review: " + ", ".join(unknown_decisions),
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
            "review_issues": component_issues,
        }
        accepted_labels.add(label_identity)

    # A source-backed staff maintenance responsibility is enough to propose a
    # reviewable content-management component even when Gemini omits one.
    maintenance_pattern = re.compile(
        r"\b(manager|staff|administrator|employee|owner)\b.{0,70}"
        r"\b(updates?|maintains?|manages?|edits?|replaces?)\b.{0,70}"
        r"\b(photo|image|picture|content|catalog|file|material)s?\b",
        re.IGNORECASE,
    )
    if not any(
        re.search(r"\b(content|photo|image)\b", f"{item['label']} {item['description']}", re.IGNORECASE)
        and re.search(r"\b(manage|maintain|update|edit)\b", item["description"], re.IGNORECASE)
        for item in accepted.values()
    ):
        for requirement in candidate.requirements:
            if requirement.status.value != "confirmed" or requirement.disposition != "included":
                continue
            requirement_id = candidate_to_requirement.get(requirement_identity(requirement.title))
            if not requirement_id or requirement_id in excluded_ids:
                continue
            citation = next((
                evidence for evidence in requirement.evidence
                if evidence.quote.strip() in source_text and maintenance_pattern.search(
                    f"{requirement.title} {requirement.description} {evidence.quote}"
                )
            ), None)
            if citation is None:
                continue
            raw = ArchitectureComponentCandidate(
                key="project_content_management",
                label="Content management",
                description="Allow designated staff to update the project content and materials named in the client request.",
                category="application_service",
                supporting_requirement_titles=[requirement.title],
                evidence=[{"quote": citation.quote.strip()}],
            )
            offset = source_text.find(citation.quote.strip())
            accepted[raw.key] = {
                "key": raw.key,
                "label": raw.label,
                "description": raw.description,
                "category": raw.category,
                "requirement_ids": [requirement_id],
                "required_decision_ids": [],
                "evidence": [{
                    "source_id": source_id,
                    "quote": citation.quote.strip(),
                    "start_offset": offset,
                    "end_offset": offset + len(citation.quote.strip()),
                    "verified": True,
                }],
                "dependencies": [],
                "review_issues": [],
            }
            raw_by_key[raw.key] = raw
            break

    # Candidate-to-candidate prerequisite cycles are not persisted. Keep the component
    # suggestions themselves available for human review.
    hard_edges: dict[str, set[str]] = {key: set() for key in accepted}
    for key, item in accepted.items():
        raw = raw_by_key[key]
        for dependency in raw.dependencies:
            if dependency.relationship_type in {"depends_on", "requires"} and dependency.component_key in accepted:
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
        for key in sorted(cyclic):
            accepted[key]["review_issues"].append({
                "key": "candidate_cycle:" + ":".join(sorted(cyclic)),
                "kind": "dependency_cycle",
                "title": "Cyclic hard dependency",
                "reason": "The proposed hard dependencies contain a cycle involving: " + ", ".join(sorted(cyclic)),
                "status": "open",
                "blocks_development": False,
            })

    known_targets = registry_keys | set(accepted)
    for key, item in accepted.items():
        raw = raw_by_key[key]
        for dependency in raw.dependencies:
            target = dependency.component_key
            if target == key or target not in known_targets:
                item["review_issues"].append({
                    "key": f"unresolved_dependency:{target}",
                    "kind": "unresolved_dependency",
                    "title": "Unresolved component dependency",
                    "reason": f"The proposed dependency '{target}' is not present in the validated component registry or project proposals.",
                    "status": "open",
                    "blocks_development": False,
                })
                review.append({
                    "title": item["label"],
                    "reason": f"Unresolved component dependency '{target}' needs developer review.",
                })
                continue
            if dependency.relationship_type in {"depends_on", "requires"} and (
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
    semantic_capabilities: list[dict] | None = None,
    include_registry_components: bool = True,
) -> tuple[bool, list[str]]:
    """Persist a deterministic logical architecture from current canonical requirements."""
    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == project.id)
    ).all()
    canonical_by_id = {row.id: row for row in requirements}
    excluded_ids = {row.id for row in requirements if row.disposition == "excluded"}
    req_by_identity: dict[str, list[Requirement]] = {}
    for row in requirements:
        identity = row.identity_key or requirement_identity(row.title)
        req_by_identity.setdefault(identity, []).append(row)
    req_by_id = {row.id: row for row in requirements}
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
            "kind": row.kind,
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
        and entity_role(item) == "functional_requirement"
    ]
    derived_requirements = [
        row for row in requirements
        if row.applicability == "applicable" and row.disposition not in {"excluded", "conflicting"}
    ]
    capability_keys = capabilities_for_requirements(active_evidence) | {
        key for row in derived_requirements for key in (row.active_parent_capability_keys or [])
    }
    semantic_by_key = {item["key"]: item for item in (semantic_capabilities or [])}
    active_requirement_ids = {
        row.id for row in requirements
        if row.applicability == "applicable"
        and row.disposition not in {"excluded", "conflicting"}
        and row.status != "missing"
    }
    # Preserve validated semantic proposals across later source analyses while their
    # supporting requirements remain in scope. The registry remains authoritative for
    # component triggers; project-scoped capabilities never mutate it.
    for row in db.scalars(
        select(ProjectCapability).where(ProjectCapability.project_id == project.id)
    ).all():
        if row.provenance.startswith("ai_"):
            supported = set(row.requirement_ids or []) & active_requirement_ids
            if supported and row.review_state != "rejected":
                capability_keys.add(row.capability_key)
                if row.capability_key not in semantic_by_key:
                    semantic_by_key[row.capability_key] = {
                        "key": row.capability_key,
                        "label": row.label or row.capability_key.replace("_", " ").title(),
                        "description": row.description,
                        "requirement_ids": sorted(supported),
                        "decision_proposals": row.decision_proposals or [],
                        "evidence": row.evidence or [],
                        "provenance": row.provenance,
                        "review_state": row.review_state,
                    }
    capability_keys.update(
        key for key, item in semantic_by_key.items()
        if item.get("review_state") != "rejected"
    )
    requirement_ids_by_capability: dict[str, list[str]] = {key: [] for key in capability_keys}
    # Keep the trace from a normalized capability to every supporting canonical requirement.
    for item in active_evidence:
        for key in capability_keys_for_requirement(item):
            if key in requirement_ids_by_capability:
                requirement_ids_by_capability[key].append(item["id"])
    for row in derived_requirements:
        for key in row.active_parent_capability_keys or []:
            if key in requirement_ids_by_capability:
                requirement_ids_by_capability[key].append(row.id)
    for key, semantic in semantic_by_key.items():
        requirement_ids_by_capability.setdefault(key, [])
        requirement_ids_by_capability[key] = sorted(
            set(requirement_ids_by_capability[key])
            | set(semantic.get("requirement_ids", []))
        )

    existing_capabilities = {
        row.capability_key: row for row in db.scalars(
            select(ProjectCapability).where(ProjectCapability.project_id == project.id)
        ).all()
    }
    changed_ids: list[str] = []
    for row in existing_capabilities.values():
        active = row.capability_key in capability_keys
        if row.provenance.startswith("ai_"):
            active = active and row.review_state != "rejected"
        if row.active != active:
            row.active = active
            changed_ids.append(row.id)
    for key in sorted(capability_keys):
        ids = sorted(set(requirement_ids_by_capability[key]))
        row = existing_capabilities.get(key)
        semantic = semantic_by_key.get(key)
        display_label = semantic["label"] if semantic else key.replace("_", " ").title()
        display_description = semantic.get("description", "") if semantic else ""
        support_ids = sorted(set(ids) | set(semantic.get("requirement_ids", []) if semantic else []))
        if row is None:
            row = ProjectCapability(
                project_id=project.id,
                capability_key=key,
                label=display_label,
                description=display_description,
                evidence=semantic.get("evidence", []) if semantic else [],
                requirement_ids=support_ids,
                decision_proposals=semantic.get("decision_proposals", []) if semantic else [],
                provenance=semantic.get("provenance", "evidence") if semantic else "evidence",
                review_state=semantic.get("review_state", "clear") if semantic else "clear",
            )
            db.add(row)
            db.flush()
            existing_capabilities[key] = row
            changed_ids.append(row.id)
        elif (
            not row.active
            or sorted(row.requirement_ids or []) != support_ids
            or (
                semantic
                and sorted(set(row.decision_proposals or []))
                != sorted(set(semantic.get("decision_proposals", [])))
            )
            or (semantic and (
                row.label != display_label
                or row.description != display_description
                or row.evidence != semantic.get("evidence", [])
                or row.provenance != semantic.get("provenance")
                or row.review_state != semantic.get("review_state")
            ))
        ):
            row.requirement_ids = support_ids
            # Reanalysis can rediscover the same semantic candidate, but only a
            # developer may reverse a rejection. Keep the proposal inactive even
            # while refreshing its historical support links.
            row.active = not (
                row.provenance.startswith("ai_") and row.review_state == "rejected"
            )
            if semantic:
                row.decision_proposals = sorted(set(semantic.get("decision_proposals", [])))
                reviewed = row.review_state in {"approved", "rejected"}
                if not reviewed:
                    row.label = display_label
                    row.description = display_description
                existing_evidence = {
                    (entry.get("source_id"), entry.get("quote")): entry
                    for entry in (row.evidence or [])
                }
                existing_evidence.update({
                    (entry.get("source_id"), entry.get("quote")): entry
                    for entry in semantic.get("evidence", [])
                })
                row.evidence = list(existing_evidence.values())
                row.provenance = semantic.get("provenance", row.provenance)
                # A human review decision is durable across repeated analysis.
                if row.review_state not in {"approved", "rejected"}:
                    row.review_state = semantic.get("review_state", row.review_state)
            changed_ids.append(row.id)

    def contains_context(items: list[dict], terms: list[str]) -> bool:
        text = " ".join(
            str(evidence.get("quote", ""))
            for item in items for evidence in item["evidence"]
            if isinstance(evidence, dict) and evidence.get("verified", True)
        ).casefold()
        return any(re.search(rf"(?<!\w){re.escape(term.casefold())}(?!\w)", text) for term in terms)

    contextual_evidence = [
        item for item in requirement_data
        if item["applicability"] == "applicable"
        and item["disposition"] not in {"excluded", "conflicting"}
        and item["status"] in {"confirmed", "unclear"}
    ]
    definitions = {}
    inferred_keys: set[str] = set()
    for definition in COMPONENT_REGISTRY.components if include_registry_components else []:
        direct = bool(capability_keys.intersection(definition.trigger_capabilities))
        domain = bool(domain_keys.intersection(definition.trigger_domains) and active_evidence)
        inferred = bool(definition.inferred_from_all) and set(definition.inferred_from_all) <= capability_keys
        if definition.context_terms:
            domain = domain and contains_context(active_evidence, definition.context_terms)
            inferred = inferred and contains_context(contextual_evidence, definition.context_terms)
        if direct or domain or inferred:
            definitions[definition.key] = definition
            if inferred and not direct and not domain:
                inferred_keys.add(definition.key)
    definitions_by_key = {
        item.key: item for item in COMPONENT_REGISTRY.components
    } if include_registry_components else {}
    pending_components = list(definitions.values())
    while pending_components:
        current = pending_components.pop()
        for prerequisite in current.depends_on:
            if prerequisite not in definitions and prerequisite in definitions_by_key:
                definitions[prerequisite] = definitions_by_key[prerequisite]
                pending_components.append(definitions_by_key[prerequisite])
    existing_components = {
        row.component_key: row for row in db.scalars(
            select(ArchitectureComponent).where(ArchitectureComponent.project_id == project.id)
        ).all()
    }
    component_requirement_ids: dict[str, set[str]] = {key: set() for key in definitions}
    for key, definition in definitions.items():
        for capability in definition.trigger_capabilities:
            component_requirement_ids[key].update(requirement_ids_by_capability.get(capability, []))
        if key in inferred_keys:
            for capability in definition.inferred_from_all:
                component_requirement_ids[key].update(requirement_ids_by_capability.get(capability, []))
        if not component_requirement_ids[key] and domain_keys.intersection(definition.trigger_domains):
            component_requirement_ids[key].update(item["id"] for item in active_evidence)
        for identity in definition.blocked_by_requirement_identities:
            component_requirement_ids[key].update(
                row.id for row in req_by_identity.get(identity, [])
                if row.applicability == "applicable" and row.disposition != "excluded"
            )
        for identity in definition.related_decision_identities:
            component_requirement_ids[key].update(
                row.id for row in req_by_identity.get(requirement_identity(identity), [])
                if row.applicability == "applicable" and row.disposition != "excluded"
            )
        row = existing_components.get(key)
        if row is None:
            row = ArchitectureComponent(
                project_id=project.id, component_key=key, label=definition.label,
                description=definition.description, category=definition.category,
                requirement_ids=sorted(component_requirement_ids[key]),
                active_requirement_ids=sorted(component_requirement_ids[key]),
                applicability="conditional" if key in inferred_keys else "applicable",
                review_issues=[],
            )
            db.add(row)
            db.flush()
            existing_components[key] = row
            changed_ids.append(row.id)
        else:
            desired_ids = sorted(component_requirement_ids[key])
            applicability = "conditional" if key in inferred_keys else "applicable"
            if not row.manually_reviewed and row.applicability != applicability:
                row.applicability = applicability
                changed_ids.append(row.id)
            if not row.active or row.active_requirement_ids != desired_ids:
                row.active = True
                row.active_requirement_ids = desired_ids
                row.requirement_ids = sorted(set(row.requirement_ids or []) | set(desired_ids))
                changed_ids.append(row.id)
            # Reviewed labels/descriptions are human decisions and survive registry refresh.
            elif not row.manually_reviewed:
                row.label = definition.label
                row.description = definition.description
                row.category = definition.category
    custom_rows: dict[str, ArchitectureComponent] = {}
    refreshed_custom_ids: set[str] = set()
    reviewable_component_candidates = [
        item for item in component_candidates or []
        if not excluded_ids.intersection(item["requirement_ids"])
    ]
    for candidate in reviewable_component_candidates:
        key = f"custom_{candidate['key']}"
        row = existing_components.get(key)
        if row is None:
            row = ArchitectureComponent(
                project_id=project.id,
                component_key=key,
                label=candidate["label"],
                description=candidate["description"],
                category=candidate["category"],
                applicability="conditional",
                evidence=candidate["evidence"],
                status="proposed",
                provenance="ai",
                manually_reviewed=False,
                active=True,
                requirement_ids=candidate["requirement_ids"],
                active_requirement_ids=candidate["requirement_ids"],
                review_issues=candidate.get("review_issues", []),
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
                desired_active_ids = sorted(set(candidate["requirement_ids"]))
                if row.active_requirement_ids != desired_active_ids:
                    row.active_requirement_ids = desired_active_ids
                    changed_ids.append(row.id)
                row.requirement_ids = sorted(set(row.requirement_ids or []) | set(desired_active_ids))
                old_issues = {issue.get("key"): issue for issue in (row.review_issues or [])}
                new_issues = []
                for issue in candidate.get("review_issues", []):
                    prior = old_issues.get(issue.get("key"), {})
                    new_issues.append({
                        **issue,
                        "status": prior.get("status", issue.get("status", "open")),
                        "blocks_development": prior.get("blocks_development", issue.get("blocks_development", True)),
                    })
                if row.review_issues != new_issues:
                    row.review_issues = new_issues
                    changed_ids.append(row.id)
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
        if not valid_component_label(row.label):
            if row.active:
                row.active = False
                changed_ids.append(row.id)
            continue
        if row.provenance == "ai":
            support = row.active_requirement_ids or row.requirement_ids or []
            if excluded_ids.intersection(support):
                # Keep the original support available for review. Dropping only
                # the excluded ID would reactivate a mixed proposal next refresh.
                if row.active:
                    row.active = False
                    changed_ids.append(row.id)
                continue
            active_support = any(
                requirement_id in canonical_by_id
                and canonical_by_id[requirement_id].applicability == "applicable"
                and canonical_by_id[requirement_id].disposition not in {"excluded", "conflicting"}
                for requirement_id in (row.active_requirement_ids or row.requirement_ids or [])
            )
            should_be_active = active_support and row.status != "rejected"
            if row.active != should_be_active:
                row.active = should_be_active
                changed_ids.append(row.id)
            currently_supported = sorted(
                requirement_id for requirement_id in (row.active_requirement_ids or row.requirement_ids or [])
                if requirement_id in canonical_by_id
                and canonical_by_id[requirement_id].applicability == "applicable"
                and canonical_by_id[requirement_id].disposition not in {"excluded", "conflicting"}
            )
            if currently_supported != sorted(row.active_requirement_ids or []):
                row.active_requirement_ids = currently_supported
                changed_ids.append(row.id)
        if (
            key not in definitions
            and row.provenance == "registry"
            and row.active
            and not row.manually_reviewed
        ):
            row.active = False
            row.active_requirement_ids = []
            changed_ids.append(row.id)

    edge_values: dict[tuple, dict] = {}
    for key, ids in requirement_ids_by_capability.items():
        capability = existing_capabilities[key]
        if not capability.active:
            continue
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
        for requirement_id in component.active_requirement_ids or []:
            requirement = req_by_id.get(requirement_id)
            if not requirement or requirement.status != "confirmed" or requirement.kind == "decision":
                continue
            edge = {
                "source_type": "requirement", "source_id": requirement_id,
                "target_type": "component", "target_id": component.id,
                "relationship_type": "enables", "blocking": False,
                "explanation": "This functional requirement supports the logical component.",
                "provenance": "registry",
            }
            edge_values[_edge_key(edge)] = edge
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

        for complexity in getattr(CAPABILITY_REGISTRY, "complexity_nodes", []):
            if key not in complexity.blocking_components:
                continue
            identity = requirement_identity(complexity.decision.identity)
            for requirement in req_by_identity.get(identity, []):
                if not _is_unresolved_prerequisite(requirement):
                    continue
                edge = {
                    "source_type": "requirement", "source_id": requirement.id,
                    "target_type": "component", "target_id": component.id,
                    "relationship_type": "blocks", "blocking": True,
                    "explanation": f"Resolve “{requirement.title}” before finalizing {component.label}.",
                    "provenance": "registry",
                }
                edge_values[_edge_key(edge)] = edge
    for candidate in component_candidates or []:
        component = custom_rows.get(candidate["key"])
        if not component or not component.active or component.status == "rejected":
            continue
        if not component.manually_reviewed:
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
                decision = req_by_id[requirement_id]
                if not explicit_prerequisite(component, SimpleNamespace(label=decision.title), [component]):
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
                issue = {
                    "key": f"unavailable_dependency:{dependency_key}",
                    "kind": "unresolved_dependency",
                    "title": "Required component is unavailable",
                    "reason": (
                        f"The proposed relationship points to '{dependency_key}', which is "
                        "inactive, rejected, or unavailable in the current project architecture."
                    ),
                    "status": "open",
                    "blocks_development": False,
                }
                issues = {item.get("key"): item for item in (component.review_issues or [])}
                if issues.get(issue["key"]) != issue:
                    issues[issue["key"]] = issue
                    component.review_issues = list(issues.values())
                    changed_ids.append(component.id)
                continue
            if component.manually_reviewed:
                continue
            hard_direction = dependency["relationship_type"] in {"depends_on", "requires", "optional_depends_on", "conditional_on"}
            support = [
                req_by_id[rid] for rid in set(component.active_requirement_ids or []) |
                set(target.active_requirement_ids or [])
                if rid in req_by_id and verified_requirement(req_by_id[rid])
            ]
            citations = [
                {"requirement_id": r.id, "evidence": r.evidence}
                for r in sorted(support, key=lambda r: r.id)
                if any(isinstance(e, dict) and e.get("verified")
                       and component.label.casefold() in e.get("quote", "").casefold()
                       and target.label.casefold() in e.get("quote", "").casefold()
                       for e in (r.evidence or []))
            ]
            if not citations:
                continue
            relationship_type = dependency["relationship_type"]
            if relationship_type in {"depends_on", "requires"} and (
                component.applicability != "applicable" or target.applicability != "applicable"
                or not explicit_prerequisite(component, target, support)
            ):
                relationship_type = "conditional_on"
            edge = {
                "source_type": "component", "source_id": target.id if hard_direction else component.id,
                "target_type": "component", "target_id": component.id if hard_direction else target.id,
                "relationship_type": relationship_type, "blocking": False,
                "explanation": dependency["explanation"], "provenance": "ai",
                "dependency_details": {
                    "kind": "hard" if relationship_type in {"depends_on", "requires"} else
                            "conditional" if relationship_type in {"conditional_on", "optional_depends_on"} else
                            "external" if relationship_type == "integrates_with" else
                            "data" if relationship_type in {"reads_from", "writes_to"} else "runtime",
                    "rule": "verified_semantic_proposal",
                    "requirement_ids": [c["requirement_id"] for c in citations],
                    "evidence": citations, "workflow_ids": [],
                },
            }
            edge_values[_edge_key(edge)] = edge
    for key, definition in definitions.items():
        component = existing_components[key]
        for identity in definition.related_decision_identities:
            for requirement in req_by_identity.get(requirement_identity(identity), []):
                if requirement.id not in (component.active_requirement_ids or []):
                    continue
                edge = {
                    "source_type": "requirement", "source_id": requirement.id,
                    "target_type": "component", "target_id": component.id,
                    "relationship_type": "enables", "blocking": False,
                    "explanation": f"This scope decision informs {component.label}.",
                    "provenance": "registry",
                }
                edge_values[_edge_key(edge)] = edge
        dependency_issues = [
            issue for issue in (component.review_issues or [])
            if issue.get("kind") != "missing_registry_dependency"
        ]
        prior_dependency_issues = {
            issue.get("key"): issue for issue in (component.review_issues or [])
        }
        prerequisites = [
            *definition.depends_on,
            *(key for key in definition.depends_on_when_present if key in definitions),
        ]
        for prerequisite in prerequisites:
            if prerequisite in definitions and existing_components[prerequisite].status != "rejected":
                parent = existing_components[prerequisite]
                edge = {
                    "source_type": "component", "source_id": parent.id,
                    "target_type": "component", "target_id": component.id,
                    "relationship_type": "depends_on", "blocking": False,
                    "explanation": f"{definition.label} uses {parent.label} when both are in scope.", "provenance": "registry",
                }
                edge_values[_edge_key(edge)] = edge
            else:
                reason = (
                    f"{definition.label} requires '{prerequisite}', but that component was rejected."
                    if prerequisite in definitions and existing_components[prerequisite].status == "rejected"
                    else f"{definition.label} requires '{prerequisite}', but that component is not currently in the applicable project architecture."
                )
                issue = {
                    "key": f"missing_registry_dependency:{prerequisite}",
                    "kind": "missing_registry_dependency",
                    "title": "Required component is not active",
                    "reason": reason,
                    "status": "open",
                    "blocks_development": True,
                }
                prior = prior_dependency_issues.get(issue["key"], {})
                dependency_issues.append({
                    **issue,
                    "status": prior.get("status", issue["status"]),
                    "blocks_development": prior.get("blocks_development", issue["blocks_development"]),
                })
        if dependency_issues != (component.review_issues or []):
            component.review_issues = dependency_issues
            changed_ids.append(component.id)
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

    workflows = db.scalars(select(ProjectWorkflow).where(ProjectWorkflow.project_id == project.id)).all()
    for edge in dependency_edges(
        definitions, existing_components, requirements, existing_capabilities.values(), workflows
    ):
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
    component_by_id = {row.id: row for row in existing_components.values()}
    unavailable_dependencies: dict[str, list[dict]] = {}
    for edge in existing_edges:
        if not edge.active:
            continue
        if not (
        edge.relationship_type in {"depends_on", "requires"}
            and edge.source_type == edge.target_type == "component"
            and edge.target_id in active_component_ids
            and edge.source_id not in active_component_ids
        ):
            continue
        source = component_by_id[edge.target_id]
        target = component_by_id.get(edge.source_id)
        target_name = target.label if target else edge.source_id
        issue = {
            "key": f"persisted_dependency:{edge.source_id}",
            "kind": "unresolved_dependency",
            "title": "Hard prerequisite is unavailable",
            "reason": f"{source.label} depends on {target_name}, which is inactive or rejected.",
            "status": "open",
            "blocks_development": True,
        }
        prior = next((item for item in (source.review_issues or []) if item.get("key") == issue["key"]), {})
        unavailable_dependencies.setdefault(source.id, []).append({
            **issue,
            "status": prior.get("status", issue["status"]),
            "blocks_development": prior.get("blocks_development", issue["blocks_development"]),
        })
    for component in existing_components.values():
        issues = [
            issue for issue in (component.review_issues or [])
            if not issue.get("key", "").startswith("persisted_dependency:")
        ] + unavailable_dependencies.get(component.id, [])
        if issues != (component.review_issues or []):
            component.review_issues = issues
            changed_ids.append(component.id)
    for row in existing_edges:
        if not row.active:
            continue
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
        preserved = {
            field: getattr(row, field)
            for field in (
                "source_type", "source_id", "target_type", "target_id",
                "relationship_type", "blocking", "explanation", "provenance", "dependency_details",
            )
        }
        if row.source_type == row.target_type == "component":
            source, target = component_by_id[row.source_id], component_by_id[row.target_id]
            support = [
                req_by_id[rid] for rid in set(source.active_requirement_ids or [])
                | set(target.active_requirement_ids or [])
                if rid in req_by_id and verified_requirement(req_by_id[rid])
            ]
            citations = [
                {"requirement_id": r.id, "evidence": r.evidence} for r in sorted(support, key=lambda r: r.id)
                if any(isinstance(e, dict) and e.get("verified")
                       and source.label.casefold() in e.get("quote", "").casefold()
                       and target.label.casefold() in e.get("quote", "").casefold()
                       for e in (r.evidence or []))
            ]
            if not citations:
                continue
            preserved["dependency_details"] = {
                **(row.dependency_details or {}), "requirement_ids": [c["requirement_id"] for c in citations],
                "evidence": citations,
            }
        if row.relationship_type in {"depends_on", "requires"} and row.source_type == row.target_type == "component":
            prerequisite, dependent = component_by_id[row.source_id], component_by_id[row.target_id]
            support = [req_by_id[rid] for rid in set(dependent.active_requirement_ids or []) |
                       set(prerequisite.active_requirement_ids or [])
                       if rid in req_by_id and verified_requirement(req_by_id[rid])]
            if not explicit_prerequisite(dependent, prerequisite, support):
                preserved["relationship_type"] = "conditional_on"
                preserved["dependency_details"] = {"kind": "conditional", "applicability": "unverified"}
        edge_values[_edge_key(preserved)] = preserved
    cycle_edges = cyclic_hard_edges(edge_values.values())
    cycle_nodes = {node for pair in cycle_edges for node in pair}
    if cycle_nodes:
        # Do not persist an invalid hard-prerequisite cycle as if it were usable architecture.
        edge_values = {
            key: edge for key, edge in edge_values.items()
            if not (edge.get("source_type") == edge.get("target_type") == "component"
                    and edge.get("relationship_type") in {"depends_on", "requires"}
                    and (edge["source_id"], edge["target_id"]) in cycle_edges)
        }
    for row in existing_components.values():
        if row.id in cycle_nodes:
            issues = [issue for issue in (row.review_issues or []) if issue.get("kind") != "dependency_cycle"]
            issue = {
                "key": "project_dependency_cycle",
                "kind": "dependency_cycle",
                "title": "Cyclic hard dependency",
                "reason": "This component participates in a hard prerequisite cycle in the complete project graph.",
                "status": "open",
                "blocks_development": True,
            }
            prior_issue = next((item for item in (row.review_issues or []) if item.get("key") == issue["key"]), {})
            issues.append({
                **issue,
                "status": prior_issue.get("status", issue["status"]),
                "blocks_development": prior_issue.get("blocks_development", issue["blocks_development"]),
            })
        else:
            issues = [issue for issue in (row.review_issues or []) if issue.get("kind") != "dependency_cycle"]
        if issues != (row.review_issues or []):
            row.review_issues = issues
            changed_ids.append(row.id)
    current_by_key = {_edge_key(row.__dict__): row for row in existing_edges}
    wanted_keys = set(edge_values)
    def remember(row):
        row.revision_history = [*(row.revision_history or []), {
            "active": row.active, "explanation": row.explanation,
            "provenance": row.provenance, "dependency_details": row.dependency_details or {},
        }]

    for key, row in current_by_key.items():
        if key not in wanted_keys and row.active:
            remember(row)
            row.active = False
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
        elif not row.active or any(getattr(row, field) != edge[field] for field in edge if field not in {"source_type", "source_id", "target_type", "target_id", "relationship_type"}):
            remember(row)
            row.active = True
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

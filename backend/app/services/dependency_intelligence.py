"""Evidence-scoped dependency matching and shared graph projections."""

import re
from collections import defaultdict, deque

HARD_TYPES = {"depends_on", "requires"}
COMPONENT_TYPES = HARD_TYPES | {
    "optional_depends_on", "conditional_on", "communicates_with",
    "reads_from", "writes_to", "integrates_with",
}
RULES = {
    "read": ("provide_data", "reads_from", "data", "reads"),
    "write": ("provide_data", "writes_to", "data", "writes to"),
    "call": ("provide_service", "communicates_with", "runtime", "calls"),
    "integrate": ("provide_external", "integrates_with", "external", "integrates with"),
    "require": ("provide_service", "conditional_on", "conditional", "may require"),
}
EXPLICIT_ACTIONS = {
    "reads from": ("reads_from", "data"),
    "writes to": ("writes_to", "data"),
    "calls": ("communicates_with", "runtime"),
    "integrates with": ("integrates_with", "external"),
}


def verified_requirement(row) -> bool:
    return bool(
        row and row.applicability == "applicable"
        and row.disposition == "included" and row.status == "confirmed"
        and getattr(row, "origin", None) != "inferred"
        and getattr(row, "review_state", "clear") in {"clear", "approved"}
        and row.kind != "decision" and any(
            isinstance(e, dict) and e.get("verified", False) for e in (row.evidence or [])
        )
    )


def explicit_prerequisite(consumer, provider, requirements):
    """Recognize a narrowly stated prerequisite in verified source quotations."""
    pattern = re.compile(
        rf"\b{re.escape(consumer.label)}\s+(?:strictly\s+)?requires?\s+"
        rf"(?:the\s+)?{re.escape(provider.label)}\s+before\s+"
        rf"(?:development|implementation|coding|building|work)\b", re.IGNORECASE
    )
    return any(
        pattern.search(e.get("quote", ""))
        and not re.search(r"\b(if|unless|may|might|not|optional|when)\b", e.get("quote", ""), re.IGNORECASE)
        for r in requirements for e in (r.evidence or [])
        if isinstance(e, dict) and e.get("verified", False)
    )


def conditional_prerequisite(consumer, provider, requirements):
    pattern = re.compile(
        rf"\b{re.escape(consumer.label)}\s+(?:(?:may|might)\s+)?requires?\s+"
        rf"(?:the\s+)?{re.escape(provider.label)}\s+before\s+"
        rf"(?:development|implementation|coding|building|work)\b", re.IGNORECASE
    )
    return any(
        pattern.search(e.get("quote", ""))
        and re.search(r"\b(if|unless|may|might|optional|when)\b", e.get("quote", ""), re.IGNORECASE)
        and not re.search(r"\b(not|never)\b", e.get("quote", ""), re.IGNORECASE)
        for r in requirements for e in (r.evidence or [])
        if isinstance(e, dict) and e.get("verified", False)
    )


def dependency_edges(definitions, components, requirements, capabilities, workflows):
    """Match complementary contracts using current, verified endpoint support.

    Providers and consumers declare responsibilities independently. An absent
    provider or an unsupported endpoint never creates a relationship.
    """
    reqs = {r.id: r for r in requirements if verified_requirement(r)}
    cap_support = {
        c.capability_key: set(c.requirement_ids or []) & reqs.keys()
        for c in capabilities if c.active and c.review_state != "rejected"
    }
    endpoints = []
    for key, definition in definitions.items():
        component = components.get(key)
        if not component or not component.active or component.status == "rejected" or component.applicability == "not_applicable":
            continue
        support = set(component.active_requirement_ids or []) & reqs.keys()
        if not support:
            continue
        for port in definition.dependency_ports:
            ids = support
            if port.capabilities:
                ids = support & set().union(*(cap_support.get(c, set()) for c in port.capabilities))
            if ids:
                endpoints.append((component, port, ids))

    accepted_workflows = sorted((
        w for w in workflows if w.review_state in {"clear", "approved", "accepted"}
        and not w.uncertainty_reason
    ), key=lambda w: w.id)
    result = {}
    for consumer, port, consumer_ids in endpoints:
        if port.operation not in RULES:
            continue
        provider_op, rel, kind, verb = RULES[port.operation]
        for provider, offered, provider_ids in endpoints:
            if consumer.id == provider.id or offered.operation != provider_op or offered.subject != port.subject:
                continue
            conditional = (port.conditional or offered.conditional
                           or consumer.applicability == "conditional"
                           or provider.applicability == "conditional")
            actual_type = rel
            actual_kind = kind
            if (port.operation == "require" and not conditional
                    and consumer.applicability == provider.applicability == "applicable"
                    and explicit_prerequisite(consumer, provider, [reqs[r] for r in consumer_ids | provider_ids])):
                actual_type, actual_kind, conditional = "depends_on", "hard", False
            # Conditional and hard arrows point from prerequisite to dependent.
            source, target = (provider, consumer) if actual_type == "conditional_on" else (consumer, provider)
            ids = sorted(consumer_ids | provider_ids)
            workflow_ids = sorted(
                w.id for w in accepted_workflows
                if consumer_ids.intersection(w.related_requirement_ids or [])
                and provider_ids.intersection(w.related_requirement_ids or [])
            )
            evidence = [
                {"requirement_id": rid, "evidence": reqs[rid].evidence}
                for rid in ids
            ]
            subject = port.subject.replace("_", " ")
            explanation = (
                f"{consumer.label} {verb} {provider.label} for {subject}."
                if not conditional else
                f"{consumer.label} may depend on {provider.label} for {subject} if the scope is confirmed."
            )
            edge = {
                "source_type": "component", "source_id": source.id,
                "target_type": "component", "target_id": target.id,
                "relationship_type": actual_type, "blocking": False,
                "explanation": explanation, "provenance": "registry",
                "dependency_details": {
                    "kind": actual_kind, "rule": f"{port.operation}:{provider_op}:{port.subject}",
                    "subject": port.subject, "requirement_ids": ids,
                    "workflow_ids": workflow_ids, "evidence": evidence,
                    "applicability": "conditional" if conditional else "applicable",
                },
            }
            key = (source.id, target.id, actual_type)
            if key in result:
                # Keep all supporting evidence when multiple contracts yield the same edge.
                previous = result[key]
                details = previous["dependency_details"]
                details["rules"] = sorted(set(details.get("rules", [details["rule"]])) |
                                          {edge["dependency_details"]["rule"]})
                details["requirement_ids"] = sorted(set(details["requirement_ids"]) | set(ids))
                details["workflow_ids"] = sorted(set(details["workflow_ids"]) | set(workflow_ids))
                by_id = {e["requirement_id"]: e for e in details["evidence"] + evidence}
                details["evidence"] = [by_id[rid] for rid in sorted(by_id)]
            else:
                result[key] = edge
    # Explicit statements can describe novel relationships outside registry
    # contracts. Workflow text is usable only when its verified evidence links
    # requirements for both endpoints.
    scoped = []
    for component in components.values():
        support = set(component.active_requirement_ids or []) & reqs.keys()
        if (support and component.active and component.status != "rejected"
                and component.applicability == "applicable"):
            scoped.append((component, support))
    for consumer, consumer_ids in scoped:
        for provider, provider_ids in scoped:
            if consumer.id == provider.id:
                continue
            ids = consumer_ids | provider_ids
            linked = [w for w in accepted_workflows
                      if consumer_ids.intersection(w.related_requirement_ids or [])
                      and provider_ids.intersection(w.related_requirement_ids or [])]
            quotes = [e for rid in sorted(ids) for e in (reqs[rid].evidence or [])
                      if isinstance(e, dict) and e.get("verified")]
            quotes += [e for w in linked for e in (w.evidence or [])
                       if isinstance(e, dict) and e.get("verified")]
            for verb, (rel, kind) in EXPLICIT_ACTIONS.items():
                pattern = re.compile(rf"\b{re.escape(consumer.label)}\s+{verb}\s+(?:the\s+)?"
                                     rf"{re.escape(provider.label)}\b", re.IGNORECASE)
                matching = [e for e in quotes if pattern.search(e.get("quote", ""))
                            and not re.search(r"\b(not|never|may|might|unless|if)\b", e.get("quote", ""), re.IGNORECASE)]
                if not matching:
                    continue
                key = (consumer.id, provider.id, rel)
                if key not in result:
                    result[key] = {
                        "source_type": "component", "source_id": consumer.id,
                        "target_type": "component", "target_id": provider.id,
                        "relationship_type": rel, "blocking": False,
                        "explanation": f"{consumer.label} {verb} {provider.label}, as stated in project evidence.",
                        "provenance": "evidence",
                        "dependency_details": {
                            "kind": kind, "rule": f"explicit:{rel}", "applicability": "applicable",
                            "requirement_ids": sorted(ids), "workflow_ids": sorted(w.id for w in linked),
                            "evidence": [{"requirement_id": rid, "evidence": reqs[rid].evidence}
                                         for rid in sorted(ids)],
                            "relationship_evidence": matching,
                        },
                    }
            support = [reqs[r] for r in ids]
            hard = explicit_prerequisite(consumer, provider, support)
            conditional = conditional_prerequisite(consumer, provider, support)
            if hard or conditional:
                rel = "depends_on" if hard else "conditional_on"
                key = (provider.id, consumer.id, rel)
                if key not in result:
                    result[key] = {
                        "source_type": "component", "source_id": provider.id,
                        "target_type": "component", "target_id": consumer.id,
                        "relationship_type": rel, "blocking": False,
                        "explanation": (f"{consumer.label} requires {provider.label} before development can proceed."
                                        if hard else f"{consumer.label} may require {provider.label} before development, subject to scope."),
                        "provenance": "evidence",
                        "dependency_details": {
                            "kind": "hard" if hard else "conditional", "rule": "explicit:prerequisite",
                            "applicability": "applicable" if hard else "conditional",
                            "requirement_ids": sorted(ids), "workflow_ids": sorted(w.id for w in linked),
                            "evidence": [{"requirement_id": rid, "evidence": reqs[rid].evidence}
                                         for rid in sorted(ids)],
                        },
                    }
    return list(result.values())


def hard_adjacency(edges, active_ids):
    """Hard edges are prerequisite -> dependent throughout the application."""
    adjacency = defaultdict(set)
    for edge in edges:
        details = edge.get("dependency_details") or {}
        hard = edge.get("relationship_type") in HARD_TYPES and details.get("applicability", "applicable") == "applicable"
        hard = hard or (edge.get("relationship_type") == "conditional_on"
                        and details.get("kind") == "hard" and details.get("applicability") == "applicable")
        if (edge.get("source_type") == edge.get("target_type") == "component"
                and hard
                and edge["source_id"] in active_ids and edge["target_id"] in active_ids):
            adjacency[edge["source_id"]].add(edge["target_id"])
    return adjacency


def cyclic_hard_edges(edges):
    """Identify edges on cycles without removing links between separate cycles."""
    edges = list(edges)
    ids = {e[k] for e in edges for k in ("source_id", "target_id")}
    adjacency = hard_adjacency(edges, ids)
    result = set()
    for source, targets in adjacency.items():
        for target in targets:
            queue, seen = [target], set()
            while queue:
                current = queue.pop()
                if current == source:
                    result.add((source, target))
                    break
                if current not in seen:
                    seen.add(current)
                    queue.extend(adjacency.get(current, ()))
    return result


def dependency_view(nodes, edges):
    """Connected groups include contextual edges. Only hard edges drive readiness."""
    ids = set(nodes)
    adjacency = defaultdict(set)
    for edge in edges:
        a, b = edge["source_id"], edge["target_id"]
        if (edge["source_type"] == edge["target_type"] == "component"
                and edge["relationship_type"] in COMPONENT_TYPES and a in ids and b in ids and a != b):
            adjacency[a].add(b)
            adjacency[b].add(a)
    seen = set()
    chains = []
    for root in sorted(adjacency):
        if root in seen:
            continue
        queue = deque([root])
        group = set()
        while queue:
            current = queue.popleft()
            if current in group:
                continue
            group.add(current)
            queue.extend(adjacency[current] - group)
        seen.update(group)
        chains.append(sorted(group))
    return {"connected_groups": chains, "independent_component_ids": sorted(ids - seen)}

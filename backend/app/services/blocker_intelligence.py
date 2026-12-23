"""Project blocker projection from reconciled decisions and typed dependencies."""

from collections import defaultdict, deque
from uuid import NAMESPACE_URL, uuid5

from app.engines import requirement_identity
from app.services.dependency_intelligence import hard_adjacency


def blocker_projection(project_id, revision, requirements, components, capabilities,
                       definitions, edges, questions):
    """Return roots, affected paths and readiness overrides for one revision."""
    reqs = {r.id: r for r in requirements}
    components = {c.id: c for c in components if c.active and c.status != "rejected"
                  and c.applicability != "not_applicable"}
    active_caps = {c.capability_key for c in capabilities if c.active and c.review_state != "rejected"}
    roots = {}

    def add(row, component_id, *, activity, category, scope, conditional=False):
        if component_id not in components:
            return
        if row.disposition == "conflicting":
            category = "conflict"
        elif row.decision_owner == "external_stakeholder":
            category = "external"
        elif row.decision_owner == "developer" and category == "client_decision":
            category = "technical"
        key = row.id
        unresolved = (row.status != "confirmed" or row.review_state != "clear"
                      or row.disposition in {"uncertain", "conflicting"})
        if row.kind == "decision" and row.decision_owner != "developer":
            verified = any(isinstance(e, dict) and e.get("verified") for e in (row.evidence or []))
            unresolved = unresolved or not (verified or getattr(row, "canonical_value", None) is not None)
        state = ("resolved" if row.disposition == "excluded" or row.applicability == "not_applicable"
                 or not unresolved else "conditional" if conditional or row.applicability != "applicable"
                 or components[component_id].applicability == "conditional"
                 or scope == "activity" and components[component_id].applicability == "undecided" else "active")
        root = roots.setdefault(key, {
            "id": str(uuid5(NAMESPACE_URL, f"briefready:{project_id}:blocker:{key}")),
            "project_id": project_id, "project_revision": revision,
            "requirement_id": key, "title": row.title, "category": category,
            "severity": row.importance, "owner": row.decision_owner,
            "state": state, "explanation": f"{activity} requires a resolved decision on {row.title}.",
            "resolution_condition": f"Confirm {row.title} and resolve any conflicting evidence.",
            "evidence": row.evidence or [],
            "resolution_evidence": (row.evidence or []) if state == "resolved" else [],
            "questions": [] if row.decision_owner in {"developer", "external_stakeholder"} else questions.get(key, []),
            "direct_components": {},
        })
        if category == "conflict":
            root["category"] = category
        # A verified explicit component constraint takes precedence over an activity.
        if scope == "component" or component_id not in root["direct_components"]:
            root["direct_components"][component_id] = {"activity": activity, "scope": scope, "state": state}
        states = {item["state"] for item in root["direct_components"].values()}
        root["state"] = "active" if "active" in states else "conditional" if "conditional" in states else "resolved"

    by_identity = defaultdict(list)
    for row in requirements:
        by_identity[requirement_identity(row.identity_key or row.title)].append(row)
    slot_capabilities = defaultdict(set)
    for cap_key in active_caps:
        for slot in definitions.get(cap_key, []):
            slot_capabilities[requirement_identity(slot.identity)].add(cap_key)
    for cap in capabilities:
        if cap.capability_key not in active_caps:
            continue
        # Registry activity policies identify the affected capability and scope.
        for slot in definitions.get(cap.capability_key, []):
            if not slot.blocking_activity:
                continue
            identity = requirement_identity(slot.identity)
            for row in by_identity.get(identity, []):
                active_parents = row.active_parent_capability_keys or []
                historical_parents = getattr(row, "parent_capability_keys", None) or []
                # Older records can lack both parent fields. Recover only a unique
                # registry match among capabilities already active in this project.
                legacy_match = (not active_parents and not historical_parents
                                and slot_capabilities[identity] == {cap.capability_key})
                if row.kind != "decision" or not (cap.capability_key in active_parents or legacy_match):
                    continue
                for component in components.values():
                    definition = definitions.get(("component", component.component_key))
                    if definition and (cap.capability_key in definition.trigger_capabilities
                                       or component.component_key in definitions.get(("targets", cap.capability_key), [])):
                        add(row, component.id, activity=slot.blocking_activity, category=slot.blocker_category,
                            scope="activity")

    # Explicit reconciled requirement-to-component constraints retain their scope.
    for edge in edges:
        if (edge["source_type"] != "requirement" or edge["target_type"] != "component"
                or edge["relationship_type"] not in {"blocks", "requires"}):
            continue
        row = reqs.get(edge["source_id"])
        if not row or row.applicability == "not_applicable" or row.disposition == "excluded":
            continue
        if edge["relationship_type"] in {"blocks", "requires"} or edge.get("blocking"):
            add(row, edge["target_id"], activity=f"Complete {components[edge['target_id']].label}"
                if edge["target_id"] in components else "Complete component",
                category="conflict" if row.disposition == "conflicting" else
                         "technical" if row.decision_owner == "developer" else
                         "external" if row.decision_owner == "external_stakeholder" else "client_decision",
                scope="component")
    for row in requirements:
        if row.disposition == "conflicting" and row.applicability == "applicable":
            for component in components.values():
                if row.id in set(component.active_requirement_ids or []) | set(component.requirement_ids or []):
                    add(row, component.id, activity=f"Resolve conflicting scope for {component.label}",
                        category="conflict", scope="component")

    adjacency = hard_adjacency(edges, set(components))
    affected, overrides = [], {}
    for key, root in sorted(roots.items()):
        direct = root["direct_components"]
        root["direct_component_ids"] = sorted(direct)
        root["affected_component_ids"] = []
        if root["state"] != "active":
            del root["direct_components"]
            continue
        queue = deque((cid, [cid]) for cid in sorted(direct) if direct[cid]["state"] == "active")
        visited = set()
        while queue:
            cid, path = queue.popleft()
            if cid in visited:
                continue
            visited.add(cid)
            root["affected_component_ids"].append(cid)
            activity = direct[path[0]]["activity"]
            scope = direct[path[0]]["scope"]
            propagated = len(path) > 1
            state = ("blocked" if propagated or scope == "component" else
                     "awaiting_developer_review" if root["owner"] == "developer" else "awaiting_clarification")
            priority = {"awaiting_developer_review": 1, "awaiting_clarification": 2, "blocked": 3}
            if priority[state] > priority.get(overrides.get(cid), 0):
                overrides[cid] = state
            affected.append({
                "id": root["id"], "root_id": root["id"], "component_id": cid,
                "requirement_id": key, "root_component_id": path[0] if propagated else None,
                "explanation": root["explanation"] + (
                    f" {components[cid].label} requires {components[path[0]].label}." if propagated else ""),
                "dependency_path": path, "questions": root["questions"],
                "classification": "propagated" if propagated else "root",
                "activity": activity, "category": root["category"], "severity": root["severity"],
                "state": "active", "owner": root["owner"], "evidence": root["evidence"],
                "resolution_condition": root["resolution_condition"],
            })
            queue.extend((child, [*path, child]) for child in sorted(adjacency.get(cid, ())) if child not in visited)
        root["affected_component_ids"].sort()
        del root["direct_components"]
    projected_roots = list(roots.values())
    # Explicit review constraints and unassessed hard prerequisites need review.
    for cid, component in sorted(components.items()):
        issues = [i for i in (component.review_issues or [])
                  if i.get("status", "open") == "open" and i.get("blocks_development", True)]
        explained = any(item["component_id"] == cid for item in affected)
        has_decision = any(cid in root["direct_component_ids"] for root in roots.values())
        if not issues and cid in adjacency and not component.active_requirement_ids and not explained and not has_decision:
            issues = [{"key": "unassessed", "reason": f"{component.label} is unassessed and is a hard prerequisite."}]
        for issue in issues:
            root_id = str(uuid5(NAMESPACE_URL, f"briefready:{project_id}:blocker:{cid}:{issue.get('key', 'review')}"))
            reason = issue.get("reason", "A required component review remains open.")
            root = {
                "id": root_id, "project_id": project_id, "project_revision": revision,
                "requirement_id": None, "root_component_id": cid, "title": issue.get("title", component.label),
                "category": "technical", "severity": "high", "owner": "developer", "state": "active",
                "explanation": reason, "resolution_condition": "Review and resolve the prerequisite component.",
                "evidence": component.evidence or [], "resolution_evidence": [], "questions": [],
                "direct_component_ids": [cid], "affected_component_ids": [],
            }
            queue = deque([(cid, [cid])])
            visited = set()
            while queue:
                target, path = queue.popleft()
                if target in visited:
                    continue
                visited.add(target)
                root["affected_component_ids"].append(target)
                if target != cid or issue.get("key") != "unassessed":
                    overrides[target] = "blocked"
                    affected.append({
                        "id": root_id, "root_id": root_id, "component_id": target,
                        "requirement_id": None, "root_component_id": cid, "dependency_path": path,
                        "explanation": reason, "questions": [], "classification": "root" if target == cid else "propagated",
                        "activity": f"Resolve {component.label}", "category": "technical", "severity": "high",
                        "state": "active", "owner": "developer", "evidence": root["evidence"],
                        "resolution_condition": root["resolution_condition"],
                    })
                queue.extend((child, [*path, child]) for child in sorted(adjacency.get(target, ())) if child not in visited)
            root["affected_component_ids"].sort()
            projected_roots.append(root)
    return projected_roots, affected, overrides

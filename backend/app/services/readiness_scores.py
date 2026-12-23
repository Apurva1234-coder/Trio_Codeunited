"""Explainable planning readiness derived from the authoritative project graph."""

from app.services.readiness import WEIGHTS


def readiness_scores(graph: dict, requirements: list) -> dict:
    by_id = {row.id: row for row in requirements}
    modules = []
    for node in graph["nodes"]:
        if (node["type"] != "component" or node.get("review_status") == "rejected"
                or node.get("applicability") == "not_applicable"):
            continue
        state = node.get("readiness_status", "unassessed")
        blocking_ids = {item.get("requirement_id") for item in graph["blockers"] if item["component_id"] == node["id"]}
        ids = {key for key in node.get("source_requirement_ids", [])
               if key not in by_id or getattr(by_id[key], "kind", "requirement") != "decision" or key in blocking_ids}
        reasons = []
        total = resolved = 0
        for key in sorted(ids):
            row = by_id.get(key)
            weight = WEIGHTS.get(row.importance, 2) if row else 2
            total += weight
            clear = bool(row and row.status == "confirmed" and row.review_state == "clear"
                         and row.applicability == "applicable" and row.disposition == "included"
                         and row.origin != "inferred")
            if clear:
                resolved += weight
            else:
                reasons.append(f"Requirement {row.title if row else key} needs confirmation or review.")
        blockers = [item["explanation"] for item in graph["blockers"] if item["component_id"] == node["id"]]
        reasons.extend(dict.fromkeys(blockers))
        reasons.extend(issue["reason"] for issue in node.get("review_issues", [])
                       if issue.get("status", "open") == "open" and issue.get("blocks_development", True))
        approved = node.get("review_status") == "approved"
        if not approved:
            reasons.append("Developer approval is pending.")
        if state == "blocked" or blockers:
            score = 0.0
            reasons.append("A blocking dependency or review issue prevents development.")
        elif not any(key in by_id for key in ids) or state == "unassessed":
            score = None
            reasons.append("No assessed supporting requirements are available.")
        else:
            score = round(100 * resolved / total * (1 if approved else 0.5), 1)
            if node.get("applicability") in {"conditional", "undecided"}:
                score = min(score, 50.0)
                reasons.append("Component applicability requires a developer decision.")
        if not reasons:
            reasons.append("Supporting requirements are confirmed and the module is approved.")
        modules.append({"id": node["id"], "label": node["label"], "status": state,
                        "score": score, "resolved_weight": resolved, "total_weight": total,
                        "approved": approved, "reasons": reasons})
    assessed = [item["score"] for item in modules if item["score"] is not None]
    return {"overall": round(sum(assessed) / len(assessed), 1) if assessed else None,
            "assessed_count": len(assessed), "module_count": len(modules), "modules": modules}

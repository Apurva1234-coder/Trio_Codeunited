"""Traceability projections of canonical decisions, evidence and blockers."""

import itertools
import json
from uuid import NAMESPACE_URL, uuid5


def trace_entities(project_id, requirements, questions, roots, affected=()):
    nodes, edges = {}, {}

    def identifier(kind, value):
        return str(uuid5(NAMESPACE_URL, f"briefready:{project_id}:{kind}:{value}"))

    def link(source, source_type, target, target_type, kind, explanation):
        key = identifier("trace", f"{source}:{target}:{kind}")
        edges[key] = {"id": key, "source": source, "source_type": source_type,
                      "target": target, "target_type": target_type, "type": kind,
                      "blocking": kind == "blocks", "explanation": explanation, "dependency_details": {}}

    requirement_ids = {row.id for row in requirements}
    for row in requirements:
        for evidence in row.evidence or []:
            if not isinstance(evidence, dict) or not evidence.get("quote"):
                continue
            identity = json.dumps([evidence.get("source_id"), evidence.get("start_offset"),
                                   evidence.get("end_offset"), evidence["quote"]], ensure_ascii=False)
            eid = identifier("evidence", identity)
            nodes[eid] = {"id": eid, "type": "evidence", "label": evidence["quote"][:80],
                          "status": "verified" if evidence.get("verified") else "unverified",
                          "description": evidence["quote"], "provenance": "source",
                          "evidence": [evidence], "source_requirement_ids": []}
            link(eid, "evidence", row.id, "requirement", "supports", "Source evidence for this requirement.")
    for question in questions:
        linked = sorted(set(question.related_requirement_ids or []) & requirement_ids)
        if not linked:
            continue
        nodes[question.id] = {"id": question.id, "type": "question", "label": question.text,
                              "status": "open", "description": question.text, "provenance": "questionnaire",
                              "source_requirement_ids": linked}
        for rid in linked:
            link(question.id, "question", rid, "requirement", "clarifies", "Question linked to this decision.")
    for root in roots:
        bid = root["id"]
        nodes[bid] = {"id": bid, "type": "blocker", "label": root["title"], "status": root["state"],
                      "description": root["explanation"], "provenance": "blocker intelligence",
                      "evidence": root["evidence"],
                      "source_requirement_ids": [root["requirement_id"]] if root["requirement_id"] else []}
        if root["requirement_id"]:
            link(root["requirement_id"], "requirement", bid, "blocker", "originates", "Decision behind this blocker.")
        for cid in root["direct_component_ids"]:
            link(bid, "blocker", cid, "component", "blocks" if root["state"] == "active" else "affects",
                 root["explanation"])
    # The displayed impact paths come from the same traversal that determines
    # readiness. Never infer propagation from a runtime or data relationship.
    for item in affected:
        path = item.get("dependency_path", [])
        for source, target in itertools.pairwise(path):
            link(source, "component", target, "component", "blocks", item["explanation"])
    return list(nodes.values()), list(edges.values())

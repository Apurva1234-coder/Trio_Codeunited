"""Group repeated reviews only when both verified evidence spans and decisions match."""
import json

from sqlalchemy import select

from app.models import Requirement, RequirementConflict


def conflict_signature(conflict, requirement):
    details = conflict.review_details or {}
    def spans(name):
        evidence = details.get(name) or []
        if not evidence or any(not e.get("verified") or not e.get("source_id")
                               or not isinstance(e.get("start_offset"), int)
                               or not isinstance(e.get("end_offset"), int)
                               or not e.get("quote") for e in evidence):
            return None
        return sorted((e["source_id"], e["start_offset"], e["end_offset"], e["quote"]) for e in evidence)
    previous, incoming = spans("previous_evidence"), spans("incoming_evidence")
    if not previous or not incoming or not details.get("previous_text") or not details.get("incoming_text"):
        return ("individual", conflict.id)
    return ("evidence", requirement.decision_owner, json.dumps([
        previous, incoming, details["previous_text"], details["incoming_text"],
    ], sort_keys=True))


def group_value(group, name):
    return next(((c.review_details or {})[name] for c, _ in group
                 if (c.review_details or {}).get(name) is not None), None)


def compatible(group, conflict):
    details = conflict.review_details or {}
    return all(details.get(name) is None or group_value(group, name) is None
               or details[name] == group_value(group, name)
               for name in ("previous_value", "incoming_value"))


def group_conflicts(pairs):
    groups = []
    for conflict, requirement in pairs:
        key = conflict_signature(conflict, requirement) if conflict.resolution_status == "open" else ("individual", conflict.id)
        match = next((g for k, g in groups if k == key and compatible(g, conflict)), None)
        if match is None:
            groups.append((key, [(conflict, requirement)]))
        else:
            match.append((conflict, requirement))
    return [g for _, g in groups]


def open_group(db, project_id, conflict, requirement):
    signature = conflict_signature(conflict, requirement)
    if signature[0] == "individual":
        return [(conflict, requirement)]
    pairs = db.execute(select(RequirementConflict, Requirement).join(Requirement).where(
        Requirement.project_id == project_id, RequirementConflict.resolution_status == "open"
    ).with_for_update()).all()
    return next((g for g in group_conflicts([(c, r) for c, r in pairs
                if conflict_signature(c, r) == signature]) if any(c.id == conflict.id for c, _ in g)),
                [(conflict, requirement)])

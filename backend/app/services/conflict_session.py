"""Expose project-scoped conflict reviews through the existing questionnaire session."""
from datetime import UTC, datetime
from collections import Counter
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.models import Requirement, RequirementConflict
from app.services.conflict_groups import group_conflicts, group_value, open_group


def question_id(conflict_id):
    return str(uuid5(NAMESPACE_URL, f"briefready:conflict-question:{conflict_id}"))


def session_conflicts(rows, projection, answers):
    """Detect a changed canonical choice without writing project state."""
    from app.services.adaptive_questioning.engine import normalize_answer
    by_id = {row.id: row for row in rows}
    conflicts, overrides = [], {}
    for q in projection["questions"]:
        ids = q.get("related_requirement_ids", [])
        row = by_id.get(ids[0]) if len(ids) == 1 else None
        if (not row or row.status != "confirmed" or row.decision_owner not in {"client", "joint"}
                or row.canonical_value is None or q["id"] not in answers):
            continue
        incoming = normalize_answer(q, answers[q["id"]])
        previous = row.canonical_value
        equal = (set(incoming) == set(previous) if isinstance(incoming, list) and isinstance(previous, list)
                 else incoming == previous)
        if incoming is None or equal:
            continue
        digest = sha256(json.dumps([previous, incoming], sort_keys=True).encode()).hexdigest()
        cid = str(uuid5(NAMESPACE_URL, f"briefready:session-conflict:{row.id}:{digest}"))
        raw = answers[q["id"]].get("value")
        selected = raw if isinstance(raw, list) else [raw]
        labels = [o["label"] for o in q.get("options", []) if o["value"] in selected]
        conflict = {"id": cid, "requirement_id": row.id, "previous_text": row.description or row.title,
                    "incoming_text": ", ".join(labels) or str(raw), "previous_value": previous,
                    "incoming_value": incoming, "original_question_id": q["id"],
                    "previous_evidence": list(row.evidence or [])}
        conflicts.append(conflict)
        choice = (answers.get(question_id(cid)) or {}).get("value")
        if choice in {"previous", "incoming"}:
            overrides[row.id] = conflict[f"{choice}_value"]
    return conflicts, overrides


def session_overrides(db, project_id, answers):
    """Apply a client's choice only to the temporary decision projection."""
    result = {}
    records = db.execute(select(RequirementConflict, Requirement).join(Requirement).where(
        Requirement.project_id == project_id, RequirementConflict.resolution_status == "open")).all()
    counts = Counter(row.id for _, row in records)
    for conflict, row in records:
        if counts[row.id] != 1 or row.decision_owner not in {"client", "joint"}:
            continue
        choice = (answers.get(question_id(conflict.id)) or {}).get("value")
        details = conflict.review_details or {}
        if choice in {"previous", "incoming"}:
            value = details.get("previous_value" if choice == "previous" else "incoming_value")
            if value is not None:
                result[row.id] = value
    return result


def add_conflict_questions(db, project_id, snapshot, projection, answers, temporary=()):
    allowed = {rid for q in [*snapshot, *projection["questions"]]
               for rid in q.get("related_requirement_ids", [])}
    records = db.execute(select(RequirementConflict, Requirement).join(
        Requirement, Requirement.id == RequirementConflict.requirement_id
    ).where(Requirement.project_id == project_id,
            RequirementConflict.resolution_status == "open")).all()
    records = [(c, r) for c, r in records if r.id in allowed or
               (c.review_details or {}).get("workspace_action", {}).get("action") == "request_client"]
    if not records and not temporary:
        return projection
    questions = list(projection["questions"])
    used = set()
    counts = Counter(row.id for _, row in records)
    ordered = sorted(records, key=lambda pair: (pair[0].created_at, pair[0].id))
    for group in group_conflicts(ordered):
        conflict, row = group[0]
        details = conflict.review_details or {}
        if any(counts[r.id] != 1 for _, r in group) or row.id in used or row.decision_owner not in {"client", "joint"} or not details.get("previous_text"):
            continue
        group_rows = {r.id for _, r in group}
        used.update(group_rows)
        questions = [q for q in questions if not group_rows.intersection(q.get("related_requirement_ids", []))]
        qid = question_id(conflict.id)
        questions.append({"id": qid, "text": "Your requirements differ. Which decision should we follow?\n"
            f"Earlier: {details['previous_text']}\nNewer: {details['incoming_text']}",
            "question_type": "single_choice", "help_text": conflict.summary,
            "options": [{"value": "previous", "label": "Keep the earlier requirement"},
                        {"value": "incoming", "label": "Use the newer requirement"},
                        {"value": "revised", "label": "Specify a revised requirement"},
                        {"value": "defer", "label": "Decide later"}],
            "related_requirement_ids": [row.id], "conflict_id": conflict.id, "adaptive": True,
            "parent_id": None, "depth": 0, "number": f"{len(questions) + 1:02d}",
            "order": len(questions), "decision_id": row.id, "target_requirement_ids": [row.id],
            "applicability": "applicable"})
    for conflict in temporary:
        rid = conflict["requirement_id"]
        if rid in used:
            continue
        questions = [q for q in questions if rid not in q.get("related_requirement_ids", [])]
        qid = question_id(conflict["id"])
        questions.append({"id": qid, "text": "Your new answer differs from the confirmed decision. Which should we follow?\n"
            f"Earlier: {conflict['previous_text']}\nNewer: {conflict['incoming_text']}",
            "question_type": "single_choice", "help_text": "Confirm which decision should apply.",
            "options": [{"value": "previous", "label": "Keep the earlier requirement"},
                        {"value": "incoming", "label": "Use the newer requirement"},
                        {"value": "revised", "label": "Specify a revised requirement"},
                        {"value": "defer", "label": "Decide later"}],
            "related_requirement_ids": [rid], "conflict_id": conflict["id"], "session_conflict": conflict,
            "adaptive": True, "parent_id": None, "depth": 0, "number": f"{len(questions) + 1:02d}",
            "order": len(questions), "decision_id": rid, "target_requirement_ids": [rid],
            "applicability": "applicable"})
    active = {q["id"] for q in questions}
    unanswered = [qid for qid in projection["unanswered_ids"] if qid in active]
    unanswered.extend(q["id"] for q in questions if q.get("conflict_id") and
                      (answers.get(q["id"]) or {}).get("value") in (None, ""))
    corrections = [qid for qid in projection["correction_ids"] if qid in active]
    for q in questions:
        answer = answers.get(q["id"], {})
        if q.get("conflict_id") and answer.get("value") == "revised" and not answer.get("note", "").strip():
            corrections.append(q["id"])
    return {**projection, "questions": questions, "active_ids": sorted(active),
            "unanswered_ids": unanswered, "correction_ids": corrections,
            "review_ids": [qid for qid in projection["review_ids"] if qid in active],
            "complete": not unanswered and not corrections and not projection["limit_reached"]}


def conflict_interpretations(db, project_id, projection, answers):
    interpretations, resolutions = {}, []
    for q in projection["questions"]:
        if not q.get("conflict_id") or q["id"] not in answers:
            continue
        temporary = q.get("session_conflict")
        if temporary:
            conflict = temporary
        else:
            conflict = db.scalar(select(RequirementConflict).join(Requirement).where(
            RequirementConflict.id == q["conflict_id"], Requirement.project_id == project_id,
            RequirementConflict.resolution_status == "open").with_for_update())
        rid = conflict["requirement_id"] if temporary else conflict.requirement_id if conflict else None
        if not conflict or q["related_requirement_ids"] != [rid]:
            raise ValueError("This conflict is no longer available for resolution.")
        answer = answers[q["id"]]
        choice = answer.get("value")
        details = temporary or conflict.review_details or {}
        if choice not in {"previous", "incoming", "revised", "defer"}:
            raise ValueError("Invalid conflict resolution.")
        if choice == "revised" and not answer.get("note", "").strip():
            raise ValueError("Describe the revised requirement.")
        if choice == "revised":
            from app.engines import UNCERTAINTY_PATTERN
            if UNCERTAINTY_PATTERN.search(answer.get("note", "")):
                choice = "defer"
        text = (details.get("previous_text") if choice == "previous" else details.get("incoming_text")
                if choice == "incoming" else answer.get("note", "").strip())
        value = details.get("previous_value") if choice == "previous" else details.get("incoming_value") if choice == "incoming" else None
        if not temporary and choice in {"previous", "incoming"}:
            group = open_group(db, project_id, conflict, db.get(Requirement, rid))
            value = group_value(group, choice + "_value")
        interpretations[q["id"]] = {rid: {
            "status": "unclear" if choice == "defer" else "confirmed",
            "disposition": "conflicting" if choice == "defer" else "included",
            "review_state": "required" if choice == "defer" else "clear",
            "description": text or "Decision deferred for review.", "canonical_value": value,
            "uncertainty_reason": "Client deferred the conflict." if choice == "defer" else None,
        }}
        resolutions.append((conflict, choice, text, q["id"]))
        if not temporary:
            row = db.get(Requirement, rid)
            group = open_group(db, project_id, conflict, row)
            ids = {c.id for c, _ in group}
            for _, related_row in group:
                other = db.scalar(select(RequirementConflict.id).where(
                    RequirementConflict.requirement_id == related_row.id,
                    RequirementConflict.resolution_status == "open", RequirementConflict.id.not_in(ids)))
                if other:
                    raise ValueError("Resolve the other conflicts for this decision first.")
    return interpretations, resolutions


def finish_resolutions(db, project_id, response, resolutions):
    from app.models import Project, QuestionnaireAnswer
    from app.services.reconciliation import _add_evidence
    affected = set()
    for conflict, choice, text, qid in resolutions:
        group = []
        answer_evidence = []
        if not isinstance(conflict, dict):
            row = db.get(Requirement, conflict.requirement_id)
            group = open_group(db, project_id, conflict, row)
            answer = db.scalar(select(QuestionnaireAnswer).where(
                QuestionnaireAnswer.response_id == response.id, QuestionnaireAnswer.question_id == qid))
            if answer:
                answer_evidence = [e for e in (row.evidence or []) if e.get("source_id") == answer.source_id]
        if isinstance(conflict, dict):
            answer = db.scalar(select(QuestionnaireAnswer).where(QuestionnaireAnswer.response_id == response.id,
                                                                 QuestionnaireAnswer.question_id == qid))
            if not answer:
                raise ValueError("The conflict answer was not saved.")
            conflict = RequirementConflict(requirement_id=conflict["requirement_id"], source_id=answer.source_id,
                previous_disposition="included", incoming_disposition="included", summary="Client decision differed from a confirmed requirement.",
                review_details={**conflict, "key": conflict["id"], "category": "value"}, resolution_status="open")
            db.add(conflict)
        elif choice == "incoming":
            row = db.scalar(select(Requirement).where(Requirement.id == conflict.requirement_id,
                                                       Requirement.project_id == project_id))
            if row:
                _add_evidence(db, row, (conflict.review_details or {}).get("incoming_evidence", []))
        details = dict(conflict.review_details or {})
        details["resolution"] = {"choice": choice, "text": text, "question_id": qid,
                                 "origin": "client", "at": datetime.now(UTC).isoformat(),
                                 "project_revision": db.scalar(select(Project.state_revision).where(Project.id == project_id))}
        conflict.review_details = details
        if choice != "defer":
            conflict.resolution_status = "resolved"
            for related, row in group:
                if related.id == conflict.id:
                    continue
                related_details = dict(related.review_details or {})
                row.description = text
                row.canonical_value = group_value(group, choice + "_value") if choice != "revised" else None
                row.status, row.disposition, row.review_state = "confirmed", "included", "clear"
                row.uncertainty_reason = None
                row.origin = "client"
                row.manual_fields = sorted(set(row.manual_fields or []) | {"status", "description", "disposition", "canonical_value"})
                if choice == "incoming":
                    _add_evidence(db, row, related_details.get("incoming_evidence", []))
                _add_evidence(db, row, answer_evidence)
                related_details["resolution"] = details["resolution"]
                related.review_details = related_details
                related.resolution_status = "resolved"
                affected.add(row.id)
    if affected:
        from app.services.architecture import resolve_project_architecture
        from app.services.discovery import expand_capability_requirements
        db.flush()
        expand_capability_requirements(db, project_id, affected_requirement_ids=affected)
        resolve_project_architecture(db, db.get(Project, project_id))

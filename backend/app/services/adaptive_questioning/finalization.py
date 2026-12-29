"""Materialize the session only at submission and use the existing reconciliation services."""

from datetime import UTC, datetime
from hashlib import sha256

from sqlalchemy import select

from app.engines import build_questions, verify_requirements
from app.models import (
    AnalysisRun, ClarificationQuestion, Requirement, Source,
)
from app.registries import QUESTION_TEMPLATE_REGISTRY
from app.schemas import AnalysisCandidate
from app.services.architecture import project_graph, resolve_project_architecture
from app.services.discovery import expand_capability_requirements
from app.services.project_state import record_project_change
from app.services.public_questionnaire import apply_questionnaire_response
from app.services.questionnaire import (
    CLIENT_QUESTION_BATCH_SIZE, attach_followup_questions, blocker_counts_by_requirement, reconcile_questionnaire_draft,
    select_question_batch,
)
from app.services.reconciliation import reconcile_requirements
from app.services.decision_review import reconcile_reviewed_requirements
from app.services.capabilities import verify_capability_candidates
from app.services.workflows import invalidate_linked_workflows, reconcile_workflow_decisions


def materialize(db, project, draft, projection, answers, share):
    rows = db.scalars(select(Requirement).where(Requirement.project_id == project.id)).all()
    by_id = {row.id: row for row in rows}
    by_identity = {row.identity_key: row for row in rows}
    selected = {q["related_requirement_ids"][0] for q in projection["questions"]
                if q["id"] in answers and len(q.get("related_requirement_ids", [])) == 1}
    selected.update(rid for q in projection["questions"] if q["id"] in answers
                    for rid in q.get("associated_requirement_ids", []))
    for rid in selected:
        slot = projection["derived"].get(rid)
        if not slot or rid in by_id:
            continue
        row = Requirement(
            id=rid, project_id=project.id, identity_key=slot["identity_key"],
            title=slot["title"], description=slot["description"], category=slot["category"],
            kind=slot["kind"], status="missing", applicability="applicable",
            importance=slot["importance"], decision_owner=slot["decision_owner"],
            evidence=[], canonical_value=None, origin="rule_derived", manual_fields=[],
            disposition="included", review_state="clear",
            activation_reason=f"Adaptive decision for {slot['capability'] or 'a client-selected branch'}.",
            parent_requirement_ids=[], parent_capability_keys=[slot["capability"]] if slot["capability"] else [],
            active_parent_capability_keys=[slot["capability"]] if slot["capability"] else [],
        )
        db.add(row)
        by_id[rid] = row
        by_identity[row.identity_key] = row
    db.flush()
    from app.engines import requirement_identity
    for rid in selected:
        slot = projection["derived"].get(rid)
        if not slot or rid not in by_id:
            continue
        row = by_id[rid]
        row.parent_requirement_ids = sorted({
            by_identity[parent].id for parent in slot.get("parents", []) if parent in by_identity
        })

    questions = {}
    snapshot = list(share.question_snapshot or [])
    snapshot_ids = {q["id"] for q in snapshot}
    for item in projection["questions"]:
        if item["id"] not in answers:
            continue
        ids = item.get("related_requirement_ids", [])
        if len(ids) != 1 or ids[0] not in by_id:
            raise ValueError("A question no longer has a valid decision target.")
        question = db.get(ClarificationQuestion, item["id"])
        if question is None:
            question = ClarificationQuestion(
                id=item["id"], draft_id=draft.id,
                stable_key=sha256((f"conflict:{item['conflict_id']}" if item.get("conflict_id")
                                  else f"adaptive:{ids[0]}").encode()).hexdigest(),
                internal_intent=by_id[ids[0]].identity_key,
                text=item["text"], why_it_matters="", question_type=item["question_type"],
                options=item.get("options", []), help_text=item.get("help_text", ""),
                priority=by_id[ids[0]].importance, related_requirement_ids=ids,
                position=len(snapshot), active=True, manually_reviewed=False, manual_fields=[],
            )
            db.add(question)
        elif question.draft_id != draft.id:
            raise ValueError("A question does not belong to this draft.")
        elif not question.active:
            question.active = True
        linked = item.get("associated_requirement_ids") or ids
        from app.services.question_consolidation import linked_equivalent
        if len(linked) > 1:
            if not linked_equivalent(linked, by_id, item["text"]):
                raise ValueError("A consolidated question no longer has equivalent decisions.")
            question.related_requirement_ids = list(dict.fromkeys([*ids, *linked]))
        questions[question.id] = question
        if question.id not in snapshot_ids:
            snapshot.append({k: item[k] for k in (
                "id", "text", "question_type", "options", "help_text", "related_requirement_ids"
            ) if k in item})
            snapshot_ids.add(question.id)
    share.question_snapshot = snapshot
    db.flush()
    return questions


def reconcile(db, project, share, draft, questions, answers, key, name, language,
              translations, supplemental, interpretations):
    response, count, _ = apply_questionnaire_response(
        db, project, share, draft, questions, answers, key, name, language,
        translations, interpretations,
    )
    share.revoked_at = datetime.now(UTC)
    record_project_change(
        db, project, origin="client", operation_type="client_answers_reconciled",
        affected_ids=[response.id, *questions], summary="Reconciled adaptive client answers.",
    )
    # Preserve additional evidence-backed details from the existing written-answer interpreter.
    source_id = next((a.source_id for a in response.answers), None)
    source = db.get(Source, source_id) if source_id else None
    target_map = {}
    from app.engines import requirement_identity
    for question in questions.values():
        for rid in question.related_requirement_ids or []:
            row = db.get(Requirement, rid)
            if row:
                target_map[requirement_identity(row.title)] = row.id
    if supplemental and source:
        extra = supplemental.model_copy(update={"requirements": [
            r for r in supplemental.requirements if requirement_identity(r.title) not in target_map
        ]})
        accepted, _ = verify_requirements(extra, source.id, source.original_text)
        _, mapping, _ = reconcile_reviewed_requirements(db, project, source, accepted)
        target_map.update(mapping)
        if mapping and supplemental.capabilities:
            caps, _ = verify_capability_candidates(supplemental, source.id, source.original_text, target_map)
            resolve_project_architecture(db, project, semantic_capabilities=caps)
    affected = {rid for q in questions.values() for rid in q.related_requirement_ids or []}
    affected.update(target_map.values())
    resolved_ids = {rid for q in questions.values() for rid in q.related_requirement_ids or []
                    if (row := db.get(Requirement, rid)) and row.status == "confirmed"}
    workflow_changes = invalidate_linked_workflows(db, project, resolved_ids)
    if workflow_changes:
        record_project_change(db, project, origin="system", operation_type="workflow_updated",
            affected_ids=list(workflow_changes), summary="Flagged linked workflows for review after client answers.")
    workflow_ids = reconcile_workflow_decisions(db, project)
    affected.update(workflow_ids)
    if workflow_ids:
        record_project_change(db, project, origin="system", operation_type="workflow_decisions_reconciled",
            affected_ids=list(workflow_ids), summary="Reconciled accepted workflow decisions after client answers.")
    expansion = expand_capability_requirements(db, project.id, affected_requirement_ids=affected)
    changed, ids = resolve_project_architecture(db, project)
    from app.main import (
        _canonical_data, _merge_question_backlog, _questions_for_open_requirements,
        _active_questionnaire, _reconcile_semantic_capability_decisions,
    )
    semantic_ids = _reconcile_semantic_capability_decisions(
        db, project, summary="Updated project-specific decisions after adaptive answers."
    )
    if semantic_ids:
        changed_again, ids_again = resolve_project_architecture(db, project)
        changed = changed or changed_again
        ids = sorted(set(ids) | set(ids_again))
    if changed:
        record_project_change(
            db, project, origin="system", operation_type="architecture_recalculated",
            affected_ids=ids, summary="Recalculated components and dependencies after client answers.",
        )
    rows = db.scalars(select(Requirement).where(Requirement.project_id == project.id)
                      .order_by(Requirement.created_at, Requirement.id)).all()
    _, previous = _active_questionnaire(db, project.id)
    previous = _questions_for_open_requirements(previous, rows)
    generated = build_questions(
        supplemental or AnalysisCandidate(), _canonical_data(rows), target_map,
        question_templates=[t.model_dump(mode="json") for t in QUESTION_TEMPLATE_REGISTRY.templates],
        blocker_counts=blocker_counts_by_requirement(project_graph(db, project.id)["blockers"]),
        limit=128,
    )
    attach_followup_questions(generated, interpretations)
    latest = db.scalar(select(AnalysisRun).where(AnalysisRun.project_id == project.id)
                       .order_by(AnalysisRun.created_at.desc()))
    backlog = (latest.result or {}).get("question_backlog", []) if latest else []
    generated = _merge_question_backlog(generated, backlog, rows)
    if latest:
        latest.result = {**(latest.result or {}), "question_backlog": generated}
    selected = select_question_batch(generated, previous, limit=CLIENT_QUESTION_BATCH_SIZE,
                                     preserve_existing=True)
    draft, draft_changed, question_ids = reconcile_questionnaire_draft(db, project, selected)
    if draft_changed:
        record_project_change(
            db, project, origin="system", operation_type="questionnaire_draft_reconciled",
            affected_ids=question_ids, summary="Prepared remaining clarification questions.",
        )
    draft.project_revision = project.state_revision
    return response, count, expansion.truncated

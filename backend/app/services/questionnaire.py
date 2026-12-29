import json
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    ClarificationQuestion, Project, QuestionnaireAnswer, QuestionnaireDraft, QuestionnaireResponse,
    QuestionnaireShare, Requirement,
)
from app.services.answer_validation import DEFERRED_REASON

CLIENT_QUESTION_BATCH_SIZE = 20


def order_questions_by_priority(questions: list[dict]) -> list[dict]:
    """Keep higher priorities first and preserve the existing order within a tier."""
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    return sorted(questions, key=lambda question: rank.get(
        str(question.get("priority") or "").strip().lower(), 4
    ))


def equivalent_decisions(a, b):
    if not a or not b or a.category != b.category or a.decision_owner != b.decision_owner:
        return False
    if a.disposition == "conflicting" or b.disposition == "conflicting":
        return False
    if a.id == b.id or a.identity_key and a.identity_key == b.identity_key:
        return True
    if not a.parent_requirement_ids or set(a.parent_requirement_ids) != set(b.parent_requirement_ids):
        return False
    from app.services.discovery import _decision_titles_are_close_aliases
    return _decision_titles_are_close_aliases(a, b)


def attach_followup_questions(questions: list[dict], interpretations: dict) -> None:
    followups = {
        rid: result["follow_up_question"]
        for decisions in interpretations.values() for rid, result in decisions.items()
        if result.get("follow_up_question") and result.get("status") == "unclear"
        and result.get("disposition") != "conflicting"
    }
    for question in questions:
        ids = question.get("related_requirement_ids", [])
        if len(ids) == 1 and ids[0] in followups:
            question["follow_up_question"] = followups[ids[0]]


def response_question_progress(db, draft_id, shared, answers):
    """Describe historical answers against the current canonical decision state."""
    questions = db.scalars(select(ClarificationQuestion).where(
        ClarificationQuestion.draft_id == draft_id
    )).all()
    by_id = {q.id: q for q in questions}
    draft = db.get(QuestionnaireDraft, draft_id)
    requirements = {r.id: r for r in db.scalars(select(Requirement).where(
        Requirement.project_id == draft.project_id
    ))} if draft else {}
    answered = {a.question_id for a in answers}
    validation = {a.question_id: (a.validation_result or {}).get("status") for a in answers}
    pending = {a.question_id for a in answers if a.translation_status == "pending"}
    shared_ids = {q["id"] for q in shared}
    candidates = [q for q in questions if q.active and all(
        rid in requirements and requirements[rid].status in {"missing", "unclear"}
        and requirements[rid].applicability == "applicable"
        and requirements[rid].disposition not in {"excluded", "conflicting"}
        and requirements[rid].uncertainty_reason != DEFERRED_REASON
        and requirements[rid].decision_owner in {"client", "joint"}
        for rid in (q.related_requirement_ids or [])
    ) and q.related_requirement_ids]
    active = []
    seen_targets = set()
    for q in sorted(candidates, key=lambda item: (item.position, item.id)):
        target = tuple(sorted(q.related_requirement_ids))
        if target not in seen_targets:
            seen_targets.add(target)
            active.append(q)
    active_ids = {q.id for q in active}
    lifecycle = []
    for item in shared:
        q = by_id.get(item["id"])
        rows = [requirements[r] for r in (q.related_requirement_ids or []) if r in requirements] if q else []
        if rows and all(r.applicability == "not_applicable" or r.disposition == "excluded" for r in rows):
            state = "not_applicable"
        elif item["id"] in pending:
            state = "awaiting_validation"
        elif validation.get(item["id"]) in {"invalid", "deferred", "incomplete", "ambiguous", "conflicting"}:
            state = validation[item["id"]]
        elif item["id"] in answered and rows and all(
            r.status == "confirmed" and r.review_state == "clear" and r.disposition in {"included", "excluded"}
            for r in rows
        ):
            state = "resolved"
        elif item["id"] in answered:
            state = "superseded" if q and any(
                other.id != q.id and set(other.related_requirement_ids or []) & set(q.related_requirement_ids or [])
                for other in active
            ) else "needs_clarification"
        else:
            state = "open" if item["id"] in active_ids else "superseded"
        lifecycle.append({"id": item["id"], "state": state})
    progress = {
        "shared": len(shared), "answered": len(shared_ids & answered),
        "resolved": sum(q["state"] == "resolved" for q in lifecycle),
        "pending": sum(q["state"] == "awaiting_validation" for q in lifecycle),
        "invalid": sum(v == "invalid" for v in validation.values()),
        "deferred": sum(v == "deferred" for v in validation.values()),
        "needs_clarification": sum(q["state"] in {"needs_clarification", "superseded", "invalid", "incomplete", "ambiguous"}
                                   and q["id"] in answered for q in lifecycle),
        "follow_up": sum(q.id not in shared_ids for q in active),
    }
    return progress, lifecycle


def repeated_answer_report(db, draft_id, response_id):
    """Report later answers to already validated decisions across all rounds."""
    records = db.execute(select(QuestionnaireAnswer, ClarificationQuestion)
        .join(ClarificationQuestion, ClarificationQuestion.id == QuestionnaireAnswer.question_id)
        .join(QuestionnaireResponse, QuestionnaireResponse.id == QuestionnaireAnswer.response_id)
        .where(ClarificationQuestion.draft_id == draft_id)
        .order_by(QuestionnaireResponse.submitted_at, QuestionnaireAnswer.id)).all()
    draft = db.get(QuestionnaireDraft, draft_id)
    requirements = {r.id: r for r in db.scalars(select(Requirement).where(
        Requirement.project_id == draft.project_id))} if draft else {}
    previous = {}
    repeats = []
    for answer, question in records:
        ids = tuple(sorted(question.related_requirement_ids or []))
        if len(ids) != 1:
            continue
        status = (answer.validation_result or {}).get("status")
        prior = next((answer for prior_ids, answer in previous.items()
                      if equivalent_decisions(requirements.get(ids[0]), requirements.get(prior_ids[0]))), None)
        same_answer = prior and (answer.answer_value == prior.answer_value if
            answer.answer_value is not None and prior.answer_value is not None
            else answer.answer_text.strip().casefold() == prior.answer_text.strip().casefold())
        if answer.response_id == response_id and prior and status == "valid" and same_answer:
            repeats.append({"answer_id": answer.id, "prior_answer_id": prior.id,
                            "reason": "This decision already had a validated answer."})
        if status == "valid":
            previous[ids] = answer
    return repeats


def blocker_counts_by_requirement(blockers: list[dict]) -> dict[str, int]:
    """Count distinct affected components per unresolved decision for question ranking."""
    affected: dict[str, set[str]] = {}
    for blocker in blockers:
        requirement_id = blocker.get("requirement_id")
        component_id = blocker.get("component_id")
        if requirement_id and component_id:
            affected.setdefault(requirement_id, set()).add(component_id)
    return {requirement_id: len(component_ids) for requirement_id, component_ids in affected.items()}


def select_question_batch(
    generated: list[dict], existing: list[dict] | None = None,
    limit: int = CLIENT_QUESTION_BATCH_SIZE,
    *, preserve_existing: bool = False,
) -> list[dict]:
    """Publish project discovery plus standard budget/timing questions.

    The project-specific limit does not hide standard commercial constraints.
    Unselected decisions remain in the generated backlog for later batches.
    """
    existing = existing or []
    if limit <= 0:
        return []

    standard_by_id = {
        rid: keys[0]
        for item in generated
        if len(keys := item.get("related_identity_keys", [])) == 1 and keys[0] in {"budget", "timeline"}
        for rid in item.get("related_requirement_ids", [])
    }

    def standard_constraint(item: dict) -> str | None:
        ids = item.get("related_requirement_ids", [])
        return standard_by_id.get(ids[0]) if len(ids) == 1 else None

    manual = [item for item in existing if item.get("manually_reviewed")]
    # Review is an explicit developer action. Preserve every reviewed question
    # even if a prior draft already exceeds today's display batch size.
    selected_project = [item for item in manual if not standard_constraint(item)]
    selected_standard = []
    standard_keys = set()
    for item in manual:
        constraint = standard_constraint(item)
        if constraint and constraint not in standard_keys:
            selected_standard.append(item)
            standard_keys.add(constraint)
    selected_keys = {
        (tuple(sorted(item.get("related_requirement_ids", []))), item.get("internal_intent", "").strip())
        for item in selected_project + selected_standard
    }
    project_count = len(selected_project)
    selected_targets = {tuple(sorted(item.get("related_requirement_ids", [])))
                        for item in selected_project + selected_standard}
    # After a client submits, keep still-open questions from the shared draft
    # ahead of newly ranked questions. Resolved questions have already been filtered.
    for item in ([*existing, *generated] if preserve_existing else generated):
        related = sorted(set(item.get("related_requirement_ids", [])))
        if tuple(related) in selected_targets:
            continue
        key = (tuple(related), item.get("internal_intent", "").strip())
        # A cross-requirement question can share an existing decision with a
        # narrower question while resolving a distinct dependency. Suppress exact
        # duplicates; do not discard it merely because one linked decision overlaps.
        if key in selected_keys:
            continue
        # Recalculation has no new semantic wording. Keep the existing contextual
        # question for the same decision while applying the newly computed rank.
        previous = next((old for old in existing if
            sorted(set(old.get("related_requirement_ids", []))) == related
            and not old.get("manually_reviewed")
        ), None)
        if previous and item.get("text", "").startswith("What should be included in "):
            item = {**item, **{field: previous[field] for field in (
                "text", "why_it_matters", "internal_intent", "question_type", "options", "help_text"
            ) if field in previous}}
        constraint = standard_constraint(item)
        if constraint:
            if constraint in standard_keys:
                continue
            selected_standard.append(item)
            standard_keys.add(constraint)
        else:
            if project_count >= limit:
                continue
            selected_project.append(item)
            project_count += 1
        selected_keys.add(key)
        selected_targets.add(tuple(related))
    return selected_project + selected_standard


def _signature(row: ClarificationQuestion) -> str:
    return json.dumps(
        {
            "text": row.text,
            "why": row.why_it_matters,
            "priority": row.priority,
            "intent": row.internal_intent,
            "type": row.question_type,
            "options": row.options or [],
            "help": row.help_text,
            "requirements": row.related_requirement_ids or [],
            "stable_key": row.stable_key,
            "position": row.position,
            "active": row.active,
            "reviewed": row.manually_reviewed,
            "manual_fields": sorted(row.manual_fields or []),
        },
        sort_keys=True,
    )


def reconcile_questionnaire_draft(
    db: Session, project: Project, questions: list[dict]
) -> tuple[QuestionnaireDraft, bool, list[str]]:
    draft = db.scalar(
        select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project.id)
    )
    if draft is None:
        draft = QuestionnaireDraft(
            project_id=project.id, revision=0, project_revision=project.state_revision
        )
        db.add(draft)
        db.flush()
    rows = db.scalars(
        select(ClarificationQuestion).where(ClarificationQuestion.draft_id == draft.id)
    ).all()
    existing = {row.stable_key: row for row in rows}
    previously_active = [row for row in rows if row.active]
    # An answered question is historical evidence. A later question about the
    # same unresolved decision gets its own identity and preserves the old text.
    answered = db.execute(
        select(QuestionnaireAnswer.question_id, ClarificationQuestion.related_requirement_ids)
        .join(ClarificationQuestion, ClarificationQuestion.id == QuestionnaireAnswer.question_id)
        .join(QuestionnaireResponse, QuestionnaireResponse.id == QuestionnaireAnswer.response_id)
        .where(ClarificationQuestion.draft_id == draft.id)
        .order_by(QuestionnaireResponse.submitted_at, QuestionnaireAnswer.id)
    ).all()
    last_answer = {rid: qid for qid, ids in answered for rid in (ids or [])}
    answered_ids = {qid for qid, _ in answered}
    requirements = {row.id: row for row in db.scalars(
        select(Requirement).where(Requirement.project_id == project.id)
    )}
    from app.services.question_consolidation import consolidate_questions
    questions = order_questions_by_priority(consolidate_questions(questions, requirements.values()))
    before = {row.id: _signature(row) for row in rows}
    seen: set[str] = set()
    affected: list[str] = []
    chosen_targets = []

    def equivalent_targets(left, right):
        if left == right:
            return bool(left)
        if len(left) != 1 or len(right) != 1:
            return False
        return equivalent_decisions(requirements.get(left[0]), requirements.get(right[0]))

    for position, item in enumerate(questions):
        related_ids = sorted(set(item.get("related_requirement_ids", [])))
        if not related_ids or any(
            rid not in requirements or requirements[rid].status not in {"missing", "unclear"}
            or requirements[rid].applicability not in {"applicable", "conditional"}
            or requirements[rid].disposition in {"excluded", "conflicting"}
            or requirements[rid].uncertainty_reason == DEFERRED_REASON
            or requirements[rid].decision_owner not in {"client", "joint"}
            for rid in related_ids
        ):
            continue
        if len(related_ids) == 1 and not requirements[related_ids[0]].evidence and any(
            other.id != related_ids[0] and other.status == "confirmed"
            and other.review_state == "clear" and other.disposition in {"included", "excluded"}
            and equivalent_targets(related_ids, [other.id])
            for other in requirements.values()
        ):
            continue
        if any(equivalent_targets(related_ids, prior) for prior in chosen_targets):
            continue
        chosen_targets.append(related_ids)
        internal_intent = item.get("internal_intent", "").strip()
        # A decision may get better wording after a written answer or reanalysis.
        # Keep that wording on the existing question row instead of creating a new
        # identity for the same underlying decision.
        parent_answer = last_answer.get(related_ids[0]) if len(related_ids) == 1 else None
        stable_key = sha256(
            (f"followup:{related_ids[0]}:{parent_answer}" if parent_answer else "|".join(related_ids)).encode()
        ).hexdigest()
        if parent_answer:
            prior_followup = existing.get(stable_key)
            question_text = item.get("follow_up_question", "").strip()
            history_texts = {q.text.strip().casefold() for q in rows if q.id in answered_ids
                             and related_ids[0] in (q.related_requirement_ids or [])}
            if prior_followup:
                question_text = prior_followup.text
            elif not question_text or question_text.casefold() in history_texts:
                question_text = item["text"]
                if question_text.strip().casefold() in history_texts:
                    question_text = f"Please clarify your answer about {requirements[related_ids[0]].title.lower()}."
            reason = requirements[related_ids[0]].uncertainty_reason or "The previous answer left this decision open."
            item = {**item, "text": question_text,
                    "help_text": f"{reason} {item.get('text', '')}"}
        if stable_key in seen:
            continue
        seen.add(stable_key)
        row = existing.get(stable_key)
        if row is None:
            matches = [
                (key, old)
                for key, old in existing.items()
                if sorted(set(old.related_requirement_ids or [])) == related_ids
                and old.id not in answered_ids and not parent_answer
            ]
            matches.sort(key=lambda pair: (
                not pair[1].manually_reviewed,
                not pair[1].active,
                pair[1].position,
                pair[1].id,
            ))
            prior_key, row = matches[0] if matches else (None, None)
            if row is not None and stable_key not in existing:
                existing.pop(prior_key, None)
                row.stable_key = stable_key
                existing[stable_key] = row
        if row is None:
            row = ClarificationQuestion(
                id=str(uuid5(NAMESPACE_URL, f"briefready:{project.id}:question:{stable_key}")),
                draft_id=draft.id,
                stable_key=stable_key,
                internal_intent=internal_intent,
                text=item["text"],
                why_it_matters=item.get("why_it_matters", ""),
                priority=item.get("priority", "medium"),
                question_type=item.get("question_type", "short_text"),
                options=item.get("options", []),
                help_text=item.get("help_text", ""),
                related_requirement_ids=related_ids,
                position=position,
                active=True,
            )
            db.add(row)
            db.flush()
            existing[stable_key] = row
            affected.append(row.id)
            continue
        if "active" not in (row.manual_fields or []):
            row.active = True
        if "position" not in (row.manual_fields or []):
            row.position = position
        values = {
            "internal_intent": internal_intent,
            "text": item["text"],
            "why_it_matters": item.get("why_it_matters", ""),
            "priority": item.get("priority", "medium"),
            "question_type": item.get("question_type", "short_text"),
            "options": item.get("options", []),
            "help_text": item.get("help_text", ""),
            "related_requirement_ids": related_ids,
        }
        # A regeneration may omit choices for an otherwise unchanged prompt.
        # Retain its existing canonical choices and their selection semantics.
        if (row.text.strip() == item["text"].strip() and row.options
                and not values["options"]
                and row.question_type in {"single_choice", "multiple_choice", "yes_no"}):
            values["options"] = row.options
            values["question_type"] = row.question_type
        for field, value in values.items():
            if field not in (row.manual_fields or []):
                setattr(row, field, value)

    for stable_key, row in existing.items():
        if stable_key not in seen:
            row.active = False
    db.flush()
    # Report actual deactivations only. An answered question replaced by a
    # follow-up is a legitimate retry and remains in submission history.
    active_rows = [row for row in existing.values() if row.active]
    removed = []
    for old in previously_active:
        if old.active or old.id in answered_ids:
            continue
        kept = next((q for q in active_rows if equivalent_targets(
            sorted(old.related_requirement_ids or []), sorted(q.related_requirement_ids or [])
        )), None)
        if kept:
            removed.append({"id": old.id, "text": old.text, "kept_id": kept.id,
                            "kept_text": kept.text, "reason": "Duplicate of the same decision."})
    if removed:
        response = db.scalar(select(QuestionnaireResponse).join(
            QuestionnaireShare, QuestionnaireResponse.share_id == QuestionnaireShare.id
        ).where(QuestionnaireShare.draft_id == draft.id)
          .order_by(QuestionnaireResponse.submitted_at.desc()).limit(1))
        if response:
            from app.services.project_state import record_project_change
            record_project_change(db, project, origin="system",
                operation_type="response_questions_deduplicated",
                affected_ids=[response.id, *[q["id"] for q in removed]],
                summary=json.dumps({"response_id": response.id, "removed": removed}))
    changed = any(before.get(row.id) != _signature(row) for row in existing.values())
    if changed:
        draft.revision += 1
        draft.project_revision = project.state_revision + 1
        affected.extend(row.id for row in existing.values() if before.get(row.id) != _signature(row))
    return draft, changed, sorted(set(affected))


def draft_question_read(row: ClarificationQuestion) -> dict:
    return {
        "id": row.id,
        "text": row.text,
        "why_it_matters": row.why_it_matters,
        "priority": row.priority,
        "related_requirement_ids": row.related_requirement_ids or [],
        "internal_intent": row.internal_intent,
        "question_type": row.question_type,
        "options": row.options or [],
        "help_text": row.help_text,
        "manually_reviewed": row.manually_reviewed,
    }

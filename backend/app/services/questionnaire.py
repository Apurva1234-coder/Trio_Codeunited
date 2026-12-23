import json
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClarificationQuestion, Project, QuestionnaireDraft

CLIENT_QUESTION_BATCH_SIZE = 20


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
        if preserve_existing and tuple(related) in selected_targets:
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
    before = {row.id: _signature(row) for row in rows}
    seen: set[str] = set()
    affected: list[str] = []
    for position, item in enumerate(questions):
        related_ids = sorted(set(item.get("related_requirement_ids", [])))
        internal_intent = item.get("internal_intent", "").strip()
        # A decision may get better wording after a written answer or reanalysis.
        # Keep that wording on the existing question row instead of creating a new
        # identity for the same underlying decision.
        stable_key = sha256("|".join(related_ids).encode()).hexdigest()
        seen.add(stable_key)
        row = existing.get(stable_key)
        if row is None:
            matches = [
                (key, old)
                for key, old in existing.items()
                if sorted(set(old.related_requirement_ids or [])) == related_ids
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
        for field, value in values.items():
            if field not in (row.manual_fields or []):
                setattr(row, field, value)

    for stable_key, row in existing.items():
        if stable_key not in seen:
            row.active = False
    db.flush()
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

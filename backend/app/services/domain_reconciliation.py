"""Revalidate persisted domain assumptions against preserved source evidence."""

from sqlalchemy import select

from app.engines import requirement_identity
from app.models import (
    ClarificationQuestion,
    QuestionnaireAnswer,
    QuestionnaireDraft,
    Requirement,
    Source,
)
from app.registries.service import DOMAIN_REGISTRY, domain_evidence_matches

RETIRED_REASON = "The source does not establish the product format that introduced this decision."


def revalidate_domain_scope(db, project_id, stored_domains, *, retire=False):
    sources = db.scalars(select(Source.original_text).where(Source.project_id == project_id)).all()
    if not sources:
        return list(stored_domains), []
    definitions = {domain.key: domain for domain in DOMAIN_REGISTRY.domains}
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    questions = db.scalars(
        select(ClarificationQuestion).join(QuestionnaireDraft)
        .where(QuestionnaireDraft.project_id == project_id)
    ).all()
    answered = set(db.scalars(
        select(QuestionnaireAnswer.question_id).where(
            QuestionnaireAnswer.question_id.in_([question.id for question in questions])
        )
    ).all()) if questions else set()
    protected = {rid for question in questions if question.id in answered
                 for rid in (question.related_requirement_ids or [])}
    protected.update(row.id for row in requirements
                     if row.manual_fields or row.evidence or row.status == "confirmed")
    slot_names = {key: {requirement_identity(slot.title) for slot in domain.slots}
                  for key, domain in definitions.items()}
    retained, removed = [], []
    for key in stored_domains:
        domain = definitions.get(key)
        if (not domain or key == DOMAIN_REGISTRY.fallback_domain
                or any(domain_evidence_matches(domain, source) for source in sources)):
            retained.append(key)
        else:
            removed.append(key)
    # Preserve a domain where a reviewed or answered domain-specific decision
    # supplies scope that is no longer expressed in the initial source.
    for key in list(removed):
        other = set().union(*(names for k, names in slot_names.items() if k != key))
        unique = slot_names.get(key, set()) - other
        if any(row.id in protected and requirement_identity(row.title) in unique for row in requirements):
            retained.append(key)
            removed.remove(key)
    if not retained:
        retained = [DOMAIN_REGISTRY.fallback_domain]
    changed = []
    if retire:
        active_slots = set().union(*(slot_names.get(key, set()) for key in retained))
        removed_slots = set().union(*(slot_names.get(key, set()) for key in removed)) - active_slots
        for row in requirements:
            identity = requirement_identity(row.title)
            if (identity in active_slots and row.activation_reason == RETIRED_REASON
                    and row.applicability == "not_applicable" and not row.manual_fields):
                row.applicability = "applicable"
                row.activation_reason = None
                changed.append(row.id)
                continue
            if (row.kind == "decision" and row.origin == "ai" and row.id not in protected
                    and row.status in {"missing", "unclear"} and row.review_state == "clear"
                    and identity in removed_slots
                    and row.applicability != "not_applicable"):
                row.applicability = "not_applicable"
                row.activation_reason = RETIRED_REASON
                changed.append(row.id)
    return retained, changed

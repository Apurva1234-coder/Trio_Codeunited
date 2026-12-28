"""Conservative duplicate removal for the workspace after a client response."""
import re
from types import SimpleNamespace

from app.engines import requirement_identity


def _text(value):
    return " ".join(re.findall(r"\w+", (value or "").casefold()))


def duplicate_questions(questions, requirements):
    """Return (removed, kept) pairs. Distinct decisions and answer formats stay."""
    rows = {row.id: row for row in requirements}
    kept, removed = [], []
    for question in sorted(questions, key=lambda q: (not q.manually_reviewed, q.position, q.id)):
        ids = set(question.related_requirement_ids or [])
        if (len(ids) != 1 or question.manually_reviewed or
                any(rid not in rows or rows[rid].review_state != "clear" for rid in ids)):
            kept.append(question)
            continue
        row = rows[next(iter(ids))]
        identity = requirement_identity(row.identity_key or row.title)
        match = None
        for prior in kept:
            prior_ids = set(prior.related_requirement_ids or [])
            if len(prior_ids) != 1 or next(iter(prior_ids)) not in rows:
                continue
            prior_row = rows[next(iter(prior_ids))]
            if prior_row.review_state != "clear":
                continue
            prior_identity = requirement_identity(prior_row.identity_key or prior_row.title)
            same_target = ids == prior_ids or (identity and identity == prior_identity
                                               and row.category == prior_row.category)
            same_format = (question.question_type == prior.question_type and
                           (question.options or []) == (prior.options or []))
            intent = _text(question.internal_intent)
            same_intent = bool(intent and intent == _text(prior.internal_intent))
            same_text = bool(_text(question.text) and _text(question.text) == _text(prior.text))
            if same_target and same_format and (same_intent or same_text):
                match = prior
                break
        if match:
            removed.append((question, match))
        else:
            kept.append(question)
    return removed


def answered_repeats(questions, requirements, snapshot, answers):
    """Find exact repeats of questions answered in this submitted response."""
    rows = {row.id: row for row in requirements}
    answered_ids = {answer.question_id for answer in answers}
    previous = {}
    for item in snapshot or []:
        if item.get("id") in answered_ids and _text(item.get("text")):
            previous.setdefault(_text(item["text"]), item)
    pairs = []
    for question in questions:
        ids = question.related_requirement_ids or []
        # An answer alone does not resolve a decision. Keep incomplete
        # follow-ups actionable until their linked decisions are resolved.
        if (question.manually_reviewed or not ids or any(
            rid not in rows or rows[rid].status != "confirmed"
            or rows[rid].review_state != "clear" for rid in ids
        )):
            continue
        prior = previous.get(_text(question.text))
        if prior:
            pairs.append((question, SimpleNamespace(id=prior["id"], text=prior["text"])))
    return pairs

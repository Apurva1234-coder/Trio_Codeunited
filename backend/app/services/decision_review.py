"""Conservative, deterministic comparison of evidence-backed project decisions."""
import re
from dataclasses import dataclass
from hashlib import sha256

from sqlalchemy import select

from app.engines import requirement_identity
from app.models import Project, Requirement, RequirementConflict
from app.services.reconciliation import _add_evidence, _match_score, _record_conflict, reconcile_requirements


WORDS = {
    "customers": "customer", "users": "user", "members": "member", "doctors": "doctor",
    "receptionists": "receptionist", "emails": "email", "notifications": "notification",
    "orders": "order", "receive": "notify", "send": "notify", "sent": "notify",
    "confirmation": "confirm", "confirmed": "confirm", "logging": "login", "log": "login",
    "accessing": "access", "allowed": "allow", "permitted": "allow", "must": "should",
}
STOP = {"a", "an", "the", "to", "for", "using", "by", "after", "when", "be", "should", "can", "able", "with"}
NEGATIVE = re.compile(r"\b(?:not|never|cannot|can't|mustn't|without|disable|disabled|prohibit)\b", re.I)
CHANGE = re.compile(r"\b(?:changed? (?:our |the )?(?:decision|requirement|policy)|replace|instead of|supersede)\b", re.I)
ADDITIVE = re.compile(r"\b(?:also|additionally|in addition|as well)\b", re.I)
EXCLUSIVE = re.compile(r"\b(?:only|exclusively|solely)\b", re.I)
NUMBER = re.compile(r"\b(\d+(?:\.\d+)?)\s*(members?|users?|days?|hours?|minutes?|seconds?|classes?|sessions?|percent|%)\b", re.I)
ACCESS = re.compile(r"\b(?:only\s+)?([\w -]+?)\s+(?:can|may|should|must)\s+(?:have (?:full )?access to|access|view|read)\s+([^.!?]+)", re.I)


def ordered_words(text):
    tokens = [WORDS.get(w, w) for w in re.findall(r"[a-z0-9]+", text.casefold()) if w not in STOP]
    if {"notify", "email", "order", "confirm"}.issubset(tokens):
        tokens = [w for w in tokens if w != "customer"]
    return tuple(tokens)


def words(text):
    return tuple(sorted(ordered_words(text)))


def equivalent_text(left, right):
    a, b = ordered_words(left), ordered_words(right)
    if a == b:
        return True
    # Notification paraphrases may reorder the event and delivery channel.
    return {"notify", "email", "order", "confirm"}.issubset(a) and sorted(a) == sorted(b)


def statement(candidate):
    # Verified quotations retain qualifiers that a short requirement title may omit.
    quotes = [e.get("quote", "") for e in candidate.get("evidence", []) if e.get("verified", True)]
    return " ".join(quotes) or candidate.get("description") or candidate.get("title", "")


@dataclass(frozen=True)
class Comparison:
    relation: str
    category: str = ""
    reason: str = ""


def compare(row, candidate):
    old = row.description or row.title
    new = statement(candidate)
    same_id = (row.identity_key or requirement_identity(row.title)) == candidate["identity_key"]
    same_scope = row.category == candidate.get("category") or "general" in {row.category, candidate.get("category")}
    a, b = words(old), words(new)
    if same_scope and any(equivalent_text(e.get("quote", ""), new) for e in row.evidence or [] if e.get("verified")):
        return Comparison("duplicate", reason="The verified statement is already recorded.")
    if same_id and row.disposition in {"included", "excluded"} and candidate.get("disposition") in {"included", "excluded"} and row.disposition != candidate["disposition"]:
        return Comparison("conflict", "polarity", "The same decision is included in one source and excluded in another.")
    old_value, new_value = row.canonical_value, candidate.get("canonical_value")
    if same_id and old_value is not None and new_value is not None and old_value != new_value:
        if isinstance(old_value, list) and isinstance(new_value, list) and ADDITIVE.search(new) and not EXCLUSIVE.search(old):
            return Comparison("additional_detail", reason="The update explicitly adds to this decision.")
        return Comparison("potential_conflict", "value", "The canonical decision values differ.")
    if same_scope and equivalent_text(old, new):
        return Comparison("duplicate", reason="Equivalent normalized statements.")
    if not same_scope:
        return Comparison("unknown", reason="Different categories or scopes.")
    if same_id and old_value is not None and new_value is not None and old_value == new_value:
        return Comparison("duplicate", reason="The canonical decision values agree.")
    if CHANGE.search(new) and same_id:
        return Comparison("potential_conflict", "explicit_change", "The update requests a change to an existing decision.")
    access_old, access_new = ACCESS.search(old), ACCESS.search(new)
    if access_old and access_new and EXCLUSIVE.search(old) and not NEGATIVE.search(new):
        if words(access_old.group(2)) == words(access_new.group(2)) and words(access_old.group(1)) != words(access_new.group(1)):
            return Comparison("potential_conflict", "access_control", "A different stakeholder requests access to an exclusively scoped resource.")
    # Only compare polarity when the remaining statement has the same scope.
    strip_qualifiers = lambda s: tuple(w for w in ordered_words(s) if w not in {"not", "never", "only", "also", "cannot"})
    if strip_qualifiers(old) == strip_qualifiers(new) and bool(NEGATIVE.search(old)) != bool(NEGATIVE.search(new)):
        return Comparison("conflict", "boolean", "The same scoped statement is both required and prohibited.")
    x, y = NUMBER.search(old), NUMBER.search(new)
    if x and y and x.group(2).casefold().rstrip("s") == y.group(2).casefold().rstrip("s"):
        if strip_qualifiers(NUMBER.sub("quantity", old)) == strip_qualifiers(NUMBER.sub("quantity", new)) and x.group(1) != y.group(1):
            return Comparison("potential_conflict", "numeric", "The same constraint specifies different quantities.")
    overlap = set(a) & set(b)
    if same_id and EXCLUSIVE.search(old) and EXCLUSIVE.search(new) and a != b:
        return Comparison("potential_conflict", "exclusive", "The same decision has different exclusive choices.")
    if same_id and ADDITIVE.search(new) and not NEGATIVE.search(new) and not EXCLUSIVE.search(old):
        return Comparison("additional_detail", reason="The update explicitly adds information to this decision.")
    if same_id and old_value is not None and new_value is not None and old_value != new_value:
        return Comparison("potential_conflict", "value", "The canonical decision values differ.")
    if same_id and (bool(NEGATIVE.search(old)) != bool(NEGATIVE.search(new)) or EXCLUSIVE.search(old) or EXCLUSIVE.search(new)):
        return Comparison("potential_conflict", "scope", "The same decision has different scope or polarity.")
    return Comparison("unknown", reason="Meaning or scope needs review." if overlap else "No reliable equivalence.")


def conflict_key(row, candidate, category):
    text = repr((row.id, category, words(row.description or row.title), row.canonical_value,
                 words(statement(candidate)), candidate.get("canonical_value")))
    return sha256(text.encode()).hexdigest()


def record_review(db, row, source, candidate, comparison):
    key = conflict_key(row, candidate, comparison.category)
    existing = next((c for c in row.conflicts if (c.review_details or {}).get("key") == key), None)
    if existing:
        details = dict(existing.review_details or {})
        details["source_ids"] = sorted(set(details.get("source_ids", [])) | {source.id})
        existing.review_details = details
        return existing
    details = {
        "key": key, "category": comparison.category, "certainty": comparison.relation,
        "previous_text": row.description or row.title, "incoming_text": statement(candidate),
        "previous_value": row.canonical_value, "incoming_value": candidate.get("canonical_value"),
        "previous_evidence": list(row.evidence or []), "incoming_evidence": candidate.get("evidence", []),
        "source_ids": [source.id], "owner": row.decision_owner,
        "previous_status": row.status,
        "decision_identity": row.identity_key, "requirement_category": row.category,
        "project_revision": db.scalar(select(Project.state_revision).where(Project.id == row.project_id)),
    }
    conflict = RequirementConflict(requirement=row, source_id=source.id,
        previous_disposition=row.disposition or "included", incoming_disposition=candidate.get("disposition", "included"),
        summary=comparison.reason, review_details=details)
    db.add(conflict)
    row.status = "unclear"
    row.disposition = "conflicting" if comparison.relation == "conflict" else "uncertain"
    row.review_state = "required"
    row.uncertainty_reason = comparison.reason
    db.flush()
    return conflict


def reconcile_reviewed_requirements(db, project, source, candidates, semantic_matches=None):
    """Wrap the existing reconciler for updates, protecting confirmed decisions."""
    rows = db.scalars(select(Requirement).where(Requirement.project_id == project.id)
                      .order_by(Requirement.created_at, Requirement.id).with_for_update()).all()
    mapping, review = {}, []
    semantic_matches = semantic_matches or {}
    for index, candidate in enumerate(candidates):
        exact = [r for r in rows if (r.identity_key or requirement_identity(r.title)) == candidate["identity_key"]]
        proposals = semantic_matches.get(index, [])
        # A semantic proposal can link different titles only after the provider's
        # quotations and project-local IDs have been validated.
        if len(proposals) == 1:
            proposal = proposals[0]
            target = next((r for r in rows if r.id == proposal.requirement_id), None)
            if target is not None:
                from app.services.decision_intelligence import numeric_difference
                unit = numeric_difference(proposal.previous_quote, proposal.incoming_quote)
                if unit:
                    result = Comparison("conflict", "numeric", f"The same {unit} constraint has different values.")
                elif proposal.relation == "conflict":
                    result = Comparison("potential_conflict", "semantic", proposal.reason[:1000] or
                        "The sources give incompatible decisions for the same scope.")
                elif proposal.relation == "duplicate":
                    result = Comparison("duplicate")
                elif proposal.relation == "addition":
                    result = Comparison("additional_detail")
                else:
                    result = Comparison("potential_conflict", "uncertain_relationship",
                        "The relationship between these decisions needs review.")
                mapping[candidate["identity_key"]] = target.id
                if result.relation in {"conflict", "potential_conflict"}:
                    record_review(db, target, source, candidate, result)
                else:
                    _add_evidence(db, target, candidate.get("evidence", []))
                    if result.relation == "additional_detail":
                        detail = statement(candidate)
                        if detail and detail not in (target.description or ""):
                            target.description = f"{target.description}\n{detail}"
                continue
        if len(proposals) > 1:
            # Never choose a target arbitrarily when multiple decisions are plausible.
            row = Requirement(project_id=project.id, **candidate)
            row.status, row.disposition, row.review_state = "unclear", "uncertain", "required"
            row.uncertainty_reason = "Several existing decisions may match this statement."
            db.add(row)
            db.flush()
            _add_evidence(db, row, candidate.get("evidence", []))
            rows.append(row)
            mapping[candidate["identity_key"]] = row.id
            review.append({"title": candidate["title"], "reason": row.uncertainty_reason})
            continue
        matches = [(r, compare(r, candidate)) for r in (exact or rows)]
        reliable = [(r, c) for r, c in matches if c.relation in {"duplicate", "additional_detail", "conflict", "potential_conflict"}]
        if len(reliable) != 1:
            if exact:
                if len(exact) == 1:
                    row = exact[0]
                    if row.status == "missing" and row.review_state == "clear":
                        _, updated, notes = reconcile_requirements(db, project, source, [candidate])
                        mapping.update(updated)
                        review.extend(notes)
                        continue
                    record_review(db, row, source, candidate, Comparison(
                        "potential_conflict", "uncertain_relationship",
                        "The update targets this decision, but its relationship to the existing statement needs review."))
                    mapping[candidate["identity_key"]] = row.id
                review.append({"title": candidate["title"], "reason": "Multiple or uncertain decision matches require review."})
                continue
            # Do not let a fuzzy title match silently overwrite a distinct decision.
            row = Requirement(project_id=project.id, **candidate)
            if any(_match_score(existing, candidate) >= 0.90 for existing in rows):
                row.status, row.review_state = "unclear", "required"
                row.disposition = "uncertain"
                row.uncertainty_reason = "A similar requirement exists; review whether the scopes match."
                review.append({"title": candidate["title"], "reason": row.uncertainty_reason})
            db.add(row)
            db.flush()
            _add_evidence(db, row, candidate.get("evidence", []))
            if candidate.get("disposition") == "conflicting":
                _record_conflict(db, row, source, "included", "excluded",
                    candidate.get("uncertainty_reason") or "The source contains conflicting scope decisions.")
            rows.append(row)
            mapping[candidate["identity_key"]] = row.id
            continue
        row, result = reliable[0]
        mapping[candidate["identity_key"]] = row.id
        if result.relation in {"conflict", "potential_conflict"}:
            record_review(db, row, source, candidate, result)
        else:
            _add_evidence(db, row, candidate.get("evidence", []))
            if result.relation == "additional_detail":
                detail = statement(candidate)
                if detail and detail not in (row.description or ""):
                    row.description = f"{row.description}\n{detail}"
                if isinstance(row.canonical_value, list) and isinstance(candidate.get("canonical_value"), list):
                    row.canonical_value = list(dict.fromkeys([*row.canonical_value, *candidate["canonical_value"]]))
    return rows, mapping, review

"""Conservative, deterministic comparison of evidence-backed project decisions."""
import re
from dataclasses import dataclass
from hashlib import sha256

from sqlalchemy import select

from app.engines import requirement_identity
from app.models import Project, Requirement, RequirementConflict
from app.services.reconciliation import _add_evidence, reconcile_requirements

WORDS = {
    "customers": "customer", "users": "user", "members": "member", "doctors": "doctor",
    "receptionists": "receptionist", "emails": "email", "notifications": "notification",
    "orders": "order", "receive": "notify", "send": "notify", "sent": "notify",
    "confirmation": "confirm", "confirmed": "confirm", "logging": "login", "log": "login",
    "accessing": "access", "allowed": "allow", "permitted": "allow", "must": "should",
}
STOP = {"a", "an", "the", "to", "for", "using", "by", "after", "when", "be", "should", "can", "able", "with"}
NEGATIVE = re.compile(r"\b(?:not|never|cannot|can't|mustn't|without|disable|disabled|prohibit)\b", re.IGNORECASE)
CHANGE = re.compile(r"\b(?:changed? (?:our |the )?(?:decision|requirement|policy)|replace|instead of|supersede)\b", re.IGNORECASE)
ADDITIVE = re.compile(r"\b(?:also|additionally|in addition|as well)\b", re.IGNORECASE)
EXCLUSIVE = re.compile(r"\b(?:only|exclusively|solely)\b", re.IGNORECASE)
NUMBER = re.compile(r"\b(\d+(?:\.\d+)?)\s*(members?|users?|days?|hours?|minutes?|seconds?|classes?|sessions?|percent|%)\b", re.IGNORECASE)
ACCESS = re.compile(r"\b(?:only\s+)?([\w -]+?)\s+(?:can|may|should|must)\s+(?:have (?:full )?access to|access|view|read)\s+([^.!?]+)", re.IGNORECASE)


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


def active_evidence(row):
    """Use the selected decision's evidence after a conflict is resolved."""
    resolved = sorted((c for c in row.conflicts if c.resolution_status == "resolved"),
                      key=lambda c: (c.created_at, c.id), reverse=True)
    for conflict in resolved:
        details = conflict.review_details or {}
        choice = (details.get("resolution") or {}).get("choice") or (
            details.get("workspace_action") or {}).get("action")
        if choice in {"previous", "incoming"}:
            selected = details.get(choice + "_evidence") or []
            return [e for e in selected if e.get("verified") and e.get("quote")]
        if choice == "revised":
            # A revised decision may be manually supplied without a source quote.
            return [e for e in (row.evidence or []) if e.get("verified")
                    and e.get("quote") == (row.description or "").strip()]
    return [e for e in (row.evidence or []) if e.get("verified") and e.get("quote")]


def decision_scope(title):
    # Ignore labels describing the decision itself, retaining actor/resource
    # qualifiers. This is deliberately stricter than fuzzy title similarity.
    generic = {"choice", "selection", "decision", "requirement", "policy", "configuration"}
    return tuple(w for w in ordered_words(title) if w not in generic)


def same_decision_scope(row, candidate):
    if (row.identity_key or requirement_identity(row.title)) == candidate["identity_key"]:
        return True
    a, b = decision_scope(row.title), decision_scope(candidate["title"])
    return bool(a and a == b and row.category == candidate.get("category"))


def compare(row, candidate):
    old = row.description or row.title
    new = statement(candidate)
    same_id = same_decision_scope(row, candidate)
    same_scope = row.category == candidate.get("category") or "general" in {row.category, candidate.get("category")}
    a, b = words(old), words(new)
    if same_scope and any(equivalent_text(e.get("quote", ""), new) for e in active_evidence(row)):
        return Comparison("duplicate", reason="The verified statement is already recorded.")
    # Compare normalized units even when the model omitted structured values.
    # Restrict this fallback to the same decision identity and one quantity
    # per dimension, so unrelated numbers in a broad quote cannot conflict.
    if same_id:
        from app.services.decision_intelligence import quantities
        old_quantities, new_quantities = quantities(old), quantities(new)
        for unit in old_quantities.keys() & new_quantities.keys():
            if (len(old_quantities[unit]) == len(new_quantities[unit]) == 1
                and old_quantities[unit] != new_quantities[unit]
                and len(old_quantities) == len(new_quantities) == 1):
                return Comparison("potential_conflict", "numeric",
                                  "The same decision specifies different quantities or amounts.")
    if same_id:
        def policy_polarity(text):
            match = re.search(
                r"\b(?:is|are|be)\s+(not\s+)?(supported|allowed|permitted|enabled|included|"
                r"prohibited|disallowed|disabled|excluded|required|mandatory|optional)\b", text, re.IGNORECASE)
            if not match:
                return None
            word = match.group(2).casefold()
            negative = word in {"prohibited", "disallowed", "disabled", "excluded"}
            return negative != bool(match.group(1))
        old_policy, new_policy = policy_polarity(old), policy_polarity(new)
        if old_policy is not None and new_policy is not None and old_policy != new_policy:
            return Comparison("conflict", "boolean", "The same policy is both permitted and prohibited.")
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
    if same_id and sorted(strip_qualifiers(old)) == sorted(strip_qualifiers(new)) and (
        bool(NEGATIVE.search(old)) != bool(NEGATIVE.search(new))
    ):
        return Comparison("potential_conflict", "scope", "The same scoped decision has different polarity.")
    return Comparison("unknown", reason="Meaning or scope needs review." if overlap else "No reliable equivalence.")


def conflict_key(row, candidate, category):
    text = repr((row.id, category, words(row.description or row.title), row.canonical_value,
                 words(statement(candidate)), candidate.get("canonical_value")))
    return sha256(text.encode()).hexdigest()


def record_review(db, row, source, candidate, comparison, previous_text=None):
    key = conflict_key(row, candidate, comparison.category)
    existing = next((c for c in row.conflicts if c.resolution_status == "open"
                     and (c.review_details or {}).get("key") == key), None)
    if existing:
        details = dict(existing.review_details or {})
        details["source_ids"] = sorted(set(details.get("source_ids", [])) | {source.id})
        existing.review_details = details
        return existing
    # Store only the specific source clause used for this comparison.
    available = active_evidence(row)
    if previous_text:
        prior_evidence = _narrow_evidence(available, previous_text)
    elif len(available) == 1:
        prior_evidence = available
        previous_text = available[0]["quote"]
    else:
        ranked = sorted(available, key=lambda e: len(set(words(e["quote"])) & set(words(row.description or row.title))),
                        reverse=True)
        if ranked:
            score = lambda e: len(set(words(e["quote"])) & set(words(row.description or row.title)))
            if score(ranked[0]) > 0 and (len(ranked) == 1 or score(ranked[0]) > score(ranked[1])):
                prior_evidence = [ranked[0]]
                previous_text = ranked[0]["quote"]
            else:
                prior_evidence = []
        else:
            prior_evidence = []
    if not prior_evidence or not candidate.get("evidence"):
        return None
    details = {
        "key": key, "category": comparison.category, "certainty": comparison.relation,
        "previous_text": previous_text or row.description or row.title, "incoming_text": statement(candidate),
        "previous_value": row.canonical_value, "incoming_value": candidate.get("canonical_value"),
        "previous_evidence": prior_evidence, "incoming_evidence": candidate.get("evidence", []),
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


def _narrow_evidence(evidence, quote):
    """Keep the exact verified clause and its original source offsets."""
    for item in evidence:
        original = item.get("quote", "")
        if item.get("verified") and quote and quote in original:
            offset = item["start_offset"] + original.index(quote)
            return [{**item, "quote": quote, "start_offset": offset,
                     "end_offset": offset + len(quote)}]
    return []


UNDECIDED = re.compile(
    r"\b(?:no preference|not decided|undecided|not sure|unsure|not specified|"
    r"to be determined|to be confirmed|when applicable)\b|^\s*(?:tbd|n/?a)\s*[.!]?\s*$", re.IGNORECASE
)


def _meaningful_choice(quote):
    if not quote or "?" in quote or UNDECIDED.search(quote):
        return False
    # Reject a lone unpronounceable token while retaining acronyms and numbers.
    tokens = re.findall(r"[A-Za-z0-9]+", quote)
    if len(tokens) == 1 and tokens[0].islower() and not re.search(r"[aeiouy0-9]", tokens[0]):
        return False
    return bool(tokens or re.search(r"[^\W\d_]", quote, re.UNICODE))


def reconcile_reviewed_requirements(db, project, source, candidates, semantic_matches=None):
    """Reconcile explicit evidence without turning missing decisions into conflicts."""
    rows = db.scalars(select(Requirement).where(Requirement.project_id == project.id)
                      .order_by(Requirement.created_at, Requirement.id).with_for_update()).all()
    mapping, review = {}, []
    comparison_incomplete = getattr(semantic_matches, "incomplete", False)
    semantic_matches = semantic_matches or {}
    if comparison_incomplete:
        review.append({"title": "Decision comparison incomplete",
                       "reason": "Some comparisons could not be completed. Retry analysis or review the new decisions."})
    for index, candidate in enumerate(candidates):
        identity = candidate["identity_key"]
        source_statement = statement(candidate).strip()
        if (candidate.get("status", "confirmed") == "confirmed" and candidate.get("evidence")
            and re.fullmatch(r"[a-z]+", source_statement)
            and not _meaningful_choice(source_statement)):
            review.append({"title": candidate["title"],
                "reason": "The supplied text does not establish a clear decision."})
            continue
        exact = [r for r in rows if (r.identity_key or requirement_identity(r.title)) == identity
                 or requirement_identity(r.title) == requirement_identity(candidate["title"])]
        # Discovery also returns unanswered questions. They cannot contradict an
        # established decision, and must never replace its evidence or status.
        proposals = semantic_matches.get(index, [])
        explicit_review = (candidate.get("status") == "unclear"
            and candidate.get("evidence") and any(p.relation == "conflict"
                and _meaningful_choice(p.incoming_quote) for p in proposals))
        if (candidate.get("status", "confirmed") != "confirmed" and not explicit_review) or not candidate.get("evidence"):
            if len(exact) == 1:
                row = exact[0]
                mapping[identity] = row.id
                if (row.status == "confirmed" and candidate.get("evidence")
                    and row.canonical_value is not None and candidate.get("canonical_value") is not None
                    and row.canonical_value != candidate["canonical_value"]
                    and _meaningful_choice(statement(candidate))):
                    result = compare(row, candidate)
                    if result.relation in {"conflict", "potential_conflict"}:
                        if record_review(db, row, source, candidate, result):
                            continue
                if row.status == "missing" and candidate.get("status") != "missing":
                    _, updated, notes = reconcile_requirements(db, project, source, [candidate])
                    mapping.update(updated)
                    review.extend(notes)
                continue
            # Keep genuinely new unresolved decisions available for clarification.
            row = Requirement(project_id=project.id, **candidate)
            db.add(row)
            db.flush()
            _add_evidence(db, row, candidate.get("evidence", []))
            if candidate.get("disposition") == "conflicting" and candidate.get("evidence"):
                # An extraction label alone does not establish an evidence pair.
                # Retain the source and request review instead of inventing one.
                review.append({"title": candidate["title"],
                    "reason": "The source was classified as conflicting. Review its evidence to identify both decisions."})
            rows.append(row)
            mapping[identity] = row.id
            continue

        if len(proposals) == 1:
            proposal = proposals[0]
            target = next((r for r in rows if r.id == proposal.requirement_id), None)
            evidence = _narrow_evidence(candidate["evidence"], proposal.incoming_quote)
            previous = _narrow_evidence(active_evidence(target), proposal.previous_quote) if target else []
            if target and evidence and previous:
                mapping[identity] = target.id
                narrowed = {**candidate, "evidence": evidence}
                if proposal.relation == "conflict":
                    if equivalent_text(proposal.previous_quote, proposal.incoming_quote):
                        _add_evidence(db, target, evidence)
                    elif (_meaningful_choice(proposal.previous_quote)
                        and _meaningful_choice(proposal.incoming_quote)
                        and proposal.previous_quote.strip() != proposal.incoming_quote.strip()
                        and proposal.reason.strip()):
                        from app.services.decision_intelligence import numeric_difference
                        unit = numeric_difference(proposal.previous_quote, proposal.incoming_quote)
                        result = Comparison("potential_conflict", "numeric" if unit else "semantic",
                                            proposal.reason[:1000])
                        record_review(db, target, source, narrowed, result,
                                      previous_text=proposal.previous_quote)
                    else:
                        review.append({"title": candidate["title"],
                            "reason": "A decision remains unspecified; the confirmed requirement was preserved."})
                elif proposal.relation in {"duplicate", "addition"}:
                    _add_evidence(db, target, evidence)
                    if proposal.relation == "addition" and proposal.incoming_quote not in (target.description or ""):
                        target.description = f"{target.description}\n{proposal.incoming_quote}"
                else:
                    review.append({"title": candidate["title"],
                        "reason": "The relationship needs review; the existing decision was preserved."})
                continue
        if len(proposals) > 1:
            # Distinct, explicitly matched contradictions can each be reviewed.
            # Never choose an arbitrary target for an ambiguous relationship.
            conflicts = [p for p in proposals if p.relation == "conflict"
                         and _meaningful_choice(p.previous_quote)
                         and _meaningful_choice(p.incoming_quote) and p.reason.strip()]
            recorded = []
            for proposal in conflicts:
                target = next((r for r in rows if r.id == proposal.requirement_id), None)
                evidence = _narrow_evidence(candidate["evidence"], proposal.incoming_quote)
                if target and evidence and _narrow_evidence(active_evidence(target), proposal.previous_quote):
                    result = Comparison("potential_conflict", "semantic", proposal.reason[:1000])
                    if record_review(db, target, source, {**candidate, "evidence": evidence}, result,
                                     previous_text=proposal.previous_quote):
                        recorded.append(target.id)
            if len(set(recorded)) == 1:
                mapping[identity] = recorded[0]
                continue
            review.append({"title": candidate["title"],
                           "reason": "Several decisions may match. Review the source before linking them."})
            if exact:
                if len(exact) == 1:
                    mapping[identity] = exact[0].id
                continue
            candidate = {**candidate, "status": "unclear", "disposition": "uncertain",
                         "review_state": "required",
                         "uncertainty_reason": "Several existing decisions may match this statement."}

        if not exact and not proposals:
            scoped = [r for r in rows if same_decision_scope(r, candidate)
                      and r.status == "confirmed" and r.disposition in {"included", "excluded"}]
            if len(scoped) == 1:
                exact = scoped
        if len(exact) == 1:
            row = exact[0]
            mapping[identity] = row.id
            if (row.status in {"missing", "unclear"} and row.review_state == "clear"
                and not any(c.resolution_status == "open" for c in row.conflicts)
                and not row.canonical_value and not (row.manual_fields or [])
                and candidate.get("status", "confirmed") == "confirmed"):
                for field in ("description", "status", "kind", "canonical_value", "disposition",
                              "review_state", "uncertainty_reason"):
                    if field in candidate:
                        setattr(row, field, candidate[field])
                _add_evidence(db, row, candidate.get("evidence", []))
                continue
            if row.status == "missing" and row.review_state == "clear":
                _, updated, notes = reconcile_requirements(db, project, source, [candidate])
                mapping.update(updated)
                review.extend(notes)
                continue
            result = compare(row, candidate)
            if result.relation in {"conflict", "potential_conflict"}:
                # Generic titles, exclusivity words and absent values alone do
                # not establish two opposing decisions.
                explicit = (result.category in {"polarity", "boolean", "value", "numeric", "access_control", "exclusive", "explicit_change", "scope"}
                            and _meaningful_choice(statement(candidate))
                            and _meaningful_choice(row.description or row.title))
                if explicit and record_review(db, row, source, candidate, result):
                    pass
                else:
                    review.append({"title": candidate["title"],
                        "reason": "The relationship is uncertain. The existing decision was preserved."})
            elif result.relation in {"duplicate", "additional_detail"}:
                _add_evidence(db, row, candidate.get("evidence", []))
                if result.relation == "additional_detail":
                    detail = statement(candidate)
                    if detail and detail not in (row.description or ""):
                        row.description = f"{row.description}\n{detail}"
            elif (row.status == "confirmed" and row.disposition == candidate.get("disposition")
                  and candidate["identity_key"] == row.identity_key
                  and candidate.get("status", "confirmed") == "confirmed"):
                # The same explicit identity can have a differently worded
                # supporting quote. Keep the decision and attach its evidence.
                _add_evidence(db, row, candidate.get("evidence", []))
            else:
                review.append({"title": candidate["title"],
                    "reason": "The existing decision was preserved pending review of the new statement."})
            continue

        # A failed comparison cannot establish that a related statement is new.
        # Preserve plausible overlaps for review without changing confirmed rows.
        if comparison_incomplete and not proposals:
            query = set(decision_scope(candidate["title"]))
            if any(r.category == candidate["category"] and len(query & set(decision_scope(r.title))) >= 2
                   for r in rows if r.status == "confirmed"):
                candidate = {**candidate, "status": "unclear", "disposition": "uncertain",
                             "review_state": "required",
                             "uncertainty_reason": "Comparison with existing decisions was incomplete."}
        # Cross-title relationships require validated semantic evidence.
        row = Requirement(project_id=project.id, **candidate)
        db.add(row)
        db.flush()
        _add_evidence(db, row, candidate.get("evidence", []))
        rows.append(row)
        mapping[identity] = row.id
    return rows, mapping, review

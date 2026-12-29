"""Conservative question consolidation shared by drafts and client sessions."""
import re
from hashlib import sha256

from app.services.questionnaire import equivalent_decisions


def wording(text):
    return " ".join(re.findall(r"[^\W_]+", (text or "").casefold(), re.UNICODE))


def shared_topic(left, right, text):
    stop = {"the", "a", "an", "of", "for", "and", "your", "what", "which", "should",
            "website", "portfolio", "design", "visual", "interface", "project", "client",
            "preference", "preferences", "details", "decision"}
    a = set(wording(left.title).split()) - stop
    b = set(wording(right.title).split()) - stop
    return bool(a and b and (a <= b or b <= a) and a & b & set(wording(text).split()))


def same_decision(left, right):
    if (left.decision_owner == right.decision_owner and left.disposition != "conflicting"
        and right.disposition != "conflicting" and
        (left.id == right.id or left.identity_key and left.identity_key == right.identity_key)):
        return True
    if equivalent_decisions(left, right):
        return True
    if (left.category != right.category or left.decision_owner != right.decision_owner
        or left.disposition == "conflicting" or right.disposition == "conflicting"
        or set(left.parent_requirement_ids or []) != set(right.parent_requirement_ids or [])):
        return False
    if len(set(wording(left.title).split()) & set(wording(right.title).split())) < 2:
        return False
    # Initial intake decisions often have no parent yet. Use the same
    # conservative title-and-description matcher used for derived decisions.
    from app.services.discovery import _decision_titles_are_close_aliases
    return _decision_titles_are_close_aliases(left, right)


def linked_equivalent(ids, by_id, text):
    if not ids or any(rid not in by_id for rid in ids):
        return False
    first = by_id[ids[0]]
    return all(first.decision_owner == row.decision_owner
               and first.disposition != "conflicting" and row.disposition != "conflicting"
               and (same_decision(first, row) or
                    first.category == row.category and shared_topic(first, row, text))
               for row in (by_id[rid] for rid in ids[1:]))


def consolidate_questions(questions, rows, answers=None, *, projection=False):
    """Keep one prompt per decision and retain all linked requirement IDs."""
    answers = answers or {}
    rows = list(rows)
    by_id = {row.id: row for row in rows}
    groups = []
    for index, question in enumerate(questions):
        if not question.get("id"):
            key = repr((question.get("text"), question.get("related_requirement_ids")))
            question = {**question, "id": sha256(key.encode()).hexdigest()}
        ids = list(dict.fromkeys([*(question.get("related_requirement_ids") or []),
                                  *(question.get("associated_requirement_ids") or [])]))
        # Unlinked prompts can occur in generated drafts. Consolidate exact
        # repeats only when their decision context is also identical.
        exact = next((group for group in groups
                      if wording(question.get("text"))
                      and wording(question.get("text")) == wording(group["question"].get("text"))
                      and set(ids) == set(group["ids"])
                      and question.get("conflict_id") == group["question"].get("conflict_id")
                      and (question.get("internal_intent") or "") == (group["question"].get("internal_intent") or "")),
                     None)
        if exact is not None:
            exact["members"].append(question["id"])
            if question["id"] in answers and exact["question"]["id"] not in answers:
                exact["question"] = dict(question)
            continue
        if len(ids) > 1 and not linked_equivalent(ids, by_id, question.get("text")):
            groups.append({"index": index, "question": dict(question), "ids": ids, "members": [question["id"]]})
            continue
        if question.get("conflict_id") or not ids or any(rid not in by_id for rid in ids):
            groups.append({"index": index, "question": dict(question), "ids": ids, "members": [question["id"]]})
            continue
        match = None
        for group in groups:
            other = group["question"]
            if other.get("conflict_id") or not group["ids"] or any(rid not in by_id for rid in group["ids"]):
                continue
            left, right = by_id[ids[0]], by_id[group["ids"][0]]
            same_wording = (wording(question.get("text")) and
                            wording(question.get("text")) == wording(other.get("text")) and
                            left.category == right.category and left.decision_owner == right.decision_owner and
                            shared_topic(left, right, question.get("text")) and
                            left.disposition != "conflicting" and right.disposition != "conflicting")
            if set(ids) & set(group["ids"]) or same_decision(left, right) or same_wording:
                match = group
                break
        if match is None:
            groups.append({"index": index, "question": dict(question), "ids": ids, "members": [question["id"]]})
        else:
            match["ids"] = list(dict.fromkeys([*match["ids"], *ids]))
            match["members"].append(question["id"])
            if question["id"] in answers and match["question"]["id"] not in answers:
                match["question"] = dict(question)
    result = []
    for group in groups:
        q = group["question"]
        ids = group["ids"]
        if ids and not q.get("conflict_id") and all(rid in by_id for rid in ids):
            primary = by_id[ids[0]]
            ids = list(dict.fromkeys([*ids, *(row.id for row in rows
                if (projection or row.status in {"missing", "unclear"}) and same_decision(primary, row))]))
        # Confirmed evidence can satisfy an equivalent unresolved alias. Keep
        # conflict-review questions and all underlying records untouched.
        if projection and not q.get("conflict_id") and ids and all(rid in by_id for rid in ids):
            if any(by_id[rid].status == "confirmed" and by_id[rid].review_state == "clear"
                   and by_id[rid].disposition in {"included", "excluded"}
                   and any(e.get("verified") and e.get("quote") for e in (by_id[rid].evidence or []))
                   for rid in ids) and not any(by_id[rid].review_state == "required" for rid in ids):
                continue
        if projection and ids:
            primary = (q.get("related_requirement_ids") or ids)[0]
            q["related_requirement_ids"] = [primary]
            q["associated_requirement_ids"] = ids
        elif ids:
            q["related_requirement_ids"] = ids
        q["associated_question_ids"] = list(dict.fromkeys([
            *(q.get("associated_question_ids") or []), *group["members"]]))
        result.append(q)
    # Identical generic wording can also refer to genuinely different decisions.
    # Keep those questions and make their separate subjects explicit.
    counts = {}
    for q in result:
        counts[wording(q.get("text"))] = counts.get(wording(q.get("text")), 0) + 1
    for q in result:
        if counts[wording(q.get("text"))] > 1:
            linked = [by_id[rid] for rid in q.get("related_requirement_ids", []) if rid in by_id]
            if linked:
                q["text"] = f"{q['text'].rstrip()} ({linked[0].title})"
    return result

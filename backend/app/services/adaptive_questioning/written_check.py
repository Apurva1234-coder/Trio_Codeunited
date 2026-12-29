"""Session-only written-answer checks for the adaptive questionnaire."""
import hashlib
import json
import re
from types import SimpleNamespace

from app.services.adaptive_questioning.engine import normalize_answer
from app.services.answer_validation import text_issue
from app.engines import requirement_identity
from app.services.adaptive_questioning.engine import derived_id, draft_question_id


def fingerprint(answer):
    return hashlib.sha256(json.dumps(answer, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def visual_kind(question, rows=()):
    """Classify the requested preference using wording and decision context."""
    if question.get("visual_kind") in {"style", "palette", "typography"}:
        return question["visual_kind"]
    context = " ".join([question.get("text", ""), question.get("internal_intent", ""),
                        *question.get("related_identity_keys", []),
                        *(f"{r.title} {r.identity_key}" for r in rows)])
    text = re.sub(r"[_-]+", " ", context.casefold())
    if re.search(r"\b(typography|typefaces?|font famil(?:y|ies)|font styles?|fonts?)\b", text) and (
        not re.search(r"\bfont size\b", text) or re.search(r"\b(font style|font family|typography|typeface)\b", text)
    ):
        return "typography"
    if re.search(r"\b(palettes?|colou?r schemes?|colou?r palettes?)\b", text):
        return "palette"
    design_context = re.search(r"\b(website|portfolio|site|web|interface|ui|app|application|design|branding|brand|visual|aesthetic)\b", text)
    if design_context and re.search(r"\bcolou?rs?\b", text) and not re.search(r"\b(status|warning|error|notification)\b", text):
        return "palette"
    if design_context and re.search(r"\b(style|appearance|aesthetics?|visual direction|look and feel|look|design preference)\b", text):
        return "style"
    return None


def visual_presentation_kinds(question):
    """Presentation hints for combined design questions, independent of answer classification."""
    primary = visual_kind(question)
    if not primary:
        return []
    text = re.sub(r"[_-]+", " ", question.get("text", "").casefold())
    kinds = {primary}
    # "Font style" is a typography preference, not a website style preference.
    style_text = re.sub(r"\b(?:font|typeface|typography|heading|body text)\s+styles?\b", "", text)
    if re.search(r"\b(style|aesthetic|look and feel|visual direction)\b", style_text):
        kinds.add("style")
    if re.search(r"\b(palettes?|colou?rs?|colou?r schemes?)\b", text):
        kinds.add("palette")
    if re.search(r"\b(typography|fonts?|typefaces?)\b", text):
        kinds.add("typography")
    return [kind for kind in ("style", "palette", "typography") if kind in kinds]


def visual_index(label, kind=None):
    if kind == "typography":
        for index, pattern in ((11, r"sans.serif|sans$"), (13, r"rounded|friendly"),
                               (14, r"bold|display"), (12, r"serif|traditional")):
            if re.search(pattern, label, re.I):
                return index
    for index, pattern in ((11, r"sans.serif"), (12, r"elegant serif"),
                           (13, r"rounded"), (14, r"bold display")):
        if re.search(pattern, label, re.I):
            return index
    patterns = [
        r"modern.*(minimal|clean)|minimalist|minimal", r"professional|corporate|business",
        r"elegant|premium|luxury|classic", r"creative|colou?rful|playful",
        r"dark.*modern|dark theme|^dark$", r"custom.*style",
        r"ocean", r"warm earth", r"forest", r"monochrome", r"custom.*colou?r",
        r"(modern.*)?sans.serif", r"elegant serif", r"rounded", r"bold display",
    ]
    return next((i for i, pattern in enumerate(patterns) if re.search(pattern, label, re.I)), None)


def visual_swatches(label):
    colors = {"blue": "#2563eb", "navy": "#172554", "white": "#ffffff", "black": "#111827",
              "red": "#dc2626", "green": "#16a34a", "yellow": "#eab308", "orange": "#ea580c",
              "purple": "#9333ea", "pink": "#db2777", "grey": "#64748b", "gray": "#64748b",
              "beige": "#e5d3b3", "teal": "#0d9488", "brown": "#92400e"}
    words = re.findall(r"[a-z]+", label.casefold())
    return list(dict.fromkeys(colors[word] for word in words if word in colors))[:5]


def cached_checks(session):
    result = {}
    for entry in session.history or []:
        if entry.get("kind") == "written_check":
            for qid, check in entry.get("results", {}).items():
                if fingerprint((session.answers or {}).get(qid)) == check["fingerprint"]:
                    result[qid] = check
    return result


def add_written_followups(project_id, projection, rows, session):
    """Expose evidence-linked new decisions only inside the session projection."""
    identities = {requirement_identity(row.identity_key or row.title) for row in rows}
    questions = {q["id"]: q for q in projection["questions"]}
    for entry in session.history or []:
        if entry.get("kind") != "written_check":
            continue
        for item in entry.get("followups", []):
            parent = questions.get(item["parent_id"])
            if not parent or fingerprint((session.answers or {}).get(item["parent_id"])) != item["fingerprint"]:
                continue
            slot, question = item["slot"], dict(item["question"])
            if slot["identity_key"] in identities or question["id"] in questions:
                continue
            if len(questions) >= 128:
                projection["limit_reached"] = True
                continue
            identities.add(slot["identity_key"])
            siblings = sum(q.get("parent_id") == parent["id"] for q in questions.values()) + 1
            question.update(parent_id=parent["id"], number=f"{parent.get('number', '1')}.{siblings}",
                            depth=parent.get("depth", 0) + 1, order=len(questions), adaptive=True)
            questions[question["id"]] = question
            projection["questions"].append(question)
            projection["derived"][slot["id"]] = slot
            projection["active_ids"].append(question["id"])
            answer = (session.answers or {}).get(question["id"])
            if not answer or answer.get("value") in (None, "", []):
                projection["unanswered_ids"].append(question["id"])
            elif normalize_answer(question, answer) is None:
                projection["review_ids"].append(question["id"])


async def check_written(projection, rows, session, preferred_language="en"):
    from app.services.answer_intelligence import interpret_answers
    by_id = {row.id: row for row in rows}
    cached = cached_checks(session)
    targets = []
    for q in projection["questions"]:
        answer = (session.answers or {}).get(q["id"])
        if not answer or q["id"] in cached or answer.get("value") == "undecided":
            continue
        if not q.get("options") and q.get("question_type") not in {"short_text", "long_text"}:
            continue
        value_text = str(answer.get("value") or "").strip()
        note = (answer.get("note") or "").strip()
        text = note if q.get("options") else ": ".join(part for part in (value_text, note) if part)
        if not text or text_issue(text, q["text"]):
            continue
        ids = q.get("related_requirement_ids", [])
        if len(ids) != 1:
            continue
        row = by_id.get(ids[0])
        slot = projection.get("derived", {}).get(ids[0], {})
        targets.append({"question_id": q["id"], "requirement_id": ids[0],
            "decision_title": row.title if row else slot.get("title", q["text"]),
            "decision_description": row.description if row else slot.get("description", ""),
            "question": q["text"], "answer": text, "translation": None,
            "options": q.get("options", []), "selected_value": answer.get("value") if q.get("options") else None})
    if not targets:
        return
    analysis = await interpret_answers(targets, preferred_language)
    questions = {q["id"]: q for q in projection["questions"]}
    results = {}
    for decision in analysis.decisions:
        qid = decision.question_id
        value = None
        q = questions[qid]
        if decision.status == "resolved" and not q.get("options"):
            value = normalize_answer(q, session.answers[qid])
            # Interpret paraphrases only when the model's canonical choice is
            # supported by a literal alias in the verified answer quotation.
            if value is None and isinstance(decision.canonical_value, str):
                aliases = q.get("canonical_text_values") or {}
                quote = decision.answer_quote.casefold()
                if not re.search(r"\b(no|not|never|without|except|maybe|might)\b", quote) and any(canonical == decision.canonical_value and
                       re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", quote)
                       for alias, canonical in aliases.items()):
                    value = decision.canonical_value
        results[qid] = {"fingerprint": fingerprint(session.answers[qid]), "status": decision.status,
                        "follow_up": decision.follow_up_question, "value": value,
                        "requirement_id": decision.requirement_id}
    followups = []
    existing = {requirement_identity(row.identity_key or row.title) for row in rows}
    existing.update(requirement_identity(t["decision_title"]) for t in targets)
    existing.update(item["slot"]["identity_key"] for entry in session.history or []
                    if entry.get("kind") == "written_check" for item in entry.get("followups", [])
                    if fingerprint((session.answers or {}).get(item["parent_id"])) == item["fingerprint"])
    for candidate in analysis.new_requirements:
        identity = requirement_identity(candidate.title)
        if (candidate.status.value != "missing" or candidate.kind != "decision" or
            candidate.decision_owner not in {"client", "joint"} or identity in existing):
            continue
        parent = next((t for t in targets if results.get(t["question_id"], {}).get("status") == "resolved"
                       and candidate.evidence and all(e.quote.strip() and e.quote in t["answer"]
                                                      for e in candidate.evidence)), None)
        question = next((q for q in analysis.new_questions if candidate.title in q.related_titles), None)
        if not parent or not question:
            continue
        from app.services.questionnaire import equivalent_decisions
        proposed = SimpleNamespace(id="", identity_key=identity, title=candidate.title,
            description=candidate.description, category=candidate.category,
            decision_owner=candidate.decision_owner, disposition=candidate.disposition,
            parent_requirement_ids=[parent["requirement_id"]])
        if any(equivalent_decisions(proposed, row) for row in rows):
            continue
        # Project-scoped IDs are supplied by the caller's projection.
        project_id = projection.get("_project_id")
        if not project_id:
            continue
        rid = derived_id(project_id, identity)
        slot = {"id": rid, "identity_key": identity, "title": candidate.title,
                "description": candidate.description, "category": candidate.category,
                "kind": "decision", "decision_owner": candidate.decision_owner,
                "importance": candidate.importance, "capability": None,
                "parents": [requirement_identity(parent["decision_title"])]}
        followups.append({"parent_id": parent["question_id"],
            "fingerprint": fingerprint(session.answers[parent["question_id"]]), "slot": slot,
            "question": {"id": draft_question_id(project_id, rid), "text": question.text,
                         "question_type": question.question_type, "options": question.options,
                         "help_text": question.help_text, "related_requirement_ids": [rid]}})
        existing.add(identity)
    session.history = [*(session.history or []), {"kind": "written_check", "results": results,
                                               "followups": followups}]

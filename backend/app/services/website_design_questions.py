"""Prepare visual-direction decisions for digital-product questionnaires."""
import re
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.engines import requirement_identity
from app.models import ClarificationQuestion, Requirement, Source
from app.registries import QUESTION_TEMPLATE_REGISTRY

MARKER = "website_design_preferences"
PREFERENCES = (
    ("website design style", "What website design style would you prefer?",
     r"\b(?:minimalist|minimal|elegant|creative|brutalist|neumorphic|dark modern|modern (?:clean|minimal)|classic|corporate)\b.{0,35}\b(?:style|design|look|website|site|interface)\b|\b(?:style|design direction|look and feel)\s*(?:is|will be|:|=|should be|must be)\s*(?:a\s+)?(?:modern|minimal|elegant|creative|dark|classic|corporate|professional)\b"),
    ("website colour palette", "What colour palette would you like to use?",
     r"\b(?:colou?r(?:s| palette| scheme)?|palette|brand colou?rs?)\s*(?:is|are|will be|:|=|should be|must be|of|in)\s*(?:a\s+)?(?:#[0-9a-f]{6}|red|blue|green|pink|purple|orange|black|white|beige|teal|navy|pastel|warm|cool|neutral|monochrome)\b|\b(?:red|blue|green|pink|purple|orange|black|white|beige|teal|navy|pastel|neutral|monochrome)(?:\s+(?:and|with)\s+\w+)?\s+(?:colou?r palette|colou?r scheme|palette|colours|colors)\b"),
    ("website typography", "What font style would you prefer for headings and body text?",
     r"\b(?:typography|fonts?|typefaces?|headings|body text)\b.{0,35}\b(?:serif|sans[ -]serif|monospace|georgia|arial|inter|roboto|poppins|lato|montserrat|times new roman)\b|\b(?:serif|sans[ -]serif|monospace|georgia|arial|roboto|poppins|lato|montserrat)\s+(?:fonts?|typefaces?|typography|headings)\b"),
)
UNCERTAIN = re.compile(r"\b(?:undecided|unsure|not (?:yet |been )?decided|haven['’]?t (?:yet )?(?:chosen|selected|decided)|no preference|do not|don['’]?t|avoid|examples?|options?|compare|explore|whether|might|could|choose between)\b", re.IGNORECASE)
WEB = re.compile(r"\b(?:website|web site|web app(?:lication)?|online store|web portal|e[- ]commerce)\b", re.IGNORECASE)
DIGITAL_PRODUCT = re.compile(
    r"\b(?:website|web site|web app(?:lication)?|online store|web portal|e[- ]commerce|"
    r"mobile app(?:lication)?|app(?:lication)?|software|platform|portal|dashboard|system)\b",
    re.IGNORECASE,
)
# When the request already gives visual direction, asking the generic design
# questions again adds noise. Functional screen details alone do not count.
FRONTEND_DETAILS = re.compile(
    r"\b(?:branding|brand identity|brand materials|brand guidelines|logo|mascot|visual identity|visual style|design style|design direction|"
    r"design guidelines|design reference|look and feel|colour palette|color palette|colour scheme|"
    r"color scheme|colou?rs?|palette|typography|fonts?|typefaces?|theme|"
    r"reference (?:site|website|app)|style guide|dark mode|light mode|simple design)\b|"
    r"\b(?:modern|minimalist|minimal|classic|corporate|elegant|creative)\s+"
    r"(?:website|site|app|application|interface|design|style|look)\b",
    re.IGNORECASE,
)
DESIGN_RESOLVED = re.compile(
    r"\b(?:no preference|designer can decide|leave (?:the )?(?:design|style|visual direction) to you|"
    r"you can decide (?:the )?(?:design|style|visual direction)|simple design is (?:fine|enough))\b",
    re.IGNORECASE,
)


def has_frontend_details(text: str) -> bool:
    """Ignore design terms that the client only described as undecided."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        for clause in re.split(r"\b(?:but|however|although|yet)\b|[,;]", sentence, flags=re.IGNORECASE):
            if FRONTEND_DETAILS.search(clause) and not UNCERTAIN.search(clause):
                return True
    return False


def deactivate_generated_design_questions(db, project, draft, marker: str) -> list[str]:
    requirements = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id)))
    generated_ids = {
        row.id for row in requirements
        if row.activation_reason == marker and row.status in {"missing", "unclear"}
    }
    affected = []
    if generated_ids:
        for question in db.scalars(select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id,
            ClarificationQuestion.active.is_(True),
        )):
            if generated_ids.intersection(question.related_requirement_ids or []):
                question.active = False
                affected.append(question.id)
    return affected
ALIASES = {
    "website design style": ("design style", "web design style", "website style", "visual style", "website visual direction"),
    "website colour palette": ("website color palette", "colour palette", "color palette", "website colour scheme", "website color scheme"),
    "website typography": ("typography", "font style", "website font style", "website fonts", "font family"),
}
EXTRA_PATTERNS = {
    "website design style": r"\b(?:website|site|web app)\s+(?:should be|will be|must be|is)\s+(?:a\s+)?(?:modern|minimalist|minimal|elegant|creative|dark|classic|corporate)\b|\bprefer\s+(?:a\s+)?(?:modern\s+minimal(?:ist)?|minimalist|elegant|brutalist|neumorphic)\s+(?:style|design|website|look)\b",
    "website colour palette": r"\b(?:use|prefer)\s+(?:red|blue|green|pink|purple|orange|black|white|beige|teal|navy)(?:\s+and\s+\w+)?\s+(?:for|on)\s+(?:the\s+)?website\b",
    "website typography": r"\b(?:use|prefer)\s+(?:georgia|arial|inter|roboto|poppins|lato|montserrat|serif|sans[ -]serif|monospace)\s+for\s+(?:the\s+)?(?:headings|body text|typography)\b",
}


def specified_quote(pattern, sources):
    for source in reversed(sources):
        for match in re.finditer(r"[^.!?\n]+[.!?]?", source.original_text):
            sentence = match.group().strip()
            if not sentence.endswith("?") and not UNCERTAIN.search(sentence) and re.search(pattern, sentence, re.IGNORECASE):
                start = source.original_text.find(sentence, match.start())
                return {"source_id": source.id, "quote": sentence, "start_offset": start,
                        "end_offset": start + len(sentence), "verified": True}
    return None


def prepare_website_design_questions(db, project, draft):
    """Append missing preferences without replacing any existing questions."""
    sources = list(db.scalars(select(Source).where(Source.project_id == project.id).order_by(Source.created_at)))
    if not any(WEB.search(s.original_text) for s in sources):
        return []
    if any(DESIGN_RESOLVED.search(s.original_text) for s in sources):
        return deactivate_generated_design_questions(db, project, draft, MARKER)
    requirements = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id)))
    questions = list(db.scalars(select(ClarificationQuestion).where(ClarificationQuestion.draft_id == draft.id)))
    affected = []
    changed_requirements = []
    position = max((q.position for q in questions), default=-1) + 1
    for identity, text, pattern in PREFERENCES:
        key = requirement_identity(identity)
        keys = {requirement_identity(alias) for alias in (identity, *ALIASES[identity])}
        row = next((r for r in requirements if requirement_identity(r.identity_key or r.title) in keys), None)
        extra = EXTRA_PATTERNS.get(identity)
        quote = specified_quote(f"(?:{pattern})|(?:{extra})" if extra else pattern, sources)
        if row and row.status == "confirmed":
            if row.review_state == "clear" and (quote or row.canonical_value is not None):
                for q in questions:
                    if q.active and set(q.related_requirement_ids or []) == {row.id}:
                        q.active = False
                        affected.append(q.id)
            continue
        if quote:
            # Only reconcile records created by this helper. Other decisions retain their review state.
            if row and row.status == "missing" and row.review_state == "clear" and row.disposition == "included":
                row.status = "confirmed"
                row.canonical_value = quote["quote"]
                row.evidence = [*(row.evidence or []), quote]
                affected.append(row.id)
                changed_requirements.append(row.id)
                for q in questions:
                    if q.active and set(q.related_requirement_ids or []) == {row.id}:
                        q.active = False
                        affected.append(q.id)
            continue
        if row and (row.status not in {"missing", "unclear"} or row.disposition == "excluded"
                    or row.review_state == "required"):
            continue
        from app.services.answer_validation import DEFERRED_REASON
        if row and row.uncertainty_reason == DEFERRED_REASON:
            continue
        if row is None:
            row = Requirement(project_id=project.id, identity_key=key, title=identity.title(),
                description=text, category="design", kind="decision", status="missing",
                applicability="applicable", decision_owner="client", disposition="included",
                origin="rule_derived", activation_reason=MARKER, evidence=[])
            db.add(row)
            db.flush()
            requirements.append(row)
            affected.append(row.id)
            changed_requirements.append(row.id)
        linked = next((q for q in questions if row.id in (q.related_requirement_ids or [])), None)
        if linked:
            if not linked.active and row.activation_reason == MARKER:
                linked.active = True
                affected.append(linked.id)
            continue
        stable = sha256(row.id.encode()).hexdigest()
        question = ClarificationQuestion(id=str(uuid5(NAMESPACE_URL, f"briefready:{project.id}:question:{stable}")),
            draft_id=draft.id, stable_key=stable, text=text, internal_intent=identity,
            why_it_matters="Confirm the client's visual preference before implementing the website.",
            question_type="short_text", options=[], related_requirement_ids=[row.id], position=position,
            active=True, manual_fields=["text", "internal_intent", "question_type", "options", "help_text"])
        db.add(question)
        questions.append(question)
        position += 1
        affected.append(question.id)
    if affected:
        draft.revision += 1
        db.flush()
    if changed_requirements:
        from app.services.project_state import record_project_change
        record_project_change(db, project, origin="system", operation_type="requirements_reconciled",
            affected_ids=changed_requirements, summary="Reconciled website design preference decisions.")
    return affected


def prepare_application_design_question(db, project, draft):
    """Ask once about visual direction when a digital product has no design guidance."""
    sources = list(db.scalars(select(Source).where(Source.project_id == project.id).order_by(Source.created_at)))
    # Website projects already receive the three existing progressive preference
    # questions. Keep this general decision for other digital products only.
    if any(WEB.search(source.original_text) for source in sources):
        return []
    if not any(DIGITAL_PRODUCT.search(source.original_text) for source in sources):
        return []
    if any(has_frontend_details(source.original_text) or DESIGN_RESOLVED.search(source.original_text)
           for source in sources):
        return deactivate_generated_design_questions(
            db, project, draft, "application_design_preferences",
        )

    identity = "brand direction"
    requirement_key = requirement_identity(identity)
    requirements = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id)))
    row = next((item for item in requirements if requirement_identity(item.identity_key or item.title) == requirement_key), None)
    if row and (row.status not in {"missing", "unclear"} or row.disposition == "excluded"
                or row.review_state == "required"):
        return []

    questions = list(db.scalars(select(ClarificationQuestion).where(ClarificationQuestion.draft_id == draft.id)))
    linked = next((question for question in questions if row and row.id in (question.related_requirement_ids or [])), None)
    if linked:
        if not linked.active and row.activation_reason == "application_design_preferences":
            linked.active = True
            db.flush()
            return [linked.id]
        return []
    if row is None:
        row = Requirement(
            project_id=project.id,
            identity_key=requirement_key,
            title="Brand direction",
            description="Whether the interface should follow existing materials, include identity work, or use a simple visual direction.",
            category="design",
            kind="decision",
            status="missing",
            applicability="applicable",
            decision_owner="client",
            disposition="included",
            origin="rule_derived",
            activation_reason="application_design_preferences",
            evidence=[],
        )
        db.add(row)
        db.flush()

    template = next((item for item in QUESTION_TEMPLATE_REGISTRY.templates
                     if requirement_identity(item.requirement_identity) == requirement_key), None)
    text = (template.text if template else
            "Should the interface follow existing brand materials, include a new visual identity, or keep things simple?")
    options = ([item.model_dump(mode="json") for item in template.options]
               if template else [
                   {"value": "existing_materials", "label": "Use our existing brand materials"},
                   {"value": "new_identity", "label": "Include a new visual identity"},
                   {"value": "simple_design", "label": "A simple design is enough"},
                   {"value": "undecided", "label": "Not sure yet"},
               ])
    stable = sha256(row.id.encode()).hexdigest()
    db.add(ClarificationQuestion(
        id=str(uuid5(NAMESPACE_URL, f"briefready:{project.id}:question:{stable}")),
        draft_id=draft.id,
        stable_key=stable,
        text=text,
        internal_intent=identity,
        why_it_matters=(template.why_it_matters if template else
                        "This establishes whether the requested interface needs existing assets or additional design work."),
        priority=template.priority if template else "high",
        question_type=template.question_type if template else "single_choice",
        options=options,
        related_requirement_ids=[row.id],
        position=max((question.position for question in questions), default=-1) + 1,
        active=True,
        manual_fields=["text", "internal_intent", "question_type", "options", "help_text"],
    ))
    draft.revision += 1
    db.flush()
    return [row.id]

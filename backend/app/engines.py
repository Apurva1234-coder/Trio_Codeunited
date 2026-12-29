import re
import unicodedata
from hashlib import sha256

from app.ai.prompts import HARNESS_VERSION
from app.schemas import AnalysisCandidate, EvidenceRead, QuestionRead, RequirementRead

SCHEMA_VERSION = "0.13.0"
UNCERTAINTY_PATTERN = re.compile(
    r"\b(?:not sure|unsure|undecided|unclear|not decided|not chosen|not agreed|not specified|not clear|no (?:decided|agreed|defined|clear|chosen|established) (?:policy|rule|method)|maybe|might|possibly|whether)\b",
    re.IGNORECASE,
)
NEGATION_PATTERN = re.compile(
    r"\b(?:do not|don't|does not|doesn't|did not|didn't|will not|won't|should not|shouldn't|must not|mustn't|never|without|exclude(?:d|s)?|excluding|avoid|no|not required|not included)\b",
    re.IGNORECASE,
)
CONTRAST_PATTERN = re.compile(r"\b(?:but|however|whereas|although|while)\b|[,;]", re.IGNORECASE)
GENERIC_TITLE_WORDS = {"feature", "functionality", "function", "support", "system", "component"}
VAGUE_QUALITY_PHRASES = (
    "easy to use", "user friendly", "user-friendly", "intuitive", "modern", "nice",
    "simple to use", "fast", "quick", "secure", "scalable", "high performance",
)


def _fold(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def requirement_identity(title: str) -> str:
    tokens = []
    for token in _fold(title).split():
        if token in GENERIC_TITLE_WORDS:
            continue
        if token.endswith("ies") and len(token) > 4:
            token = token[:-3] + "y"
        elif token.endswith("s") and len(token) > 3:
            token = token[:-1]
        tokens.append(token)
    return " ".join(tokens)[:240]


def make_cache_key(
    project_id: str,
    source_hash: str,
    model_id: str,
    registry_version: str = "",
) -> str:
    raw = (
        f"{project_id}:{source_hash}:initial_extraction:{model_id}:"
        f"{HARNESS_VERSION}:{SCHEMA_VERSION}:{registry_version}"
    )
    return sha256(raw.encode()).hexdigest()


def _title_mentioned(title: str, clause: str) -> bool:
    qualifiers = {"no", "not", "online", "customer", "customers", "user", "users", "existing", "current"}
    title_tokens = [
        token for token in requirement_identity(title).split()
        if len(token) > 2 and token not in qualifiers
    ]
    clause_tokens = {requirement_identity(t) for t in re.findall(r"[\w'-]+", clause)}
    if not title_tokens:
        return False
    return all(token in clause_tokens for token in title_tokens)


def infer_disposition(title: str, source_text: str, proposed: str) -> tuple[str, str | None]:
    mentions: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text):
        # Commas often separate items governed by one verb: "I don't need a
        # form, accounts or payments." Keep that negation in scope across the
        # coordinated list while allowing contrast words to reset its scope.
        for clause in re.split(
            r"\b(?:but|however|whereas|although|while)\b|\band\s+(?=(?:(?:we|they|users?|it)\s+)?(?:do|does|must|should|allow|need|want|provide|require)\b)", sentence, flags=re.IGNORECASE
        ):
            inherited_negation = False
            for part in re.split(r",\s*", clause):
                negation = NEGATION_PATTERN.search(part)
                if negation:
                    inherited_negation = True
                elif re.search(
                    r"\b(?:want|need|require|include|use|offer|provide|must|should)\b",
                    part,
                    re.IGNORECASE,
                ):
                    inherited_negation = False
                if not _title_mentioned(title, part):
                    continue
                if UNCERTAINTY_PATTERN.search(part):
                    mentions.append("uncertain")
                elif inherited_negation and (
                    not negation or _title_mentioned(title, part[negation.end():])
                    or negation.group().casefold() in {"not required", "not included"}
                ):
                    mentions.append("excluded")
                else:
                    mentions.append("included")

    distinct = set(mentions)
    if "included" in distinct and "excluded" in distinct:
        return (
            "conflicting",
            "The source contains both an inclusion and an exclusion for this decision.",
        )
    if "uncertain" in distinct:
        return "uncertain", "The client expresses uncertainty about this decision."
    if distinct == {"excluded"}:
        return "excluded", "The client explicitly excludes this feature from scope."
    if distinct == {"included"}:
        return "included", None
    if proposed == "conflicting":
        # Conflict is a claim about source evidence, so do not retain it when no
        # source clause actually connects this decision to both states.
        return "included", None
    if proposed in {"excluded", "uncertain", "conflicting"}:
        return proposed, None
    return "included", None


def restore_source_quotations(candidate: AnalysisCandidate, source_text: str) -> AnalysisCandidate:
    """Restore source whitespace while preserving every quoted word and punctuation mark."""
    data = candidate.model_dump(mode="json")
    changed = False

    def restore(value) -> None:
        nonlocal changed
        if isinstance(value, dict):
            quote = value.get("quote")
            if isinstance(quote, str) and quote.strip() and quote.strip() not in source_text:
                pattern = r"\s+".join(re.escape(token) for token in quote.split())
                match = re.search(pattern, source_text)
                if match:
                    value["quote"] = source_text[match.start():match.end()]
                    changed = True
            for child in value.values():
                restore(child)
        elif isinstance(value, list):
            for child in value:
                restore(child)

    restore(data)
    return AnalysisCandidate.model_validate(data) if changed else candidate


def verified_deliverables(candidate: AnalysisCandidate, source_text: str) -> list[str]:
    verified: list[str] = []
    seen: set[str] = set()
    for item in candidate.deliverables:
        title = item.title.strip()
        if not title or title.casefold() in seen:
            continue
        if any(
            evidence.quote.strip() in source_text
            for evidence in item.evidence
            if evidence.quote.strip()
        ):
            verified.append(title)
            seen.add(title.casefold())
    return verified


def verify_requirements(
    candidate: AnalysisCandidate,
    source_id: str,
    source_text: str,
    goal_ids: dict[str, str] | None = None,
) -> tuple[list[dict], list[dict]]:
    goal_ids = goal_ids or {}
    accepted: dict[str, dict] = {}
    rejected: list[dict] = []
    for item in candidate.requirements:
        title = item.title.strip()
        description = item.description.strip()
        kind = item.kind
        evidence = []
        rejected_quotes = []
        if item.status.value != "missing":
            for citation in item.evidence:
                quote = citation.quote.strip()
                offset = source_text.find(quote) if quote else -1
                if offset < 0:
                    rejected_quotes.append(quote)
                    continue
                evidence.append(
                    {
                        "source_id": source_id,
                        "quote": quote,
                        "start_offset": offset,
                        "end_offset": offset + len(quote),
                        "verified": True,
                    }
                )
            if not evidence:
                rejected.append(
                    {
                        "title": item.title,
                        "reason": "No exact supporting quotation was verified; candidate was not added to project requirements.",
                    }
                )
                continue

        resource_availability = re.compile(
            r"\b(?:already have|have|own|available|existing)\s+(?:a\s+|an\s+|the\s+)?"
            r"(?P<resources>[^.!?\n]{1,100}?)\s*[.!?]",
            re.IGNORECASE,
        )
        explicit_asset_use = re.compile(
            r"\b(?:use|display|place|incorporate|include|feature)\b.{0,80}"
            r"\b(logo|mascot|asset|photo|image|picture|file|material)s?\b",
            re.IGNORECASE,
        )
        availability_match = next(
            (
                resource_availability.search(record["quote"])
                for record in evidence
                if resource_availability.search(record["quote"])
                and re.search(
                    r"\b(logo|mascot|asset|photo|image|picture|file|material|template|document)\b",
                    record["quote"],
                    re.IGNORECASE,
                )
            ),
            None,
        )
        confirmed_asset_availability = bool(
            availability_match
            and not any(explicit_asset_use.search(sentence) for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text))
        )
        if (
            confirmed_asset_availability
        ):
            resources = " ".join(availability_match.group("resources").split()).strip(" ,")
            original_title = title
            title = f"Existing {resources} available"
            description = f"The client already has {resources.casefold()}."
            kind = "requirement"
            status = "confirmed"
            disposition = "included"
            semantic_note = ""
            rejected.append({
                "title": original_title,
                "reason": (
                    "The source confirms that the assets exist but does not ask for them to be used. "
                    "Recorded their availability as a fact and left intended use for client clarification."
                ),
            })

        identity_key = requirement_identity(title)
        if not identity_key:
            rejected.append(
                {"title": item.title, "reason": "The requirement has no usable identity."}
            )
            continue

        # Infer polarity from this candidate's verified evidence. Scanning the
        # entire source can import negation from an unrelated decision.
        evidence_source = "\n".join(record["quote"] for record in evidence)
        disposition, semantic_note = infer_disposition(title, evidence_source, item.disposition)
        status = item.status.value
        if confirmed_asset_availability:
            disposition = "included"
            status = "confirmed"
            semantic_note = ""
        if disposition == "conflicting" or disposition == "uncertain" and status == "confirmed":
            status = "unclear"
        evidence_text = " ".join(
            [title, description]
            + [citation.quote for citation in item.evidence]
        ).casefold()
        if status == "confirmed" and any(
            phrase in evidence_text for phrase in VAGUE_QUALITY_PHRASES
        ):
            status = "unclear"
            semantic_note = (
                "The client stated a general quality preference, but its observable behavior "
                "or acceptance criteria are not yet defined."
            )
        importance = item.importance
        if status == "unclear" and (
            any(phrase in evidence_text for phrase in VAGUE_QUALITY_PHRASES)
            or re.search(
                r"\b(simple|easy|ease of use|user friendly|intuitive|straightforward)\b",
                evidence_text,
            )
        ):
            importance = "medium"

        canonical_value = item.canonical_value if status in {"confirmed", "unclear"} and evidence else None
        if canonical_value is not None:
            from app.services.decision_intelligence import quantities
            quote_text = " ".join(record["quote"] for record in evidence).casefold()
            values = canonical_value if isinstance(canonical_value, list) else [canonical_value]
            def supported(value, quote_text=quote_text):
                text = str(value).strip().casefold()
                if isinstance(value, bool):
                    # Boolean values need explicit polarity in the verified quote.
                    return bool(NEGATION_PATTERN.search(quote_text)) if not value else bool(
                        re.search(r"\b(?:must|should|allow|require|enable|include|support|will)\b", quote_text)
                        and not NEGATION_PATTERN.search(quote_text))
                if isinstance(value, (int, float)):
                    from decimal import Decimal, InvalidOperation
                    numbers = re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w.])", quote_text)
                    try:
                        return any(Decimal(n.replace(",", "")) == Decimal(str(value)) for n in numbers)
                    except InvalidOperation:
                        return False
                if text and text in quote_text:
                    return True
                q = quantities(text)
                return bool(q and all(v.issubset(quantities(quote_text).get(k, set())) for k, v in q.items()))
            if not all(supported(value) for value in values):
                canonical_value = None
                semantic_note = "The proposed structured value could not be verified in the source evidence."

        row = {
            "identity_key": identity_key,
            "title": title,
            "description": description,
            "category": item.category.strip().lower() or "general",
            "status": status,
            "kind": kind,
            "canonical_value": canonical_value,
            "importance": importance
            if importance in {"low", "medium", "high", "critical"}
            else "medium",
            "decision_owner": item.decision_owner
            if item.decision_owner in {"client", "developer", "joint", "external_stakeholder"}
            else "client",
            "evidence": evidence,
            "uncertainty_reason": semantic_note or item.uncertainty_reason,
            "origin": "ai",
            "disposition": disposition,
            "review_state": "required" if (
                disposition == "conflicting"
                or disposition != item.disposition and "excluded" in {disposition, item.disposition}
            ) else "clear",
            "parent_goal_id": goal_ids.get(item.parent_goal_key) if item.parent_goal_key else None,
        }
        if item.parent_goal_key and item.parent_goal_key not in goal_ids:
            rejected.append({
                "title": item.title,
                "reason": "Its proposed goal could not be verified, so the requirement was retained without that goal link.",
            })
        if rejected_quotes:
            rejected.append(
                {
                    "title": item.title,
                    "reason": "One or more model quotations could not be matched exactly; only verified quotations were retained.",
                }
            )

        # Identical titles can carry distinct decisions. Merge only equivalent
        # evidence-backed values; leave opposing candidates for reconciliation.
        previous = accepted.get(identity_key)
        if previous:
            different = (row["disposition"] != previous["disposition"]
                or (row["canonical_value"] is not None and previous["canonical_value"] is not None
                    and row["canonical_value"] != previous["canonical_value"]))
            explicit_values_differ = (row["canonical_value"] is not None
                and previous["canonical_value"] is not None
                and row["canonical_value"] != previous["canonical_value"])
            if different and (row["status"] == previous["status"] == "confirmed"
                              or explicit_values_differ):
                suffix = sha256(repr((row["disposition"], row["canonical_value"],
                                      [e["quote"] for e in evidence])).encode()).hexdigest()[:16]
                accepted[identity_key + ":" + suffix] = row
                continue
            combined = {(e["source_id"], e["quote"]): e for e in previous["evidence"] + evidence}
            if row["status"] == "confirmed" and previous["status"] in {"missing", "unclear"}:
                previous.update(row)
            previous["evidence"] = list(combined.values())
        else:
            accepted[identity_key] = row

    ordered = sorted(
        accepted.values(), key=lambda r: (r["status"] != "confirmed", r["title"].casefold())
    )
    resource_availability = re.compile(
        r"\b(?:already have|have|own|available|existing)\s+(?:a\s+|an\s+|the\s+)?"
        r"(?P<resources>[^.!?\n]{1,100}?)\s*[.!?]",
        re.IGNORECASE,
    )
    explicit_asset_use = re.compile(
        r"\b(?:use|display|place|incorporate|include|feature)\b.{0,80}"
        r"\b(logo|mascot|asset|photo|image|picture|file|material)s?\b",
        re.IGNORECASE,
    )
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text):
        availability = resource_availability.search(sentence)
        if not availability or not re.search(
            r"\b(logo|mascot|asset|photo|image|picture|file|material)\b",
            availability.group("resources"), re.IGNORECASE,
        ) or explicit_asset_use.search(sentence):
            continue
        resources = " ".join(availability.group("resources").split()).strip(" ,")
        identity = requirement_identity(f"{resources} intended use")
        if any(
            identity == item["identity_key"]
            or (
                item["status"] in {"missing", "unclear"}
                and re.search(r"\b(use|usage|placement|display|appear|incorporate)\b", f"{item['title']} {item['description']}", re.IGNORECASE)
                and re.search(r"\b(logo|mascot|asset|photo|image|picture|file|material)\b", f"{item['title']} {item['description']}", re.IGNORECASE)
            )
            for item in ordered
        ):
            continue
        ordered.append({
            "identity_key": identity,
            "title": f"{resources.title()} intended use",
            "description": f"Clarify whether and where the existing {resources.casefold()} should be used.",
            "category": "project_specific_decision",
            "status": "missing",
            "kind": "decision",
            "canonical_value": None,
            "importance": "medium",
            "decision_owner": "client",
            "evidence": [],
            "uncertainty_reason": "The source confirms that the resource exists but does not establish its intended use.",
            "origin": "ai",
            "disposition": "uncertain",
            "review_state": "clear",
            "parent_goal_id": None,
        })
    return ordered, rejected


def verified_requirements(
    candidate: AnalysisCandidate, source_id: str, source_text: str
) -> list[dict]:
    """Compatibility wrapper for deterministic unit callers; rejected candidates are omitted."""
    accepted, _ = verify_requirements(candidate, source_id, source_text)
    return accepted


def build_questions(
    candidate: AnalysisCandidate,
    requirements: list[dict],
    candidate_to_requirement: dict[str, str] | None = None,
    question_templates: list[dict] | None = None,
    blocker_counts: dict[str, int] | None = None,
    limit: int | None = None,
) -> list[dict]:
    candidate_to_requirement = candidate_to_requirement or {}
    unresolved = {
        r["identity_key"]: r
        for r in requirements
        if r["status"] in {"unclear", "missing"}
        and r.get("applicability", "applicable") in {"applicable", "conditional"}
        and r["disposition"] not in {"excluded", "conflicting"}
        and not r.get("conflicts")
        and r.get("decision_owner", "client") in {"client", "joint"}
    }
    id_to_requirement = {r.get("id"): r for r in requirements if r.get("id")}
    title_to_requirement = {r["title"].casefold(): r for r in requirements}
    questions: list[dict] = []
    seen: set[str] = set()
    templates = {
        requirement_identity(item["requirement_identity"]): item
        for item in (question_templates or [])
    }

    def make_question(
        text: str,
        why: str,
        priority: str,
        related: list[dict],
        *,
        internal_intent: str = "",
        question_type: str = "short_text",
        options: list[dict] | None = None,
        help_text: str = "",
    ) -> dict:
        ids = sorted(r["id"] for r in related if r.get("id"))
        intent = internal_intent or "; ".join(r["identity_key"] for r in related)
        importance = max(
            (r.get("importance", "medium") for r in related),
            key=lambda value: {"low": 0, "medium": 1, "high": 2, "critical": 3}.get(value, 1),
        )
        blocked = max((blocker_counts or {}).get(value, 0) for value in ids) if ids else 0
        ranked = "critical" if blocked >= 2 or importance == "critical" else (
            "high" if blocked or importance == "high" or priority == "high" else priority
        )
        # A genuinely binary question can offer a quick answer without guessing
        # domain-specific alternatives. Written explanations remain available.
        binary = bool(re.match(r"\s*(?:can|could|should|does|do|is|are|will|would|must)\b", text, re.I)
                      and text.strip().endswith("?")
                      and not re.search(r"\b(?:or|and|whether|which|what|how|when|where|why|if)\b", text, re.I))
        if not options and (question_type == "yes_no" or question_type == "short_text" and binary):
            question_type = "yes_no"
            options = [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]
        elif len(options or []) >= 2 and question_type in {"short_text", "long_text"}:
            question_type = "single_choice"
        # The underlying decision, not the current wording, owns question identity.
        identifier = sha256("|".join(ids).encode()).hexdigest()[:16]
        if question_type in {"single_choice", "multiple_choice"} and len(options or []) < 2:
            # An incomplete choice set would force an answer into options the client
            # never agreed were exhaustive. Keep the same decision as a written prompt.
            question_type = "short_text"
            options = []
        if question_type == "short_text" and not options:
            if re.match(r"\s*(?:how many|what number of)\b", text, re.IGNORECASE):
                question_type = "number"
            elif re.match(r"\s*(?:what|which) (?:calendar )?date\b", text, re.IGNORECASE):
                question_type = "date"
        if any(r.get("applicability") == "conditional" for r in related):
            help_text = ("Please confirm whether this applies to the project. "
                         "If it does, provide the requested details. " + help_text).strip()
        return {
            "id": identifier,
            "text": text.strip(),
            "why_it_matters": why.strip(),
            "priority": (
                "medium" if text.casefold().startswith("which task should be easiest for ")
                else ranked if ranked in {"low", "medium", "high", "critical"} else "medium"
            ),
            "related_requirement_ids": ids,
            "related_identity_keys": [r["identity_key"] for r in related],
            "internal_intent": intent,
            "question_type": question_type,
            "options": options or [],
            "help_text": help_text,
        }

    for item in candidate.questions:
        related = []
        for title in item.related_titles:
            requirement_id = candidate_to_requirement.get(requirement_identity(title))
            mapped = id_to_requirement.get(requirement_id)
            exact = title_to_requirement.get(title.casefold())
            requirement = mapped if mapped and mapped["identity_key"] in unresolved else exact
            if requirement and requirement["identity_key"] in unresolved:
                related.append(requirement)
        related = list({row.get("id") or row["identity_key"]: row for row in related}.values())
        if len(related) > 1:
            # Model outputs sometimes attach one sentence to every nearby
            # requirement. Keep it only when its wording clearly names one
            # decision; otherwise the per-decision fallback can produce separate
            # questions without allowing one answer to update several decisions.
            words = set(requirement_identity(item.text).split()) - {
                "what", "should", "how", "who", "when", "where", "may", "can", "the", "a", "an",
                "for", "from", "with", "this", "that", "does", "your", "their", "project",
            }
            scored = []
            for requirement in related:
                title_words = set(requirement_identity(requirement["title"]).split()) - {
                    "what", "should", "how", "who", "when", "where", "may", "can", "the", "a", "an",
                    "for", "from", "with", "this", "that", "does", "your", "their", "project",
                }
                scored.append((len(words & title_words), requirement))
            best = max((score for score, _ in scored), default=0)
            winners = [requirement for score, requirement in scored if score == best and score > 0]
            related = winners if len(winners) == 1 else []
        if len(related) != 1:
            continue
        if re.search(r"\brequesting .+ requirement\?$", item.text.strip(), re.IGNORECASE):
            continue
        decision_key = related[0]["identity_key"]
        if not item.text.strip() or decision_key in seen:
            continue
        seen.add(decision_key)
        priority = (
            item.priority if item.priority in {"low", "medium", "high", "critical"} else "medium"
        )
        template = templates.get(related[0]["identity_key"]) if len(related) == 1 else None
        generic_model_wording = bool(re.match(
            r"\s*(?:what should be included in|which features should|what features should|"
            r"how should (?:this|the system|the application|the app) work|"
            r"how should (?:orders?|requests?|bookings?|appointments?) be "
            r"(?:confirmed|handled|managed|processed))\b",
            item.text,
            re.IGNORECASE,
        ))
        # A template may supply a clearer default when the model returned a
        # generic placeholder. Otherwise preserve the model's project wording
        # and answer format; a canonical key match alone is not permission to
        # erase actor, resource, or workflow context. A validated template may
        # still provide canonical choices when the model omitted them.
        use_template = bool(template and generic_model_wording)
        template_supplies_choices = bool(
            template
            and len(template.get("options", [])) >= 2
            and len(item.options) < 2
        )
        questions.append(make_question(
            template["text"] if use_template else item.text,
            template["why_it_matters"] if use_template else item.why_it_matters,
            template["priority"] if use_template else priority,
            related,
            internal_intent=(template or {}).get("internal_intent", item.internal_intent),
            question_type=(template.get("question_type", item.question_type)
                           if use_template or template_supplies_choices else item.question_type),
            options=(template.get("options", item.options)
                     if use_template or template_supplies_choices else item.options),
            help_text=(template.get("help_text", item.help_text)
                       if use_template or template_supplies_choices else item.help_text),
        ))
    for requirement in requirements:
        if requirement["identity_key"] not in unresolved:
            continue
        if any(requirement["identity_key"] in q["related_identity_keys"] for q in questions):
            continue
        title = requirement["title"]
        template = templates.get(requirement["identity_key"], {})
        if not template and any(
            phrase in f"{title} {requirement.get('description', '')}".casefold()
            for phrase in ("easy to use", "user friendly", "user-friendly", "intuitive")
        ):
            template = templates.get(requirement_identity("ease of use"), {})
        semantic_decision = requirement.get("activation_reason", "").startswith(
            "semantic_capability:"
        )
        workflow_exception = requirement.get("activation_reason", "").startswith("workflow_failure:")
        exception_text = requirement.get("description", "")
        if exception_text.startswith("Determine what should happen if "):
            exception_question = f"What should happen if {exception_text.removeprefix('Determine what should happen if ').rstrip('.')}?"
        else:
            exception_question = f"What should happen in {title.lower()}?"
        if template.get("text"):
            text = template["text"]
        elif semantic_decision and title.rstrip().endswith("?"):
            text = title
        elif workflow_exception:
            text = exception_question
        elif title.casefold().endswith(" intended use"):
            text = f"Where, if anywhere, would you like the existing {title.removesuffix(' intended use').casefold()} to be used?"
        elif (requirement.get("kind") == "decision"
              and requirement.get("description", "").casefold().startswith("determine ")
              and re.match(r"determine (?:what|who|when|where|how|which|whether)\b",
                           requirement.get("description", ""), re.IGNORECASE)
              and not requirement.get("conflicts") and requirement.get("disposition") != "conflicting"):
            detail = requirement["description"][len("Determine "):].rstrip(".? ")
            text = f"Could you clarify {detail.lower()}?"
        elif (requirement["status"] == "unclear" and requirement.get("evidence")
              and requirement.get("uncertainty_reason") and title
              and not requirement.get("conflicts") and requirement.get("disposition") != "conflicting"):
            text = f"What details should we use for {title.lower()}?"
        elif requirement.get("applicability") == "conditional":
            text = f"Does {title.lower()} apply to this project? If so, what are the details?"
        else:
            continue
        why = template.get("why_it_matters") or (
            "This keeps an available resource from becoming an assumed design requirement."
            if title.casefold().endswith(" intended use") else
            "This is an exception in a reviewed user journey; the expected response is still undecided."
            if workflow_exception else "This decision is still unresolved in the project request."
        )
        questions.append(make_question(
            text,
            why,
            template.get("priority", requirement["importance"]),
            [requirement],
            internal_intent=template.get("internal_intent", requirement["identity_key"]),
            question_type=template.get("question_type", "short_text"),
            options=template.get("options", []),
            help_text=template.get("help_text", ""),
        ))
    priority_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}

    def question_rank(item: dict) -> tuple:
        related = [id_to_requirement[value] for value in item["related_requirement_ids"]]
        conflicts = any(row.get("disposition") == "conflicting" for row in related)
        uncertainty = any(row.get("status") == "unclear" for row in related)
        impact = max(((blocker_counts or {}).get(row.get("id"), 0) for row in related), default=0)
        # At equal importance, a contextual decision with an articulated
        # consequence precedes an empty intake slot. Commercial constraints stay
        # eligible and can still be promoted explicitly by the developer.
        contextual = any(row.get("kind") == "decision" and row.get("uncertainty_reason")
                         for row in related)
        generic = item["text"].casefold().startswith("what should be included in ")
        consequential = bool(item.get("why_it_matters", "").strip())
        return (not conflicts, priority_rank[item["priority"]], -impact,
                not uncertainty, not contextual, generic, not consequential,
                item["text"].casefold())

    ranked_questions = sorted(questions, key=question_rank)
    return ranked_questions if limit is None else ranked_questions[:max(0, limit)]


def requirement_read(row) -> RequirementRead:
    evidence_rows = row.evidence_links or []
    linked_evidence = [
        {
            "source_id": item.source_id,
            "quote": item.quote,
            "start_offset": item.start_offset,
            "end_offset": item.end_offset,
            "verified": item.verified,
        }
        for item in evidence_rows
    ]
    evidence_by_source_quote = {
        (item["source_id"], item["quote"]): item for item in linked_evidence
    }
    for item in row.evidence or []:
        evidence_by_source_quote.setdefault((item.get("source_id"), item.get("quote")), item)
    evidence = list(evidence_by_source_quote.values())
    return RequirementRead(
        id=row.id,
        title=row.title,
        description=row.description,
        category=row.category,
        status=row.status,
        kind=row.kind,
        applicability=row.applicability or "applicable",
        activation_reason=row.activation_reason or "",
        parent_requirement_ids=row.parent_requirement_ids or [],
        parent_capability_keys=row.parent_capability_keys or [],
        active_parent_capability_keys=row.active_parent_capability_keys or [],
        canonical_value=row.canonical_value,
        parent_goal_id=row.parent_goal_id,
        importance=row.importance,
        decision_owner=row.decision_owner,
        evidence=[EvidenceRead.model_validate(e) for e in evidence],
        uncertainty_reason=row.uncertainty_reason,
        origin=row.origin,
        disposition=row.disposition,
        review_state=row.review_state,
        conflicts=[
            conflict.summary for conflict in row.conflicts if conflict.resolution_status == "open"
        ],
    )


def question_read(question: dict, requirements: list) -> QuestionRead:
    identity_keys = set(question.get("related_identity_keys", []))
    existing_ids = {r.id for r in requirements}
    related_ids = [
        requirement_id
        for requirement_id in question.get("related_requirement_ids", [])
        if requirement_id in existing_ids
    ]
    if not related_ids and identity_keys:
        related_ids = [r.id for r in requirements if r.identity_key in identity_keys]
    return QuestionRead(
        id=question.get("id") or sha256(question["text"].encode()).hexdigest()[:16],
        text=question["text"],
        why_it_matters=question.get("why_it_matters", ""),
        priority=question.get("priority", "medium"),
        related_requirement_ids=related_ids,
        internal_intent=question.get("internal_intent", ""),
        question_type=question.get("question_type", "short_text"),
        options=question.get("options", []),
        help_text=question.get("help_text", ""),
        manually_reviewed=question.get("manually_reviewed", False),
    )

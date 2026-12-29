from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import (
    ClarificationQuestion,
    Project,
    QuestionnaireAnswer,
    QuestionnaireDraft,
    QuestionnaireResponse,
    QuestionnaireShare,
    Requirement,
    Source,
)
from app.schemas import QuestionnaireAnswerInput
from app.services.answer_validation import (
    DEFERRED,
    DEFERRED_REASON,
    date_valid,
    numeric_valid,
    text_issue,
)
from app.services.reconciliation import _add_evidence

UNDECIDED_VALUES = {"undecided", "not_sure", "help_me_decide", "other"}
AMBIGUOUS_TEXT_MARKERS = (
    "not sure",
    "not certain",
    "maybe",
    "help me decide",
    "undecided",
    "i don't know",
    "i dont know",
    "something modern",
    "modern and nice",
    "nice and modern",
    "whatever you think",
    "up to you",
    "we can decide later",
    "decide later",
    "to be decided",
    "tbd",
    "it depends",
    "anything is fine",
)
TEXT_DECISION_TERMS = {
    # Open text is not enough to resolve these decisions unless it names the
    # choice being made. This deliberately conservative check is a review
    # safeguard; it does not claim to establish semantic entailment.
    "payment method": (
        "online",
        "cash",
        "card",
        "credit",
        "debit",
        "upi",
        "wallet",
        "bank transfer",
        "collect",
        "collection",
        "delivery",
        "deliver",
    ),
    "accepted payment methods": (
        "card",
        "credit",
        "debit",
        "upi",
        "wallet",
        "bank transfer",
        "cash",
    ),
    "supported mobile platform": ("android", "ios", "iphone", "ipad"),
    "image editing approach": (
        "manual",
        "edit",
        "upload",
        "template",
        "ready-made",
        "generate",
        "written description",
        "prompt",
    ),
    "use across device": (
        "same phone",
        "current device",
        "another device",
        "other device",
        "new phone",
        "switch phones",
        "sync",
        "synchronize",
        "synchronise",
        "cloud",
        "recover",
    ),
    "user account": (
        "account",
        "sign in",
        "sign-in",
        "log in",
        "login",
        "password",
        "without an account",
        "no account",
    ),
}


def validate_share_current(
    db: Session, share: QuestionnaireShare, project: Project
) -> QuestionnaireDraft:
    draft = db.get(QuestionnaireDraft, share.draft_id)
    if not draft:
        raise ValueError("This questionnaire is no longer available.")
    if (
        project.state_revision != share.project_revision
        or draft.revision != share.questionnaire_revision
    ):
        raise ValueError(
            "This questionnaire changed after it was shared. Ask the project owner for an updated link."
        )
    return draft


def _display_answer(question: ClarificationQuestion, answer: QuestionnaireAnswerInput) -> str:
    if answer.value == "undecided" or answer.value == ["undecided"]:
        return f"Not decided yet: {answer.note.strip()}" if answer.note.strip() else "Not decided yet"
    if not question.options and answer.value in ("help_me_decide", "no_preference"):
        label = {"help_me_decide": "Let the designer decide", "no_preference": "No preference"}[answer.value]
        return f"{label}: {answer.note.strip()}" if answer.note.strip() else label
    options = {
        item.get("value"): item.get("label", item.get("value", ""))
        for item in (question.options or [])
    }
    if isinstance(answer.value, list):
        values = [str(value) for value in answer.value]
        if any(value not in options for value in values):
            raise ValueError(
                "An answer contains an option that is not available for this question."
            )
        text = ", ".join(options[value] for value in values)
    elif isinstance(answer.value, str) and options:
        if answer.value not in options:
            raise ValueError(
                "An answer contains an option that is not available for this question."
            )
        text = options[answer.value]
    elif answer.value is None or answer.value == "":
        text = ""
    else:
        text = str(answer.value)
    if answer.note.strip():
        text = f"{text}: {answer.note.strip()}" if text else answer.note.strip()
    return text


def _original_answer_text(question: ClarificationQuestion, answer: QuestionnaireAnswerInput) -> str:
    if question.options and answer.display_text:
        selected = answer.display_text.strip()
        return f"{selected}: {answer.note.strip()}" if answer.note.strip() else selected
    return _display_answer(question, answer)


def _requirement_answer(
    row: Requirement,
    question: ClarificationQuestion,
    answer: QuestionnaireAnswerInput,
    display: str,
    semantic_interpretation: dict | None = None,
) -> dict:
    identity = row.identity_key or requirement_identity(row.title)
    raw_value = answer.value
    values = raw_value if isinstance(raw_value, list) else [raw_value]
    normalized_values = [value.strip().casefold() for value in values if isinstance(value, str)]
    value = normalized_values[0] if len(normalized_values) == 1 else None
    uncertain = bool(UNDECIDED_VALUES.intersection(normalized_values)) or any(
        phrase in display.casefold() for phrase in AMBIGUOUS_TEXT_MARKERS
    )
    if question.question_type in {"short_text", "long_text"}:
        expected_terms = TEXT_DECISION_TERMS.get(identity)
        if expected_terms and not any(term in display.casefold() for term in expected_terms):
            uncertain = True
        elif row.kind == "decision" and not expected_terms:
            # Unknown decision types need semantic interpretation. A confident-sounding
            # sentence alone does not prove that it answers the question being asked.
            uncertain = True
    disposition = "included"
    status = "confirmed"
    reason = None
    description = display

    if identity == "user account" and value == "no_account":
        disposition = "excluded"
        description = "People can use the app without an account."
    elif identity == "user account" and value == "accounts_required":
        description = "People need to sign in to use the app."
    elif identity == "use across device" and value == "current_device_only":
        disposition = "excluded"
        description = "Work stays on the current device."
    elif identity == "use across device" and value == "sync_required":
        description = "Saved work should be available on other devices."
    elif identity == "image editing approach":
        descriptions = {
            "manual_editing": "People upload and manually edit images.",
            "built_in_artwork": "People choose from ready-made artwork.",
            "generated_from_description": "People generate images from a written description.",
        }
        description = descriptions.get(value, display)
    elif identity == "supported mobile platform":
        description = f"Supported platforms: {display}."
    elif identity == "payment method":
        description = f"Customers pay using this method: {display}."

    if uncertain or (value == "other" and not answer.note.strip()):
        status = "unclear"
        disposition = "uncertain"
        reason = "The client has not made a definite choice yet."
    elif (
        question.question_type in {"short_text", "long_text", "budget", "date", "number"}
        and not display
    ):
        return {"skip": True}
    elif value == "other":
        status = "unclear"
        disposition = "uncertain"
        reason = "The client supplied an alternative that needs developer review."

    result = {
        "skip": False,
        "status": status,
        "disposition": disposition,
        "description": description,
        "uncertainty_reason": reason,
        "review_state": "required" if status == "unclear" else "clear",
    }
    if semantic_interpretation:
        interpreted_status = semantic_interpretation.get("status")
        interpreted_disposition = semantic_interpretation.get("disposition")
        if interpreted_status in {"confirmed", "unclear", "missing"}:
            result.update(
                status=interpreted_status,
                disposition=(
                    interpreted_disposition
                    if interpreted_disposition in {"included", "excluded", "uncertain", "conflicting"}
                    else "included" if interpreted_status == "confirmed" else "uncertain"
                ),
                description=semantic_interpretation.get("description") or display,
                uncertainty_reason=semantic_interpretation.get("uncertainty_reason"),
                review_state=semantic_interpretation.get("review_state", "clear"),
            )
            result["canonical_value"] = (
                semantic_interpretation.get("canonical_value")
                if interpreted_status == "confirmed"
                else None
            )
            result["semantic_interpreted"] = True
    issue = (semantic_interpretation or {}).get("validation_status")
    if not issue and value in DEFERRED and (question.options or not answer.note.strip()):
        issue = "deferred"
    if question.question_type in {"short_text", "long_text"}:
        local_text = answer.note if value in DEFERRED and answer.note.strip() else (
            answer.value if isinstance(answer.value, str) else display)
        local_issue = text_issue(local_text, question.text)
        if local_issue:
            issue = local_issue
    if question.question_type == "number" and not numeric_valid(answer.value) and issue != "deferred":
        issue = "invalid"
    if question.question_type == "date" and not date_valid(answer.value) and issue != "deferred":
        issue = "invalid"
    if issue in {"invalid", "incomplete", "ambiguous", "conflicting", "deferred"}:
        result.update(status="unclear", disposition="conflicting" if issue == "conflicting" else "uncertain",
            review_state="required", canonical_value=None,
            uncertainty_reason=DEFERRED_REASON if issue == "deferred" else
            (semantic_interpretation or {}).get("uncertainty_reason") or
            "Please provide a relevant, complete answer or select Not decided yet.",
            validation_status=issue)
    else:
        result["validation_status"] = "valid" if result["status"] == "confirmed" else "ambiguous"
    return result


def apply_questionnaire_response(
    db: Session,
    project: Project,
    share: QuestionnaireShare,
    draft: QuestionnaireDraft,
    questions: dict[str, ClarificationQuestion],
    answers: list[QuestionnaireAnswerInput],
    idempotency_key: str,
    client_name: str,
    language_code: str = "en",
    translations_by_question: dict[str, dict] | None = None,
    semantic_interpretations: dict[str, dict] | None = None,
) -> tuple[QuestionnaireResponse, int, bool]:
    if len({answer.question_id for answer in answers}) != len(answers):
        raise ValueError("Each question can only be answered once per submission.")
    if any(answer.question_id not in questions for answer in answers):
        raise ValueError("This questionnaire contains a question that is no longer active.")

    if db is None:
        raise ValueError("This question needs one decision target or verified equivalent targets.")
    from app.services.question_consolidation import linked_equivalent
    linked_rows = {r.id: r for r in db.scalars(select(Requirement).where(
        Requirement.project_id == project.id)).all()}
    if any(not linked_equivalent(list(dict.fromkeys(questions[a.question_id].related_requirement_ids or [])),
                                 linked_rows, questions[a.question_id].text) for a in answers):
        raise ValueError("This question needs one decision target or verified equivalent targets. Refresh and share again.")

    answer_text_by_id = {
        answer.question_id: _display_answer(questions[answer.question_id], answer)
        for answer in answers
    }
    original_answer_by_id = {
        answer.question_id: _original_answer_text(questions[answer.question_id], answer)
        for answer in answers
    }
    translations_by_question = translations_by_question or {}
    semantic_interpretations = semantic_interpretations or {}
    source_blocks: list[str] = []
    evidence_offsets: dict[str, tuple[str, int]] = {}
    source_cursor = 0
    for answer in answers:
        question = questions[answer.question_id]
        original_answer = original_answer_by_id[answer.question_id]
        if not original_answer:
            continue
        semantic_for_question = semantic_interpretations.get(answer.question_id, {})
        semantic_quote = next(
            (
                item.get("evidence_quote")
                for item in semantic_for_question.values()
                if item.get("evidence_quote")
            ),
            None,
        )
        block = _answer_source_block(
            question,
            answer,
            original_answer,
            language_code,
            translations_by_question.get(answer.question_id, {}),
    )
        quote = semantic_quote or _answer_evidence_quote(question, answer, original_answer)
        marker = (
            f"Client wrote ({language_code}):"
            if semantic_quote and answer.note.strip() and semantic_quote in answer.note
            else f"Client selected ({language_code}):"
            if question.options and answer.display_text and not semantic_quote
            else f"Client wrote ({language_code}):"
            if answer.note.strip()
            or (not question.options and isinstance(answer.value, str) and answer.value.strip())
            else f"Client response ({language_code}):"
        )
        marker_end = block.find(marker)
        if marker_end < 0:
            marker_end = 0
        else:
            marker_end += len(marker)
        local_offset = block.find(quote, marker_end)
        if local_offset < 0:
            raise ValueError("The submitted answer could not be linked to its preserved source.")
        evidence_offsets[answer.question_id] = (quote, source_cursor + local_offset)
        source_blocks.append(block)
        source_cursor += len(block) + 2
    source_text = "\n\n".join(source_blocks)
    if not source_text.strip():
        raise ValueError("Provide at least one answer before submitting.")

    digest = sha256(source_text.encode("utf-8")).hexdigest()
    source = db.scalar(
        select(Source).where(Source.project_id == project.id, Source.content_hash == digest)
    )
    if source is None:
        source = Source(
            project_id=project.id,
            source_type="client_answer",
            original_text=source_text,
            content_hash=digest,
        )
        db.add(source)
        db.flush()

    response = QuestionnaireResponse(
        share_id=share.id,
        idempotency_key=idempotency_key,
        questionnaire_revision=share.questionnaire_revision,
        project_revision=share.project_revision,
        client_name=client_name.strip(),
    )
    db.add(response)
    db.flush()
    changed_requirement_ids: set[str] = set()
    resolved_question_ids: set[str] = set()
    updated_count = 0
    answers_by_id = {answer.question_id: answer for answer in answers}
    for question_id, answer in answers_by_id.items():
        question = questions[question_id]
        display = answer_text_by_id[question_id]
        translation = translations_by_question.get(question_id, {})
        processing_display = _processing_display(question, answer, display, translation)
        stored_answer = QuestionnaireAnswer(
                response_id=response.id,
                question_id=question.id,
                answer_value=answer.value,
                answer_text=original_answer_by_id[question_id],
                language_code=language_code,
                translated_text=translation.get("text"),
                translation_status=translation.get("status", "not_needed"),
                translation_model=translation.get("model_version"),
                source_id=source.id,
            )
        db.add(stored_answer)
        if not display:
            continue
        if (
            question.question_type in {"short_text", "long_text", "budget", "date", "number"}
            and translation.get("status") == "pending"
        ):
            continue
        quote, offset = evidence_offsets[question_id]
        for requirement_id in question.related_requirement_ids or []:
            row = db.scalar(
                select(Requirement)
                .where(Requirement.id == requirement_id, Requirement.project_id == project.id)
                .with_for_update()
            )
            if not row:
                continue
            previous_applicability = row.applicability
            mapped = _requirement_answer(
                row,
                question,
                answer,
                processing_display,
                semantic_interpretations.get(question_id, {}).get(row.id),
            )
            if mapped["skip"]:
                continue
            stored_answer.validation_result = {
                "status": mapped.get("validation_status", "ambiguous"),
                "reason": mapped.get("uncertainty_reason"),
            }
            evidence = {
                "source_id": source.id, "quote": quote, "start_offset": offset,
                "end_offset": offset + len(quote), "verified": True,
            }
            value = mapped.get("canonical_value") if mapped.get("semantic_interpreted") else (
                answer.value if question.question_type in
                {"single_choice", "multiple_choice", "yes_no", "boolean"} else None
            )
            if mapped.get("validation_status") == "conflicting" and row.evidence:
                from app.services.decision_review import compare, record_review
                candidate = {"title": row.title, "identity_key": row.identity_key,
                    "category": row.category, "description": mapped["description"],
                    "disposition": "included", "canonical_value": None, "evidence": [evidence]}
                comparison = compare(row, candidate)
                if comparison.relation in {"conflict", "potential_conflict"}:
                    record_review(db, row, source, candidate, comparison)
                    changed_requirement_ids.add(row.id)
                    updated_count += 1
                    continue
            if mapped.get("validation_status") == "conflicting":
                mapped["disposition"] = "uncertain"
            if row.status == "confirmed":
                # An unclear answer is retained in the response source only.
                # It cannot replace or contradict an established decision.
                if mapped["status"] != "confirmed":
                    continue
                from app.services.decision_review import _meaningful_choice, compare, record_review
                candidate = {
                    "identity_key": row.identity_key or requirement_identity(row.title),
                    "title": row.title, "description": mapped["description"],
                    "category": row.category, "disposition": mapped["disposition"],
                    "canonical_value": value, "evidence": [evidence],
                }
                # Compare the answer's decision text, without the surrounding
                # question, which can introduce unrelated polarity or values.
                result = compare(row, {**candidate, "evidence": []})
                same_value = value is not None and value == row.canonical_value
                same_description = mapped["description"].casefold() == (row.description or "").casefold()
                if same_value or same_description or result.relation == "duplicate":
                    _add_evidence(db, row, [evidence])
                elif (result.relation in {"conflict", "potential_conflict"}
                      and result.category in {"polarity", "boolean", "value", "numeric", "access_control", "exclusive", "explicit_change", "scope"}
                      and _meaningful_choice(mapped["description"])):
                    record_review(db, row, source, candidate, result)
                # Other differences remain in the submitted response for review.
                # They do not establish a contradiction or replace the decision.
            elif mapped.get("validation_status") in {"invalid", "deferred", "ambiguous"}:
                # Preserve the existing decision and its evidence. The original
                # answer is retained on the response for review.
                row.uncertainty_reason = mapped["uncertainty_reason"]
                row.review_state = "required"
                row.status = "unclear"
            else:
                row.status = mapped["status"]
                row.disposition = mapped["disposition"]
                row.description = mapped["description"]
                row.uncertainty_reason = mapped["uncertainty_reason"]
                row.review_state = mapped["review_state"]
                row.origin = "client"
                row.canonical_value = value
                if row.applicability == "conditional" and row.status == "confirmed":
                    if row.disposition == "included":
                        row.applicability = "applicable"
                    elif row.disposition == "excluded":
                        row.applicability = "not_applicable"
                _add_evidence(db, row, [evidence])
            fields = {"status", "description", "disposition"}
            if row.applicability != previous_applicability:
                fields.add("applicability")
            row.manual_fields = sorted(set(row.manual_fields or []) | fields)
            changed_requirement_ids.add(row.id)
            updated_count += 1
        linked = [linked_rows[rid] for rid in question.related_requirement_ids or [] if rid in linked_rows]
        if linked and all((r.status == "confirmed" and r.disposition not in {"uncertain", "conflicting"})
                          or r.disposition == "excluded" for r in linked):
            resolved_question_ids.add(question.id)

    for question_id in resolved_question_ids:
        questions[question_id].active = False
    if resolved_question_ids:
        draft.revision += 1
    response.updated_requirement_count = updated_count
    db.flush()
    return response, updated_count, bool(resolved_question_ids)


def _answer_source_block(
    question: ClarificationQuestion,
    answer: QuestionnaireAnswerInput,
    display: str,
    language_code: str,
    translation: dict,
) -> str:
    lines = [f"Question: {question.text}"]
    if question.options:
        lines.append(f"Client selected canonical option: {answer.value}")
        if answer.display_text:
            lines.append(f"Client selected ({language_code}): {answer.display_text.strip()}")
        if answer.note.strip():
            lines.append(f"Client wrote ({language_code}): {answer.note.strip()}")
    elif isinstance(answer.value, str) and answer.value.strip():
        lines.append(f"Client wrote ({language_code}): {display}")
    elif answer.note.strip():
        lines.append(f"Client wrote ({language_code}): {answer.note.strip()}")
    elif display:
        lines.append(f"Client response ({language_code}): {display}")
    if translation.get("status") == "translated" and translation.get("text"):
        lines.append(f"English translation for processing: {translation['text']}")
    return "\n".join(lines)


def _processing_display(
    question: ClarificationQuestion,
    answer: QuestionnaireAnswerInput,
    display: str,
    translation: dict,
) -> str:
    if translation.get("status") != "translated" or not translation.get("text"):
        return display
    translated = translation["text"]
    if question.options:
        if answer.note.strip():
            base = _display_answer(question, answer)
            if ": " in base:
                return f"{base.split(': ', 1)[0]}: {translated}"
        return display
    return translated


def _answer_evidence_quote(
    question: ClarificationQuestion,
    answer: QuestionnaireAnswerInput,
    display: str,
) -> str:
    if question.options:
        if answer.display_text:
            return answer.display_text.strip()
        if answer.note.strip():
            return answer.note.strip()
        return f"Client selected canonical option: {answer.value}"
    # The source block stores the human-readable label for this sentinel.
    # Quote that same label rather than the internal option ID.
    if isinstance(answer.value, str) and answer.value in {"undecided", "help_me_decide", "no_preference"}:
        return display
    if isinstance(answer.value, str) and answer.value.strip():
        return answer.value.strip()
    if answer.note.strip():
        return answer.note.strip()
    return display

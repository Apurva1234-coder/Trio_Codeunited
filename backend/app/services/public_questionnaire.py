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
    RequirementConflict,
    RequirementEvidence,
    Source,
)
from app.schemas import QuestionnaireAnswerInput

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
        "online", "cash", "card", "credit", "debit", "upi", "wallet",
        "bank transfer", "collect", "collection", "delivery", "deliver",
    ),
    "accepted payment methods": (
        "card", "credit", "debit", "upi", "wallet", "bank transfer", "cash",
    ),
    "supported mobile platform": ("android", "ios", "iphone", "ipad"),
    "image editing approach": (
        "manual", "edit", "upload", "template", "ready-made", "generate",
        "written description", "prompt",
    ),
    "use across device": (
        "same phone", "current device", "another device", "other device",
        "new phone", "switch phones", "sync", "synchronize", "synchronise",
        "cloud", "recover",
    ),
    "user account": (
        "account", "sign in", "sign-in", "log in", "login", "password",
        "without an account", "no account",
    ),
}


def validate_share_current(db: Session, share: QuestionnaireShare, project: Project) -> QuestionnaireDraft:
    draft = db.get(QuestionnaireDraft, share.draft_id)
    if not draft:
        raise ValueError("This questionnaire is no longer available.")
    if project.state_revision != share.project_revision or draft.revision != share.questionnaire_revision:
        raise ValueError("This questionnaire changed after it was shared. Ask the project owner for an updated link.")
    return draft


def _display_answer(question: ClarificationQuestion, answer: QuestionnaireAnswerInput) -> str:
    options = {item.get("value"): item.get("label", item.get("value", "")) for item in (question.options or [])}
    if isinstance(answer.value, list):
        values = [str(value) for value in answer.value]
        if any(value not in options for value in values):
            raise ValueError("An answer contains an option that is not available for this question.")
        text = ", ".join(options[value] for value in values)
    elif isinstance(answer.value, str) and options:
        if answer.value not in options:
            raise ValueError("An answer contains an option that is not available for this question.")
        text = options[answer.value]
    elif answer.value is None or answer.value == "":
        text = ""
    else:
        text = str(answer.value)
    if answer.note.strip():
        text = f"{text}: {answer.note.strip()}" if text else answer.note.strip()
    return text


def _requirement_answer(row: Requirement, question: ClarificationQuestion, answer: QuestionnaireAnswerInput, display: str) -> dict:
    identity = row.identity_key or requirement_identity(row.title)
    raw_value = answer.value
    values = raw_value if isinstance(raw_value, list) else [raw_value]
    normalized_values = [
        value.strip().casefold() for value in values if isinstance(value, str)
    ]
    value = normalized_values[0] if len(normalized_values) == 1 else None
    uncertain = bool(UNDECIDED_VALUES.intersection(normalized_values)) or any(
        phrase in display.casefold()
        for phrase in AMBIGUOUS_TEXT_MARKERS
    )
    if question.question_type in {"short_text", "long_text"}:
        expected_terms = TEXT_DECISION_TERMS.get(identity)
        if expected_terms and not any(term in display.casefold() for term in expected_terms):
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
    elif question.question_type in {"short_text", "long_text", "budget", "date", "number"} and not display:
        return {"skip": True}
    elif value == "other":
        status = "unclear"
        disposition = "uncertain"
        reason = "The client supplied an alternative that needs developer review."

    return {
        "skip": False,
        "status": status,
        "disposition": disposition,
        "description": description,
        "uncertainty_reason": reason,
        "review_state": "required" if status == "unclear" else "clear",
    }


def apply_questionnaire_response(
    db: Session,
    project: Project,
    share: QuestionnaireShare,
    draft: QuestionnaireDraft,
    questions: dict[str, ClarificationQuestion],
    answers: list[QuestionnaireAnswerInput],
    idempotency_key: str,
    client_name: str,
) -> tuple[QuestionnaireResponse, int, bool]:
    if len({answer.question_id for answer in answers}) != len(answers):
        raise ValueError("Each question can only be answered once per submission.")
    if any(answer.question_id not in questions for answer in answers):
        raise ValueError("This questionnaire contains a question that is no longer active.")

    answer_text_by_id = {
        answer.question_id: _display_answer(questions[answer.question_id], answer)
        for answer in answers
    }
    source_text = "\n\n".join(
        f"{questions[answer.question_id].text}\nClient response: {answer_text_by_id[answer.question_id]}"
        for answer in answers
        if answer_text_by_id[answer.question_id]
    )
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
        db.add(
            QuestionnaireAnswer(
                response_id=response.id,
                question_id=question.id,
                answer_value=answer.value,
                answer_text=display,
                source_id=source.id,
            )
        )
        if not display:
            continue
        quote = display
        offset = source_text.find(quote)
        if offset < 0:
            raise ValueError("The submitted answer could not be linked to its preserved source.")
        for requirement_id in question.related_requirement_ids or []:
            row = db.scalar(
                select(Requirement).where(
                    Requirement.id == requirement_id, Requirement.project_id == project.id
                ).with_for_update()
            )
            if not row:
                continue
            mapped = _requirement_answer(row, question, answer, display)
            if mapped["skip"]:
                continue
            prior_disposition = row.disposition
            if row.status == "confirmed" and (
                row.disposition != mapped["disposition"]
                or row.description.casefold() != mapped["description"].casefold()
            ):
                row.status = "unclear"
                row.disposition = "conflicting"
                row.review_state = "required"
                row.uncertainty_reason = "The new client response conflicts with an earlier confirmed requirement."
                db.add(
                    RequirementConflict(
                        requirement_id=row.id,
                        source_id=source.id,
                        previous_disposition=prior_disposition,
                        incoming_disposition=mapped["disposition"],
                        summary="A questionnaire response differs from an earlier confirmed project decision.",
                    )
                )
            else:
                row.status = mapped["status"]
                row.disposition = mapped["disposition"]
                row.description = mapped["description"]
                row.uncertainty_reason = mapped["uncertainty_reason"]
                row.review_state = mapped["review_state"]
                row.origin = "client"
                row.canonical_value = answer.value
            evidence = {
                "source_id": source.id,
                "quote": quote,
                "start_offset": offset,
                "end_offset": offset + len(quote),
                "verified": True,
            }
            existing = row.evidence or []
            if not any(item.get("source_id") == source.id and item.get("quote") == quote for item in existing):
                row.evidence = [*existing, evidence]
            if not db.scalar(
                select(RequirementEvidence.id).where(
                    RequirementEvidence.requirement_id == row.id,
                    RequirementEvidence.source_id == source.id,
                    RequirementEvidence.quote == quote,
                )
            ):
                db.add(
                    RequirementEvidence(
                        requirement_id=row.id,
                        source_id=source.id,
                        quote=quote,
                        start_offset=offset,
                        end_offset=offset + len(quote),
                        verified=True,
                    )
                )
            row.manual_fields = sorted(
                set(row.manual_fields or []) | {"status", "description", "disposition"}
            )
            changed_requirement_ids.add(row.id)
            updated_count += 1
            if row.status == "confirmed" or row.disposition == "excluded":
                resolved_question_ids.add(question.id)

    for question_id in resolved_question_ids:
        questions[question_id].active = False
    if resolved_question_ids:
        draft.revision += 1
    response.updated_requirement_count = updated_count
    db.flush()
    return response, updated_count, bool(resolved_question_ids)

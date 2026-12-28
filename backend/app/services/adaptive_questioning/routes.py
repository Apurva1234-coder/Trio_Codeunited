"""Public, token-scoped adaptive session endpoints. Legacy routes remain independent."""

import json
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AnalysisRun, Project, QuestionnaireResponse, QuestionnaireShare, Requirement, Source
from app.schemas import QuestionnaireAnswerInput, QuestionnaireSubmitRead
from app.services.adaptive_questioning.engine import project_session
from app.services.adaptive_questioning.finalization import materialize, reconcile
from app.services.adaptive_questioning.models import AdaptiveQuestionnaireSession
from app.services.conflict_session import (
    add_conflict_questions, conflict_interpretations, finish_resolutions, session_conflicts, session_overrides,
)
from app.services.public_questionnaire import validate_share_current
from app.translation.languages import normalize_language_code
from app.translation.provider import TranslationError, configured_provider
from app.translation.service import translate_project_texts

router = APIRouter(prefix="/api/v1/public/questionnaires", tags=["adaptive questionnaires"])


class AnswerChange(BaseModel):
    revision: int = Field(ge=0)
    mutation_id: str = Field(min_length=1, max_length=120)
    question_id: str
    value: str | list[str] | int | float | bool | None
    note: str = Field(default="", max_length=2000)


class Finish(BaseModel):
    revision: int = Field(ge=0)
    client_name: str = Field(default="", max_length=160)
    language_code: str = "en"


def _share(db, token):
    digest = sha256(token.encode()).hexdigest()
    share = db.scalar(select(QuestionnaireShare).where(QuestionnaireShare.token_hash == digest))
    if not share:
        raise HTTPException(404, "This questionnaire link is invalid or expired.")
    return share


def _locked(db, share):
    project = db.scalar(select(Project).where(Project.id == share.project_id).with_for_update())
    expires = share.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if not project or share.revoked_at or expires <= datetime.now(UTC):
        raise HTTPException(410, "This questionnaire link is no longer active.")
    # Refresh the share after acquiring the project lock.
    db.refresh(share)
    if share.revoked_at:
        raise HTTPException(410, "This questionnaire link is no longer active.")
    try:
        draft = validate_share_current(db, share, project)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    session = db.scalar(select(AdaptiveQuestionnaireSession).where(
        AdaptiveQuestionnaireSession.share_id == share.id
    ).with_for_update())
    if session is None:
        session = AdaptiveQuestionnaireSession(share_id=share.id, revision=0, answers={}, history=[])
        db.add(session)
        db.flush()
    if session.state != "open":
        raise HTTPException(409, "This questionnaire has already been submitted.")
    return project, draft, session


def _last_check(session):
    return next((item for item in reversed(session.history or [])
                 if item.get("kind") == "clarification_check"), None)


def _projection(db, project, share, session):
    rows = db.scalars(select(Requirement).where(Requirement.project_id == project.id)).all()
    sources = dict(db.execute(select(Source.id, Source.original_text).where(
        Source.project_id == project.id
    )).all())
    latest = db.scalar(select(AnalysisRun).where(AnalysisRun.project_id == project.id)
                       .order_by(AnalysisRun.created_at.desc()).limit(1))
    assessments = ((latest.result or {}).get("gap_investigation", {})
                   .get("complexity_assessments", {}).get("states")) if latest else None
    pre_submission = bool(_last_check(session))
    counts = None
    if pre_submission:
        from app.services.architecture import project_graph
        from app.services.questionnaire import blocker_counts_by_requirement
        counts = blocker_counts_by_requirement(project_graph(db, project.id)["blockers"])
    overrides = session_overrides(db, project.id, session.answers or {})
    projection = project_session(project.id, rows, share.question_snapshot or [],
                                 session.answers or {}, sources, assessments, pre_submission, counts, overrides)
    temporary, temporary_overrides = session_conflicts(rows, projection, session.answers or {})
    if temporary_overrides:
        overrides.update(temporary_overrides)
        projection = project_session(project.id, rows, share.question_snapshot or [],
            session.answers or {}, sources, assessments, pre_submission, counts, overrides)
    return add_conflict_questions(db, project.id, share.question_snapshot or [], projection,
                                  session.answers or {}, temporary)


def _render(db, project, share, session, projection, language, previous=None):
    try:
        language = normalize_language_code(language or share.initial_language)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    questions = [{k: deepcopy(v) for k, v in q.items()
                  if k not in {"related_requirement_ids", "canonical_text_values", "canonical_option_values"}}
                 for q in projection["questions"]]
    status = "not_needed"
    if language != "en":
        positions, texts = [], []
        for q in questions:
            for field in ("text", "help_text"):
                if q.get(field):
                    positions.append((q, field))
                    texts.append(q[field])
            for option in q.get("options", []):
                positions.append((option, "label"))
                texts.append(option.get("label", ""))
        try:
            settings = get_settings()
            translated = translate_project_texts(
                db, project, texts, "en", language, configured_provider(settings),
                allow_partial=True, max_text_characters=settings.translation_max_text_characters,
            )
            status = "translated" if all(t is not None for t in translated) else "partial"
            # Copy option objects before translating labels. Session rules always use original IDs.
            for (obj, field), text in zip(positions, translated, strict=True):
                if text is not None:
                    obj[field] = text
        except TranslationError:
            status = "unavailable"
    for q in questions:
        q["clarification"] = bool(_last_check(session) and q["id"] not in _last_check(session).get("baseline_ids", []))
        q["required"] = False
        q["translation_status"] = status
        q["answer"] = session.answers.get(q["id"])
        q["resolved"] = q["id"] not in projection["unanswered_ids"]
    active = set(projection["active_ids"])
    old = set(previous["active_ids"]) if previous else active
    old_unanswered = set(previous["unanswered_ids"]) if previous else set(projection["unanswered_ids"])
    check = _last_check(session)
    return {
        "project_name": project.name, "introduction": "Please answer the questions below.",
        "questionnaire_revision": share.questionnaire_revision, "revision": session.revision,
        "language_code": language, "translation_status": status, "questions": questions,
        "answers": session.answers, "unanswered_ids": projection["unanswered_ids"],
        "review_ids": projection["review_ids"], "correction_ids": projection["correction_ids"],
        "limit_reached": projection["limit_reached"],
        "deferred_count": len(projection["deferred_decisions"]),
        "complete": projection["complete"],
        "clarification_check": {
            "status": (check["status"] if check and check["revision"] == session.revision else "unchecked"),
            "revision": check["revision"] if check else None,
            "round": check["round"] if check else 0,
        },
        "changes": {"activated_ids": sorted(active - old), "deactivated_ids": sorted(old - active),
                    "resolved_ids": sorted((old_unanswered - set(projection["unanswered_ids"])) & active)},
    }


@router.get("/{token}/adaptive-session")
def load_session(token: str, request: Request, language_code: str | None = None,
                 db: Session = Depends(get_db)):
    share = _share(db, token)
    project, _, session = _locked(db, share)
    if language_code and language_code != "en":
        from app.main import _enforce_translation_request_limit
        _enforce_translation_request_limit(request, "questionnaire")
    result = _render(db, project, share, session, _projection(db, project, share, session), language_code)
    db.commit()
    return result


@router.post("/{token}/adaptive-session/answers")
def save_answer(token: str, body: AnswerChange, request: Request, language_code: str = "en",
                db: Session = Depends(get_db)):
    share = _share(db, token)
    project, _, session = _locked(db, share)
    previous = _projection(db, project, share, session)
    payload = body.model_dump(exclude={"revision", "mutation_id"})
    fingerprint = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    prior = next((item for item in session.history if item.get("mutation_id") == body.mutation_id), None)
    if prior:
        if prior["fingerprint"] != fingerprint:
            raise HTTPException(409, "This mutation ID was already used for a different answer.")
    else:
        if body.revision != session.revision:
            raise HTTPException(409, "This session changed in another tab. Reload before editing.")
        question = next((q for q in previous["questions"] if q["id"] == body.question_id), None)
        if not question:
            raise HTTPException(422, "This question is no longer applicable.")
        options = {o["value"] for o in question.get("options", [])}
        values = body.value if isinstance(body.value, list) else [body.value]
        if options and any(v is not None and v not in options and v != "undecided" for v in values):
            raise HTTPException(422, "Select a valid option.")
        if options and question["question_type"] != "multiple_choice" and isinstance(body.value, list):
            raise HTTPException(422, "Select one option.")
        if isinstance(body.value, list) and len(body.value) > 1:
            from app.services.adaptive_questioning.engine import EXCLUSIVE
            if EXCLUSIVE.intersection(body.value):
                raise HTTPException(422, "Select uncertainty on its own.")
        if not options and isinstance(body.value, str) and len(body.value) > 2000:
            raise HTTPException(422, "The answer is too long.")
        if sum(item.get("kind") != "clarification_check" for item in session.history) >= 500:
            raise HTTPException(409, "This session reached its edit limit. Contact the project owner.")
        answers = dict(session.answers)
        old = answers.get(body.question_id)
        if body.value in (None, "", []) and not body.note.strip():
            answers.pop(body.question_id, None)
        else:
            answers[body.question_id] = payload
        session.answers = answers
        session.revision += 1
        session.history = [*session.history, {
            "mutation_id": body.mutation_id, "fingerprint": fingerprint,
            "question_id": body.question_id, "previous": old, "answer": payload,
        }]
    if language_code != "en":
        from app.main import _enforce_translation_request_limit
        _enforce_translation_request_limit(request, "questionnaire")
    result = _render(db, project, share, session, _projection(db, project, share, session),
                     language_code, previous)
    db.commit()
    return result


@router.post("/{token}/adaptive-session/check")
def check_session(token: str, body: Finish, request: Request, db: Session = Depends(get_db)):
    share = _share(db, token)
    project, _, session = _locked(db, share)
    if body.revision != session.revision:
        raise HTTPException(409, "This session changed. Reload before checking.")
    previous = _projection(db, project, share, session)
    last = _last_check(session)
    if not last:
        # Enable the project-wide projection for this session and all later edits.
        session.revision += 1
        session.history = [*session.history, {"kind": "clarification_check", "revision": -1,
                                          "status": "unchecked", "round": 0,
                                          "baseline_ids": previous["active_ids"]}]
    projection = _projection(db, project, share, session)
    status = "needs_answers" if projection["unanswered_ids"] or projection["correction_ids"] else "ready"
    last = _last_check(session)
    signature = sha256(json.dumps({"active": projection["active_ids"],
        "unanswered": projection["unanswered_ids"], "review": projection["review_ids"],
        "corrections": projection["correction_ids"], "limited": projection["limit_reached"]}, sort_keys=True).encode()).hexdigest()
    if not last or last["revision"] != session.revision or last.get("signature") != signature:
        # Rechecking an unchanged session makes no progress and creates no new round.
        round_number = (last or {}).get("round", 0) + int((last or {}).get("signature") != signature)
        session.history = [*session.history, {"kind": "clarification_check", "revision": session.revision,
            "status": status, "round": round_number, "signature": signature,
            "deferred_decisions": projection["deferred_decisions"],
            "baseline_ids": (last or {}).get("baseline_ids", [])}]
    result = _render(db, project, share, session, projection, body.language_code, previous)
    db.commit()
    return result


@router.post("/{token}/adaptive-session/submit", response_model=QuestionnaireSubmitRead)
async def submit_session(token: str, body: Finish, request: Request,
                         idempotency_key: str = Header(alias="Idempotency-Key"),
                         db: Session = Depends(get_db)):
    if not idempotency_key or len(idempotency_key) > 120:
        raise HTTPException(400, "A valid Idempotency-Key header is required.")
    share = _share(db, token)
    # Serialize with both legacy submissions and developer edits.
    db.scalar(select(Project).where(Project.id == share.project_id).with_for_update())
    prior = db.scalar(select(QuestionnaireResponse).where(QuestionnaireResponse.share_id == share.id))
    if prior:
        if prior.idempotency_key != idempotency_key:
            raise HTTPException(409, "A response has already been submitted.")
        return QuestionnaireSubmitRead(submitted=True, response_id=prior.id,
            project_revision=prior.project_revision, updated_requirement_count=prior.updated_requirement_count)
    project, draft, session = _locked(db, share)
    if body.revision != session.revision:
        raise HTTPException(409, "This session changed. Reload before submitting.")
    check = _last_check(session)
    if not check or check["revision"] != session.revision or check["status"] != "ready":
        raise HTTPException(409, "Check the remaining details before submitting.")
    projection = _projection(db, project, share, session)
    if projection["unanswered_ids"] or projection["correction_ids"]:
        raise HTTPException(422, "Answer the remaining questions before submitting.")
    try:
        language = normalize_language_code(body.language_code)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        questions = materialize(db, project, draft, projection, session.answers, share)
        display_questions = {
            q["id"]: q for q in _render(db, project, share, session, projection, language)["questions"]
        }
        answers = [QuestionnaireAnswerInput(**{
            **session.answers[q["id"]],
            "display_text": ", ".join(o["label"] for o in display_questions[q["id"]].get("options", [])
                if o["value"] in (session.answers[q["id"]]["value"]
                if isinstance(session.answers[q["id"]]["value"], list)
                else [session.answers[q["id"]]["value"]])) or None,
        }) for q in projection["questions"] if q["id"] in questions]
        translations = {a.question_id: {"status": "not_needed"} for a in answers}
        if language != "en":
            from app.main import _enforce_translation_request_limit
            _enforce_translation_request_limit(request, "answer")
            texts = [(a.question_id, a.note.strip() if questions[a.question_id].options
                      else str(a.value or a.note).strip()) for a in answers]
            texts = [(qid, text) for qid, text in texts if text]
            try:
                settings = get_settings()
                provider = configured_provider(settings)
                translated = translate_project_texts(db, project, [t for _, t in texts], language,
                    "en", provider, allow_partial=True,
                    max_text_characters=settings.translation_max_text_characters)
                for (qid, _), text in zip(texts, translated, strict=True):
                    translations[qid] = {"text": text, "status": "translated" if text else "pending",
                                         "model_version": provider.model_version}
            except TranslationError:
                for qid, _ in texts:
                    translations[qid] = {"status": "pending"}
        from app.main import _interpret_written_questionnaire_answers
        conflict_values, resolutions = conflict_interpretations(db, project.id, projection, session.answers)
        for conflict, _, _, _ in resolutions:
            if isinstance(conflict, dict):
                row = db.scalar(select(Requirement).where(Requirement.id == conflict["requirement_id"],
                    Requirement.project_id == project.id).with_for_update())
                if not row:
                    raise ValueError("The conflict decision is no longer available.")
                # The existing reconciler can now apply the explicitly validated
                # resolution without treating it as an unsolicited overwrite.
                row.status, row.disposition, row.review_state = "unclear", "conflicting", "required"
        ordinary_answers = [a for a in answers if a.question_id not in conflict_values]
        supplemental, interpretations = await _interpret_written_questionnaire_answers(
            db, project.id, ordinary_answers, questions, translations
        )
        interpretations.update(conflict_values)
        response, count, _ = reconcile(db, project, share, draft, questions, answers,
            idempotency_key, body.client_name, language, translations, supplemental, interpretations)
        finish_resolutions(db, project.id, response, resolutions)
        session.state = "submitted"
        session.submission_key = idempotency_key
        db.commit()
        return QuestionnaireSubmitRead(submitted=True, response_id=response.id,
            project_revision=project.state_revision, updated_requirement_count=count)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except Exception:
        db.rollback()
        raise

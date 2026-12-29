import asyncio
import json
import logging
import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai.prompts import HARNESS_VERSION
from app.ai.provider import (
    ANALYSIS_TIMEOUT_DETAIL,
    ProviderFailure,
    ProviderNotConfigured,
    analysis_deadline,
    analyze_with_gemini,
    extraction_context,
    investigate_gaps_with_gemini,
)
from app.authentication import (
    get_current_user,
    hash_password,
    issue_session,
    require_project_membership,
    verify_password,
)
from app.config import get_settings
from app.database import get_db
from app.engines import (
    SCHEMA_VERSION,
    build_questions,
    make_cache_key,
    question_read,
    requirement_identity,
    requirement_read,
    restore_source_quotations,
    verified_deliverables,
    verify_requirements,
)
from app.models import (
    AnalysisCache,
    AnalysisRun,
    ArchitectureComponent,
    AuthSession,
    BriefDraft,
    ClarificationQuestion,
    Project,
    ProjectApproval,
    ProjectApprovalLink,
    ProjectCapability,
    ProjectChange,
    ProjectGoal,
    ProjectMembership,
    ProjectWorkflow,
    QuestionnaireAnswer,
    QuestionnaireDraft,
    QuestionnaireResponse,
    QuestionnaireShare,
    Requirement,
    Source,
    User,
)
from app.registries import (
    CAPABILITY_REGISTRY,
    COMPONENT_REGISTRY,
    DOMAIN_REGISTRY,
    QUESTION_TEMPLATE_REGISTRY,
    augment_analysis_candidate,
)
from app.schemas import (
    AnalysisCandidate,
    AnalysisRequest,
    AnalysisResponse,
    ApprovalLinkRead,
    ArchitectureComponentUpdate,
    BriefRead,
    BriefUpdate,
    GuestSessionCreate,
    GuestSessionRead,
    LoginRequest,
    ProjectCapabilityUpdate,
    ProjectChangeRead,
    ProjectCreate,
    ProjectGraphRead,
    ProjectRead,
    PublicApprovalRead,
    PublicApprovalSubmit,
    PublicQuestionnaireRead,
    QuestionnaireDraftRead,
    QuestionnaireResponseRead,
    QuestionnaireShareRead,
    QuestionnaireSubmit,
    QuestionnaireSubmitRead,
    QuestionUpdate,
    ReadinessRead,
    RequirementUpdate,
    SessionRead,
    ShareCreate,
    SourceRead,
    TranslationCorrection,
    UserCreate,
    UserRead,
    WorkflowUpdate,
)
from app.security import (
    SESSION_COOKIE,
    check_origin,
    guard_request,
    release_lease,
    request_actor,
    set_session_cookie,
)
from app.services.adaptive_questioning.routes import router as adaptive_questionnaire_router
from app.services.architecture import (
    project_graph,
    resolve_project_architecture,
    verify_architecture_candidates,
)
from app.services.capabilities import verify_capability_candidates
from app.services.change_impact import change_impact
from app.services.coverage import assess_project_coverage
from app.services.decision_intelligence import candidate_coverage, match_decisions, recover_coverage
from app.services.decision_review import reconcile_reviewed_requirements
from app.services.decision_review_routes import router as decision_review_router
from app.services.discovery import (
    add_material_decision_questions,
    add_requirement_input_and_availability_questions,
    add_source_backed_responsibility_facts,
    add_time_selection_confirmation_dependency,
    apply_candidate_reviews,
    assign_implementation_decision_owners,
    candidate_gap_targets,
    contextualize_quality_questions,
    contextualize_question_batch,
    expand_capability_requirements,
    investigation_report,
    materialize_unresolved_assessments,
    merge_supplemental_candidate,
    reconcile_project_capability_decisions,
    validate_complexity_assessments,
)
from app.services.domain_reconciliation import revalidate_domain_scope
from app.services.goals import goal_read, reconcile_project_goals, verify_goal_candidates
from app.services.project_state import record_project_change, requirement_state_signature
from app.services.public_questionnaire import apply_questionnaire_response, validate_share_current
from app.services.questionnaire import (
    CLIENT_QUESTION_BATCH_SIZE,
    attach_followup_questions,
    blocker_counts_by_requirement,
    draft_question_read,
    order_questions_by_priority,
    reconcile_questionnaire_draft,
    select_question_batch,
)
from app.services.readiness import project_readiness
from app.services.reconciliation import mark_manual_fields, reconcile_requirements
from app.services.reevaluation import assessment_changes, assessment_snapshot
from app.services.workflows import (
    propose_evidence_linked_user_workflow,
    reconcile_project_workflows,
    reconcile_workflow_decisions,
    verify_workflow_candidates,
    workflow_read,
)
from app.translation.languages import normalize_language_code
from app.translation.provider import TranslationError, configured_provider
from app.translation.service import translate_project_texts
from app.uploads import FORMATS, LIMIT, durable_uploads_enabled, normalize_input
from app.uploads import router as upload_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("briefready")
settings = get_settings()
app = FastAPI(title="BriefReady API", version="0.2.0")
ANALYSIS_REQUEST_TIMEOUT_SECONDS = 60


@app.middleware("http")
async def security_controls(request: Request, call_next):
    lease = None
    try:
        lease = await run_in_threadpool(guard_request, request)
        return await call_next(request)
    except HTTPException as exc:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
    finally:
        if lease:
            await run_in_threadpool(release_lease, lease)


app.include_router(upload_router)
app.include_router(adaptive_questionnaire_router)


@app.get("/api/v1/projects/{project_id}/questionnaire-links/{share_id}/reference-images/{reference_id}")
def get_questionnaire_reference(project_id: str, share_id: str, reference_id: str,
                                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services.adaptive_questioning.models import AdaptiveQuestionnaireSession
    from app.services.adaptive_questioning.routes import reference_image
    require_project_membership(db, project_id, user)
    session = db.scalar(select(AdaptiveQuestionnaireSession).join(
        QuestionnaireShare, AdaptiveQuestionnaireSession.share_id == QuestionnaireShare.id
    ).where(QuestionnaireShare.id == share_id, QuestionnaireShare.project_id == project_id))
    if not session:
        raise HTTPException(404, "Questionnaire session not found.")
    return reference_image(session, reference_id)
app.include_router(decision_review_router)
allowed_origins = {settings.frontend_url.rstrip("/")}
if settings.app_env.casefold() == "development":
    allowed_origins.update({"http://localhost:3000", "http://127.0.0.1:3000"})
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization", "Idempotency-Key", "X-BriefReady-AI-Consent"],
)


def project_read(project: Project) -> ProjectRead:
    return ProjectRead(
        id=project.id,
        name=project.name,
        created_at=project.created_at,
        state_revision=project.state_revision,
    )


def brief_from_result(
    result: dict,
    requirements: list[Requirement],
    draft: BriefDraft | None = None,
    project_revision: int | None = None,
    questionnaire: list[dict] | None = None,
    goals: list[ProjectGoal] | None = None,
    workflows: list[ProjectWorkflow] | None = None,
    discovery_coverage: dict | None = None,
) -> BriefRead:
    ordered_requirements = sorted(
        requirements, key=lambda row: (row.status != "confirmed", row.title.casefold())
    )
    output = [requirement_read(row) for row in ordered_requirements]
    questions = [
        question_read(q, requirements)
        for q in order_questions_by_priority(
            questionnaire if questionnaire is not None else result.get("questions", [])
        )
    ]
    unresolved = sum(1 for r in output if r.status != "confirmed")
    return BriefRead(
        overview=result.get("overview", ""),
        objective=result.get("objective", ""),
        project_type=result.get("project_type", "general"),
        goals=[goal_read(row) for row in (goals or [])],
        workflows=[workflow_read(row) for row in (workflows or [])],
        deliverables=result.get("deliverables", []),
        requirements=output,
        open_questions=questions,
        edited_text=draft.edited_text if draft else None,
        draft_revision=draft.revision if draft else None,
        review_items=result.get("review_items", []),
        project_revision=project_revision,
        discovery_coverage=discovery_coverage or result.get("discovery_coverage", {}),
        completion_note=(
            "Open decisions are marked To be confirmed. No unsupported details have been added."
            if unresolved
            else "Requirements are based on verified source evidence."
        ),
    )


def _cached_candidate(cache: AnalysisCache) -> tuple[AnalysisCandidate, dict]:
    envelope = dict(cache.result)
    candidate_data = envelope.get("candidate", envelope)
    candidate = AnalysisCandidate.model_validate(candidate_data)
    return candidate, envelope


def _has_verified_analysis(candidate: AnalysisCandidate, source_id: str, source_text: str) -> bool:
    """Require a verified finding or an explicit unresolved decision for ambiguous briefs."""
    restored = restore_source_quotations(candidate, source_text)
    accepted, _ = verify_requirements(restored, source_id, source_text)
    return any(
        (row["status"] in {"confirmed", "unclear"} and row["evidence"])
        or row["status"] == "missing"
        for row in accepted
    )


def _semantic_project_context(db: Session, project_id: str) -> dict:
    requirements = db.scalars(
        select(Requirement)
        .where(Requirement.project_id == project_id)
        .order_by(Requirement.importance.desc(), Requirement.updated_at.desc())
        .limit(48)
    ).all()
    goals = db.scalars(
        select(ProjectGoal)
        .where(ProjectGoal.project_id == project_id)
        .order_by(ProjectGoal.updated_at.desc())
        .limit(16)
    ).all()
    workflows = db.scalars(
        select(ProjectWorkflow)
        .where(ProjectWorkflow.project_id == project_id)
        .order_by(ProjectWorkflow.updated_at.desc())
        .limit(16)
    ).all()
    capabilities = db.scalars(
        select(ProjectCapability)
        .where(ProjectCapability.project_id == project_id, ProjectCapability.active.is_(True))
        .order_by(ProjectCapability.updated_at.desc())
        .limit(24)
    ).all()
    return {
        "existing_requirements": [
            {
                "id": row.id,
                "identity": row.identity_key,
                "title": row.title,
                "kind": row.kind,
                "status": row.status,
                "applicability": row.applicability,
                "value": row.canonical_value,
                "disposition": row.disposition,
                "review_state": row.review_state,
                "manual_fields": row.manual_fields or [],
                "evidence_excerpts": [
                    str(item.get("quote", ""))[:240]
                    for item in (row.evidence or [])[:2]
                    if isinstance(item, dict) and item.get("verified")
                ],
            }
            for row in requirements
        ],
        "existing_goals": [
            {"id": row.id, "description": row.description, "status": row.status}
            for row in goals
        ],
        "existing_workflows": [
            {
                "id": row.id,
                "actor": row.actor,
                "goal": row.goal,
                "steps": (row.steps or [])[:10],
                "review_state": row.review_state,
                "manual_fields": row.manual_fields or [],
            }
            for row in workflows
            if row.review_state != "rejected"
        ],
        "active_capabilities": [
            {
                "key": row.capability_key,
                "label": row.label,
                "review_state": row.review_state,
                "requirement_ids": row.requirement_ids or [],
            }
            for row in capabilities
            if row.review_state != "rejected"
        ],
    }


async def _run_targeted_gap_investigation(
    source_text: str, candidate: AnalysisCandidate, project_context: dict
) -> tuple[AnalysisCandidate, dict, int, int, int]:
    candidate = restore_source_quotations(candidate, source_text)
    targets = candidate_gap_targets(candidate, source_text)
    metadata = {
        "status": "not_needed",
        "target_count": len(targets),
        "supplemental_count": 0,
        "provider_requests": 0,
    }
    if not targets:
        return contextualize_quality_questions(candidate, source_text), metadata, 0, 0, 0
    try:
        provisional = add_source_backed_responsibility_facts(
            augment_analysis_candidate(candidate, source_text).candidate, source_text
        )
        project_context = {**project_context, "provisional_decisions": [
            {"title": row.title, "status": row.status.value, "description": row.description}
            for row in provisional.requirements if row.kind == "decision"
        ]}
        supplemental, _, input_tokens, output_tokens, latency_ms, provider_requests = (
            await investigate_gaps_with_gemini(source_text, candidate, targets, project_context)
        )
    except (ProviderFailure, ProviderNotConfigured) as exc:
        logger.warning("Targeted gap investigation failed (%s)", getattr(exc, "category", type(exc).__name__))
        metadata.update(
            status="failed",
            provider_requests=getattr(exc, "attempts", 0),
            error_type=type(exc).__name__,
            error_category=getattr(exc, "category", "not_configured"),
        )
        return contextualize_quality_questions(candidate, source_text), metadata, 0, 0, 0

    fields = (
        "requirements",
        "goals",
        "workflows",
        "capabilities",
        "architecture_components",
        "deliverables",
        "questions",
    )
    before = sum(len(getattr(candidate, field)) for field in fields)
    try:
        supplemental = restore_source_quotations(supplemental, source_text)
        merged = merge_supplemental_candidate(candidate, supplemental, source_text)
        merged, materialized_assessments = materialize_unresolved_assessments(
            merged, targets
        )
        merged = propose_evidence_linked_user_workflow(merged, source_text)
    except ValueError as exc:
        logger.warning("Targeted candidates could not be consolidated (%s)", type(exc).__name__)
        metadata.update(status="failed", provider_requests=provider_requests,
                        error_type=type(exc).__name__, latency_ms=latency_ms)
        return candidate, metadata, input_tokens, output_tokens, latency_ms
    metadata["coverage"] = investigation_report(merged, targets)
    metadata["materialized_assessment_candidates"] = materialized_assessments
    metadata["complexity_assessments"] = validate_complexity_assessments(
        merged, targets, source_text
    )
    after = sum(len(getattr(merged, field)) for field in fields)
    supplemental_count = after - before
    if supplemental_count == 0 and merged.model_dump(mode="json") != candidate.model_dump(mode="json"):
        supplemental_count = 1
    metadata.update(
        status="completed",
        provider_requests=provider_requests,
        supplemental_count=supplemental_count,
        latency_ms=latency_ms,
    )
    return merged, metadata, input_tokens, output_tokens, latency_ms


async def _interpret_written_questionnaire_answers(
    db: Session, project_id: str, answers: list,
    questions: dict[str, ClarificationQuestion], translations: dict[str, dict],
    preferred_language: str = "en",
) -> tuple[AnalysisCandidate | None, dict[str, dict]]:
    """Validate written answers against their own decisions in one bounded call."""
    from app.services.answer_intelligence import interpret_answers
    from app.services.answer_validation import DEFERRED, text_issue
    from app.services.public_questionnaire import _display_answer

    targets = []
    answer_texts = {}
    interpretations = {}
    for answer in answers:
        question = questions.get(answer.question_id)
        if not question or question.options and not answer.note.strip():
            continue
        selected = answer.value if isinstance(answer.value, list) else [answer.value]
        if any(isinstance(v, str) and v.casefold() in DEFERRED for v in selected) and not answer.note.strip():
            continue
        if translations.get(question.id, {}).get("status") == "pending":
            continue
        text = answer.note.strip() if question.options or (
            isinstance(answer.value, str) and answer.value in {"undecided", *DEFERRED} and answer.note.strip()
        ) else _display_answer(question, answer)
        if not text:
            continue
        rows = db.scalars(select(Requirement).where(
            Requirement.project_id == project_id,
            Requirement.id.in_(question.related_requirement_ids or []),
        )).all()
        for row in rows:
            if (row.status not in {"missing", "unclear"}
                or row.applicability not in {"applicable", "conditional"} or row.disposition == "excluded"
                or row.decision_owner not in {"client", "joint"}):
                continue
            issue = text_issue(text, question.text)
            if issue:
                interpretations.setdefault(question.id, {})[row.id] = {
                    "status": "unclear", "disposition": "uncertain", "validation_status": issue,
                    "description": row.description, "review_state": "required",
                    "uncertainty_reason": "The client has not supplied a usable decision." if issue != "deferred"
                    else "The client explicitly deferred this decision.",
                    "canonical_value": None, "evidence_quote": text[:1000],
                    "follow_up_question": "",
                }
                continue
            answer_texts[(question.id, row.id)] = text
            targets.append({
                "question_id": question.id, "requirement_id": row.id,
                "decision_title": row.title, "decision_description": row.description,
                "question": question.text, "answer": text,
                "translation": translations.get(question.id, {}).get("text"),
                "options": question.options or [],
                "selected_value": answer.value if question.options else None,
            })
    if not targets:
        return None, interpretations
    try:
        result = await interpret_answers(targets, preferred_language)
    except (ProviderFailure, ProviderNotConfigured) as exc:
        logger.warning("Answer validation unavailable project=%s reason=%s", project_id,
                       getattr(exc, "category", type(exc).__name__))
        raise HTTPException(503, "Answer validation is temporarily unavailable. Your questionnaire draft is preserved. Please retry.") from exc

    seen = set()
    target_by_key = {(t["question_id"], t["requirement_id"]): t for t in targets}
    for item in result.decisions:
        key = (item.question_id, item.requirement_id)
        text = answer_texts.get(key)
        if not text or key in seen or not item.answer_quote.strip() or item.answer_quote.strip() not in text:
            continue
        seen.add(key)
        resolved = item.status == "resolved"
        target = target_by_key[key]
        value = item.canonical_value
        if target["options"]:
            selected = target["selected_value"]
            allowed = {o.get("value") for o in target["options"]}
            values = selected if isinstance(selected, list) else [selected]
            value = selected if all(v in allowed and v not in {"other", "undecided", "not_sure", "help_me_decide"}
                                    for v in values) else None
        elif value is not None:
            values = value if isinstance(value, list) else [value]
            if not all(str(v).casefold().replace("_", " ") in text.casefold() for v in values):
                value = None
        interpretations.setdefault(item.question_id, {})[item.requirement_id] = {
            "validation_status": {"resolved": "valid", "partial": "incomplete", "unclear": "ambiguous",
                                  "ambiguous": "ambiguous", "invalid": "invalid",
                                  "conflicting": "conflicting"}[item.status],
            "status": "confirmed" if resolved else "unclear",
            "disposition": "included" if resolved else "conflicting" if item.status == "conflicting" else "uncertain",
            "description": item.description.strip() or item.answer_quote.strip(),
            "uncertainty_reason": None if resolved else item.remaining_unknown or "The answer needs clarification.",
            "review_state": "clear" if resolved else "required",
            "canonical_value": value if resolved else None, "evidence_quote": item.answer_quote.strip(),
            "follow_up_question": item.follow_up_question.strip() if not resolved else "",
        }
    if seen != set(answer_texts):
        logger.warning("Written answer validation rejected project=%s reason=identity_or_quote_failure", project_id)
        raise HTTPException(503, "Answer validation is temporarily unavailable. Your questionnaire draft is preserved. Please retry.")
    # A missing or unlinked model decision remains open for clarification.
    allowed_text = "\n".join(answer_texts.values())
    question_titles = {title for q in result.new_questions for title in q.related_titles}
    additions = [r for r in result.new_requirements if (
        r.evidence and all(e.quote.strip() and e.quote.strip() in allowed_text for e in r.evidence)
    ) or (r.status.value == "missing" and r.kind == "decision" and r.title in question_titles)]
    titles = {r.title for r in additions}
    new_questions = [q for q in result.new_questions if q.related_titles and set(q.related_titles) <= titles]
    supplemental = AnalysisCandidate(requirements=additions, questions=new_questions) if additions else None
    return supplemental, interpretations


def _canonical_data(rows: list[Requirement]) -> list[dict]:
    data = []
    for row in rows:
        item = requirement_read(row).model_dump(mode="json")
        item["identity_key"] = row.identity_key
        item["importance"] = row.importance
        data.append(item)
    return data


def _reconcile_semantic_capability_decisions(
    db: Session, project: Project, *, summary: str
) -> tuple[str, ...]:
    changed_ids = reconcile_project_capability_decisions(db, project.id)
    if changed_ids:
        record_project_change(
            db,
            project,
            origin="system",
            operation_type="requirements_reconciled",
            affected_ids=list(changed_ids),
            summary=summary,
        )
    return changed_ids


def _active_questionnaire(
    db: Session, project_id: str
) -> tuple[QuestionnaireDraft | None, list[dict]]:
    draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
    if draft is None:
        return None, []
    rows = db.scalars(
        select(ClarificationQuestion)
        .where(ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True))
        .order_by(ClarificationQuestion.position, ClarificationQuestion.id)
    ).all()
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    questions = _questions_for_open_requirements([draft_question_read(row) for row in rows], requirements)
    seen = set()
    unique = []
    for question in questions:
        target = tuple(question.get("related_requirement_ids", []))
        if target not in seen:
            seen.add(target)
            unique.append(question)
    return draft, order_questions_by_priority(unique)


def _questions_for_open_requirements(
    questions: list[dict], requirements: list[Requirement]
) -> list[dict]:
    from app.services.answer_validation import DEFERRED_REASON
    open_ids = {
        row.id
        for row in requirements
        if row.status in {"unclear", "missing"}
        and row.applicability in {"applicable", "conditional"}
        and row.disposition != "excluded"
        and row.uncertainty_reason != DEFERRED_REASON
        and row.decision_owner in {"client", "joint"}
    }
    return [
        question
        for question in questions
        if len(set(question.get("related_requirement_ids", []))) == 1
        and open_ids.intersection(question.get("related_requirement_ids", []))
    ]


def _merge_question_backlog(current: list[dict], backlog: list[dict], requirements: list[Requirement]) -> list[dict]:
    """Refresh ranks while retaining contextual questions outside the current batch."""
    open_ids = {
        row.id for row in requirements
        if row.status in {"unclear", "missing"}
        and row.applicability in {"applicable", "conditional"}
        and row.disposition != "excluded"
        and row.decision_owner in {"client", "joint"}
    }
    old_by_ids = {
        tuple(sorted(set(item.get("related_requirement_ids", [])))): item
        for item in backlog
        if item.get("related_requirement_ids")
        and set(item.get("related_requirement_ids", [])) & open_ids
    }
    merged: list[dict] = []
    seen: set[tuple[str, ...]] = set()
    for item in current:
        ids = tuple(sorted(set(item.get("related_requirement_ids", []))))
        prior = old_by_ids.get(ids)
        is_generic = item.get("text", "").casefold().startswith("what should be included in ")
        if prior and is_generic and not prior.get("text", "").casefold().startswith("what should be included in "):
            item = {
                **item,
                **{key: prior[key] for key in (
                    "text", "why_it_matters", "internal_intent", "question_type", "options", "help_text"
                ) if key in prior},
            }
        merged.append(item)
        if ids:
            seen.add(ids)
    for item in backlog:
        ids = tuple(sorted(set(item.get("related_requirement_ids", []))))
        if len(ids) != 1 or not (set(ids) & open_ids) or ids in seen:
            continue
        merged.append(item)
        seen.add(ids)
    return merged


def _token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def _load_live_questionnaire_share(db: Session, token: str):
    share = db.scalar(
        select(QuestionnaireShare).where(QuestionnaireShare.token_hash == _token_digest(token))
    )
    if not share:
        raise HTTPException(404, "This questionnaire link is invalid or expired.")
    expires_at = (
        share.expires_at.replace(tzinfo=UTC)
        if share.expires_at.tzinfo is None
        else share.expires_at
    )
    if share.revoked_at or expires_at <= datetime.now(UTC):
        raise HTTPException(410, "This questionnaire link is no longer active.")
    project = db.get(Project, share.project_id)
    if not project:
        raise HTTPException(404, "This questionnaire is no longer available.")
    try:
        draft = validate_share_current(db, share, project)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return share, project, draft


def _load_live_approval_link(db: Session, token: str):
    link = db.scalar(
        select(ProjectApprovalLink).where(ProjectApprovalLink.token_hash == _token_digest(token))
    )
    if not link:
        raise HTTPException(404, "This approval link is invalid or expired.")
    expires_at = (
        link.expires_at.replace(tzinfo=UTC) if link.expires_at.tzinfo is None else link.expires_at
    )
    if link.revoked_at or expires_at <= datetime.now(UTC):
        raise HTTPException(410, "This approval link is no longer active.")
    project = db.get(Project, link.project_id)
    if not project:
        raise HTTPException(404, "This project is no longer available.")
    draft = db.scalar(select(BriefDraft).where(BriefDraft.project_id == project.id))
    if (
        project.scope_revision != link.scope_revision
        or (draft.revision if draft else None) != link.brief_draft_revision
    ):
        raise HTTPException(
            409,
            "The project scope changed after this link was created. Ask the project owner for an updated brief.",
        )
    return link, project, draft


@app.get("/api/v1/upload-policy")
def upload_policy():
    return {"extensions": sorted(FORMATS), "max_bytes": LIMIT,
            "max_seconds": settings.recording_max_seconds,
            "storage_mode": "direct_blob" if durable_uploads_enabled() else "backend"}


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "environment": settings.app_env}


@app.post("/api/v1/auth/register", response_model=SessionRead, status_code=201)
def register(body: UserCreate, request: Request, response: Response, db: Session = Depends(get_db)):
    if request.headers.get("origin"):
        check_origin(request)
    email = str(body.email).strip().casefold()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists.")
    is_first_account = db.scalar(select(func.count()).select_from(User)) == 0
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    if is_first_account and settings.app_env.casefold() == "development":
        legacy_projects = db.scalars(
            select(Project).where(~exists().where(ProjectMembership.project_id == Project.id))
        ).all()
        for project in legacy_projects:
            db.add(ProjectMembership(project_id=project.id, user_id=user.id, role="owner"))
    token = issue_session(db, user)
    db.commit()
    if request.headers.get("origin"):
        set_session_cookie(response, token, 12 * 60 * 60)
    return SessionRead(
        access_token=None if request.headers.get("origin") else token,
        expires_in=12 * 60 * 60,
        user=UserRead(id=user.id, email=user.email),
    )


@app.post("/api/v1/auth/guest", response_model=GuestSessionRead, status_code=201)
def create_guest_session(
    body: GuestSessionCreate,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Start or renew a browser-scoped workspace without a sign-in screen."""
    if not settings.guest_sessions_enabled:
        raise HTTPException(404, "Guest workspaces are not enabled.")
    check_origin(request)
    # Only an existing authenticated session can recover an existing workspace.
    # Legacy device IDs are deliberately ignored.
    actor = request_actor(request)
    user = db.get(User, actor) if actor else None
    if user and request.cookies.get(SESSION_COOKIE) and not request.headers.get("authorization"):
        return GuestSessionRead(expires_in=0)
    if user and not user.email.endswith("@guest.briefready.com"):
        user = None
    old_token = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    if user is None:
        email = f"guest-{token_urlsafe(32).lower()}@guest.briefready.com"
        user = User(email=email, password_hash=hash_password(token_urlsafe(48)))
        db.add(user)
        db.flush()
    lifetime = timedelta(days=30)
    token = issue_session(db, user, lifetime=lifetime)
    if old_token and actor == user.id:
        previous = db.scalar(select(AuthSession).where(
            AuthSession.token_hash == sha256(old_token.encode()).hexdigest()))
        if previous:
            previous.revoked_at = datetime.now(UTC)
    db.commit()
    set_session_cookie(response, token, int(lifetime.total_seconds()))
    return GuestSessionRead(
        expires_in=int(lifetime.total_seconds()),
    )


@app.post("/api/v1/auth/login", response_model=SessionRead)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    if request.headers.get("origin"):
        check_origin(request)
    email = str(body.email).strip().casefold()
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Email or password is incorrect.")
    token = issue_session(db, user)
    db.commit()
    if request.headers.get("origin"):
        set_session_cookie(response, token, 12 * 60 * 60)
    return SessionRead(
        access_token=None if request.headers.get("origin") else token,
        expires_in=12 * 60 * 60,
        user=UserRead(id=user.id, email=user.email),
    )


@app.get("/api/v1/auth/me", response_model=UserRead)
def current_account(user: User = Depends(get_current_user)):
    return UserRead(id=user.id, email=user.email)


@app.post("/api/v1/auth/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    token = (authorization or "").removeprefix("Bearer ").strip() or request.cookies.get(SESSION_COOKIE, "")
    token_hash = sha256(token.encode()).hexdigest()
    session = db.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == token_hash, AuthSession.user_id == user.id
        )
    )
    if session and not session.revoked_at:
        session.revoked_at = datetime.now(UTC)
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@app.post("/api/v1/projects", response_model=ProjectRead, status_code=201)
def create_project(
    body: ProjectCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = Project(name=body.name.strip())
    db.add(project)
    db.flush()
    db.add(ProjectMembership(project_id=project.id, user_id=user.id, role="owner"))
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="project_created",
        affected_ids=[project.id],
        summary="Created the project.",
    )
    db.commit()
    db.refresh(project)
    return project_read(project)


@app.get("/api/v1/projects", response_model=list[ProjectRead])
def list_projects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        project_read(project)
        for project in db.scalars(
            select(Project)
            .join(ProjectMembership)
            .where(ProjectMembership.user_id == user.id)
            .order_by(Project.updated_at.desc())
        ).all()
    ]


@app.get("/api/v1/projects/{project_id}/changes", response_model=list[ProjectChangeRead])
def list_project_changes(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user)
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found.")
    return db.scalars(
        select(ProjectChange)
        .where(ProjectChange.project_id == project_id)
        .order_by(ProjectChange.revision)
    ).all()


@app.get("/api/v1/projects/{project_id}/architecture", response_model=ProjectGraphRead)
def get_project_architecture(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user)
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found.")
    return project_graph(db, project_id)


@app.get("/api/v1/projects/{project_id}/intelligence")
def get_project_intelligence(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user)
    for _ in range(3):
        project = db.scalar(select(Project).where(Project.id == project_id).execution_options(populate_existing=True))
        if not project:
            raise HTTPException(404, "Project not found.")
        revision = project.state_revision
        graph = project_graph(db, project_id)
        readiness = project_readiness(db, project, graph=graph)
        current = db.scalar(select(Project.state_revision).where(Project.id == project_id))
        if current == revision:
            # Keep the legacy response field for older clients, using the same
            # revision and readiness decisions as the canonical graph.
            graph["exploration_graph"] = dict(graph)
            return {"project_revision": revision, "graph": graph, "readiness": readiness}
        db.expire_all()
    raise HTTPException(409, "Project changed during calculation. Refresh and try again.")


@app.post("/api/v1/projects/{project_id}/architecture/refresh", response_model=ProjectGraphRead)
def refresh_project_architecture(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found.")
    latest = db.scalar(
        select(AnalysisRun).where(AnalysisRun.project_id == project_id)
        .order_by(AnalysisRun.created_at.desc())
    )
    stored_domains = (latest.result or {}).get("domain_keys", []) if latest else []
    _, retired_ids = revalidate_domain_scope(db, project_id, stored_domains, retire=True)
    if retired_ids:
        record_project_change(
            db, project, origin="system", operation_type="domain_scope_revalidated",
            affected_ids=retired_ids,
            summary="Revalidated unanswered decisions for supported product formats.",
        )
        expansion = expand_capability_requirements(
            db, project_id, affected_requirement_ids=set(retired_ids)
        )
        if expansion.changed_ids:
            record_project_change(
                db, project, origin="system", operation_type="requirements_reconciled",
                affected_ids=list(expansion.changed_ids),
                summary="Updated derived requirements after product scope revalidation.",
            )
    changed, ids = resolve_project_architecture(db, project)
    if changed:
        record_project_change(
            db, project, origin="system", operation_type="architecture_recalculated",
            affected_ids=ids, summary="Refreshed architecture from the current requirements.",
        )
    if retired_ids:
        draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
        if draft:
            requirements = db.scalars(select(Requirement).where(
                Requirement.project_id == project_id
            ).order_by(Requirement.created_at, Requirement.id)).all()
            _, current = _active_questionnaire(db, project_id)
            candidates = build_questions(
                AnalysisCandidate(), _canonical_data(requirements),
                blocker_counts=blocker_counts_by_requirement(project_graph(db, project_id)["blockers"]),
                question_templates=[item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates],
                limit=128,
            )
            selected = select_question_batch(candidates, current, limit=CLIENT_QUESTION_BATCH_SIZE)
            draft, draft_changed, question_ids = reconcile_questionnaire_draft(db, project, selected)
            if draft_changed:
                record_project_change(
                    db, project, origin="system", operation_type="questionnaire_draft_reconciled",
                    affected_ids=question_ids, summary="Updated questions after product scope revalidation.",
                )
                draft.project_revision = project.state_revision
    db.commit()
    return project_graph(db, project_id)


@app.get("/api/v1/projects/{project_id}/questionnaire-draft", response_model=QuestionnaireDraftRead)
def get_questionnaire_draft(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    draft, questions = _active_questionnaire(db, project_id)
    if draft is None:
        raise HTTPException(404, "Analyze a source before reviewing client questions.")
    return {
        "project_id": project_id,
        "project_revision": draft.project_revision,
        "revision": draft.revision,
        "questions": questions,
    }


@app.post(
    "/api/v1/projects/{project_id}/questionnaire-links",
    response_model=QuestionnaireShareRead,
    status_code=201,
)
def create_questionnaire_link(
    project_id: str,
    body: ShareCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Reuse the most recently submitted client language for subsequent links.
    previous_language = db.scalar(
        select(QuestionnaireAnswer.language_code)
        .join(QuestionnaireResponse, QuestionnaireAnswer.response_id == QuestionnaireResponse.id)
        .join(QuestionnaireShare, QuestionnaireResponse.share_id == QuestionnaireShare.id)
        .where(QuestionnaireShare.project_id == project_id)
        .order_by(QuestionnaireResponse.submitted_at.desc()).limit(1)
    )
    try:
        preferred_language = normalize_language_code(body.preferred_language or previous_language)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
    if not project or not draft:
        raise HTTPException(404, "Create a question draft before sharing a questionnaire.")
    from app.services.website_design_questions import (
        prepare_application_design_question,
        prepare_website_design_questions,
    )
    design_ids = prepare_website_design_questions(db, project, draft)
    design_ids.extend(prepare_application_design_question(db, project, draft))
    if design_ids:
        record_project_change(
            db, project, origin="system", operation_type="questionnaire_draft_reconciled",
            affected_ids=design_ids, summary="Prepared unresolved website design preferences for sharing.",
        )
        draft.project_revision = project.state_revision
    published_questions = db.scalars(
        select(ClarificationQuestion)
        .where(
            ClarificationQuestion.draft_id == draft.id,
            ClarificationQuestion.active.is_(True),
        )
        .order_by(ClarificationQuestion.position)
    ).all()
    if not published_questions:
        raise HTTPException(422, "There are no active questions to share.")
    from app.services.adaptive_questioning.written_check import visual_kind
    from app.services.question_consolidation import consolidate_questions
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    published_questions = sorted(published_questions, key=lambda q: (
        q.position, q.id
    ))
    ordered_questions = order_questions_by_priority([
        {"id": q.id, "priority": q.priority} for q in published_questions
    ])
    by_question_id = {q.id: q for q in published_questions}
    published_questions = [by_question_id[q["id"]] for q in ordered_questions]
    snapshot = consolidate_questions([{
        "id": q.id, "text": q.text, "question_type": q.question_type,
        "priority": q.priority,
        "options": q.options or [], "help_text": q.help_text,
        "internal_intent": q.internal_intent,
        "related_requirement_ids": q.related_requirement_ids or [],
    } for q in published_questions], requirements, projection=True)
    for q in snapshot:
        q["visual_kind"] = visual_kind(q, [r for r in requirements
                                          if r.id in q.get("associated_requirement_ids", [])])
    if not snapshot:
        raise HTTPException(422, "There are no unresolved questions to share.")
    for previous in db.scalars(
        select(QuestionnaireShare).where(
            QuestionnaireShare.project_id == project_id,
            QuestionnaireShare.revoked_at.is_(None),
        )
    ).all():
        previous.revoked_at = datetime.now(UTC)
    token = token_urlsafe(32)
    expires_at = datetime.now(UTC).replace(microsecond=0) + timedelta(days=body.expires_in_days)
    share = QuestionnaireShare(
        project_id=project_id,
        draft_id=draft.id,
        token_hash=_token_digest(token),
        questionnaire_revision=draft.revision,
        project_revision=project.state_revision + 1,
        question_snapshot=snapshot,
        initial_language=preferred_language,
        expires_at=expires_at,
        created_by=user.id,
    )
    db.add(share)
    db.flush()
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="questionnaire_link_created",
        affected_ids=[share.id],
        summary="Created a secure client questionnaire link.",
    )
    share.project_revision = project.state_revision
    db.commit()
    return QuestionnaireShareRead(
        id=share.id,
        url=f"{settings.frontend_url.rstrip('/')}/client/{token}",
        expires_at=share.expires_at,
    )


@app.delete("/api/v1/projects/{project_id}/questionnaire-links/{share_id}", status_code=204)
def revoke_questionnaire_link(
    project_id: str,
    share_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_membership(db, project_id, user, write=True)
    share = db.scalar(
        select(QuestionnaireShare).where(
            QuestionnaireShare.id == share_id,
            QuestionnaireShare.project_id == project_id,
        )
    )
    if not share:
        raise HTTPException(404, "Questionnaire link not found.")
    if not share.revoked_at:
        share.revoked_at = datetime.now(UTC)
        db.commit()


@app.get("/api/v1/public/questionnaires/{token}", response_model=PublicQuestionnaireRead)
def read_public_questionnaire(
    token: str,
    request: Request,
    language_code: str | None = None,
    db: Session = Depends(get_db),
):
    share, project, draft = _load_live_questionnaire_share(db, token)
    if db.scalar(
        select(QuestionnaireResponse.id).where(QuestionnaireResponse.share_id == share.id)
    ):
        raise HTTPException(410, "This questionnaire has already been submitted.")
    try:
        requested_language = normalize_language_code(language_code or share.initial_language)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    questions = deepcopy(share.question_snapshot or [])
    translation_status = "not_needed" if requested_language == "en" else "translated"
    question_translation_failures: set[int] = set()
    if requested_language != "en":
        translation_texts: list[str] = []
        translation_positions: list[tuple[int, str, int | None]] = []
        for question_index, question in enumerate(questions):
            translation_positions.append((question_index, "text", None))
            translation_texts.append(question["text"])
            if question.get("help_text"):
                translation_positions.append((question_index, "help_text", None))
                translation_texts.append(question["help_text"])
            for option_index, option in enumerate(question.get("options") or []):
                translation_positions.append((question_index, "option", option_index))
                translation_texts.append(option.get("label", ""))
        try:
            provider = configured_provider(settings)
            translated = translate_project_texts(
                db,
                project,
                translation_texts,
                "en",
                requested_language,
                provider,
                allow_partial=True,
                max_text_characters=settings.translation_max_text_characters,
            )
            for (question_index, field, option_index), text in zip(
                translation_positions, translated, strict=True
            ):
                if text is None:
                    question_translation_failures.add(question_index)
                    continue
                if field == "option":
                    questions[question_index]["options"][option_index]["label"] = text
                else:
                    questions[question_index][field] = text
            db.commit()
        except TranslationError:
            db.rollback()
            translation_status = "unavailable"
            questions = deepcopy(share.question_snapshot or [])
            question_translation_failures = set(range(len(questions)))
    if question_translation_failures and requested_language != "en":
        translation_status = (
            "unavailable" if len(question_translation_failures) == len(questions) else "partial"
        )
    for question_index, question in enumerate(questions):
        question["required"] = False
        question["translation_status"] = (
            "unavailable" if question_index in question_translation_failures else translation_status
        )
    return PublicQuestionnaireRead(
        project_name=project.name,
        introduction="Please answer the questions below. If you are unsure, choose the option that says so or leave a note.",
        questionnaire_revision=draft.revision,
        language_code=requested_language,
        translation_status=translation_status,
        questions=questions,
    )


@app.post("/api/v1/public/questionnaires/{token}/responses", response_model=QuestionnaireSubmitRead)
async def submit_public_questionnaire(
    token: str,
    body: QuestionnaireSubmit,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    digest = _token_digest(token)
    share = db.scalar(select(QuestionnaireShare).where(QuestionnaireShare.token_hash == digest))
    if not share:
        raise HTTPException(404, "This questionnaire link is invalid or expired.")
    if not idempotency_key or len(idempotency_key) > 120:
        raise HTTPException(400, "A valid Idempotency-Key header is required.")
    prior = db.scalar(
        select(QuestionnaireResponse).where(
            QuestionnaireResponse.share_id == share.id,
            QuestionnaireResponse.idempotency_key == idempotency_key,
        )
    )
    if prior:
        return QuestionnaireSubmitRead(
            submitted=True,
            response_id=prior.id,
            project_revision=prior.project_revision,
            updated_requirement_count=prior.updated_requirement_count,
        )
    if db.scalar(
        select(QuestionnaireResponse.id).where(QuestionnaireResponse.share_id == share.id)
    ):
        raise HTTPException(409, "A response has already been submitted for this questionnaire.")
    project = db.scalar(select(Project).where(Project.id == share.project_id).with_for_update())
    if not project:
        raise HTTPException(404, "This questionnaire is no longer available.")
    prior = db.scalar(
        select(QuestionnaireResponse).where(
            QuestionnaireResponse.share_id == share.id,
            QuestionnaireResponse.idempotency_key == idempotency_key,
        )
    )
    if prior:
        return QuestionnaireSubmitRead(
            submitted=True,
            response_id=prior.id,
            project_revision=prior.project_revision,
            updated_requirement_count=prior.updated_requirement_count,
        )
    share, project, draft = _load_live_questionnaire_share(db, token)
    share_id = share.id
    project_id = project.id
    expires_at = (
        share.expires_at.replace(tzinfo=UTC)
        if share.expires_at.tzinfo is None
        else share.expires_at
    )
    if expires_at <= datetime.now(UTC):
        raise HTTPException(410, "This questionnaire link is no longer active.")
    snapshot_ids = [item.get("id") for item in (share.question_snapshot or [])]
    active_questions = db.scalars(
        select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id,
            ClarificationQuestion.id.in_(snapshot_ids),
            ClarificationQuestion.active.is_(True),
        )
    ).all()
    question_map = {question.id: question for question in active_questions}
    try:
        language_code = normalize_language_code(body.language_code)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    translations_by_question: dict[str, dict] = {}
    translatable: list[tuple[str, str]] = []
    for answer in body.answers:
        question = question_map.get(answer.question_id)
        if not question:
            continue
        if question.options:
            if answer.note.strip():
                translatable.append((question.id, answer.note.strip()))
        elif isinstance(answer.value, str) and answer.value.strip():
            translatable.append((question.id, answer.value.strip()))
        elif answer.note.strip():
            translatable.append((question.id, answer.note.strip()))
    if language_code != "en" and translatable:
        try:
            provider = configured_provider(settings)
            translated = translate_project_texts(
                db,
                project,
                [text for _, text in translatable],
                language_code,
                "en",
                provider,
                allow_partial=True,
                max_text_characters=settings.translation_max_text_characters,
            )
            translations_by_question = {
                question_id: {
                    "text": text,
                    "status": "translated" if text is not None else "pending",
                    "model_version": provider.model_version,
                }
                for (question_id, _), text in zip(translatable, translated, strict=True)
            }
        except TranslationError as exc:
            logger.warning(
                "Questionnaire answer translation unavailable for project %s (%s)",
                project.id,
                type(exc).__name__,
            )
            translations_by_question = {
                question_id: {"status": "pending", "model_version": None}
                for question_id, _ in translatable
            }
    for answer in body.answers:
        translations_by_question.setdefault(answer.question_id, {"status": "not_needed"})
    # Do not hold the project row lock while waiting on Gemini. Reacquire it and
    # revalidate the share revision before applying the interpretation.
    db.commit()
    supplemental_answer_candidate, semantic_interpretations = (
        await _interpret_written_questionnaire_answers(
            db, project.id, body.answers, question_map, translations_by_question, body.language_code
        )
    )
    db.rollback()
    project = db.scalar(
        select(Project).where(Project.id == project_id).with_for_update()
    )
    if not project:
        raise HTTPException(404, "This questionnaire is no longer available.")
    share = db.get(QuestionnaireShare, share_id)
    if not share or share.project_id != project_id:
        raise HTTPException(404, "This questionnaire is no longer available.")
    prior = db.scalar(
        select(QuestionnaireResponse).where(
            QuestionnaireResponse.share_id == share.id,
            QuestionnaireResponse.idempotency_key == idempotency_key,
        )
    )
    if prior:
        return QuestionnaireSubmitRead(
            submitted=True,
            response_id=prior.id,
            project_revision=prior.project_revision,
            updated_requirement_count=prior.updated_requirement_count,
        )
    if db.scalar(
        select(QuestionnaireResponse.id).where(QuestionnaireResponse.share_id == share.id)
    ):
        raise HTTPException(409, "A response has already been submitted for this questionnaire.")
    share, project, draft = _load_live_questionnaire_share(db, token)
    snapshot_ids = [item.get("id") for item in (share.question_snapshot or [])]
    active_questions = db.scalars(
        select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id,
            ClarificationQuestion.id.in_(snapshot_ids),
            ClarificationQuestion.active.is_(True),
        )
    ).all()
    question_map = {question.id: question for question in active_questions}
    if any(answer.question_id not in question_map for answer in body.answers):
        raise HTTPException(409, "The questionnaire changed while your answers were being processed.")
    try:
        response, updated_count, questions_changed = apply_questionnaire_response(
            db,
            project,
            share,
            draft,
            question_map,
            body.answers,
            idempotency_key,
            body.client_name,
            language_code,
            translations_by_question,
            semantic_interpretations,
        )
    except ValueError as exc:
        db.rollback()
        status_code = 409 if "changed after it was shared" in str(exc) else 422
        raise HTTPException(status_code, str(exc)) from exc
    share.revoked_at = datetime.now(UTC)
    record_project_change(
        db,
        project,
        origin="client",
        operation_type="client_answers_reconciled",
        affected_ids=[response.id, *[answer.question_id for answer in response.answers]],
        summary="Received client clarification answers and updated linked requirements.",
    )
    answer_source_id = next(
        (answer.source_id for answer in response.answers if answer.source_id), None
    )
    answer_source = db.get(Source, answer_source_id) if answer_source_id else None
    answer_candidate_to_requirement = {
        requirement_identity(row.title): row.id
        for question in question_map.values()
        for requirement_id in (question.related_requirement_ids or [])
        if (row := db.get(Requirement, requirement_id)) is not None
    }
    new_answer_requirement_ids = set()
    if supplemental_answer_candidate and answer_source:
        target_identities = {
            requirement_identity(row.title)
            for requirement_id in answer_candidate_to_requirement.values()
            if (row := db.get(Requirement, requirement_id)) is not None
        }
        new_requirement_candidate = supplemental_answer_candidate.model_copy(
            update={
                "requirements": [
                    item for item in supplemental_answer_candidate.requirements
                    if requirement_identity(item.title) not in target_identities
                ]
            }
        )
        accepted_answer_requirements, answer_review = verify_requirements(
            new_requirement_candidate,
            answer_source.id,
            answer_source.original_text,
        )
        new_rows, new_candidate_map, reconciliation_review = reconcile_requirements(
            db, project, answer_source, accepted_answer_requirements
        )
        answer_candidate_to_requirement.update(new_candidate_map)
        new_answer_requirement_ids.update(new_candidate_map.values())
        for item in [*answer_review, *reconciliation_review]:
            logger.info(
                "Questionnaire answer candidate needs review for project %s: %s",
                project.id,
                item.get("title", "candidate"),
            )
        if new_rows and supplemental_answer_candidate.capabilities:
            semantic_capabilities, capability_review = verify_capability_candidates(
                supplemental_answer_candidate,
                answer_source.id,
                answer_source.original_text,
                answer_candidate_to_requirement,
            )
            graph_changed, graph_ids = resolve_project_architecture(
                db, project, semantic_capabilities=semantic_capabilities
            )
            if graph_changed:
                record_project_change(
                    db,
                    project,
                    origin="system",
                    operation_type="architecture_recalculated",
                    affected_ids=graph_ids,
                    summary="Updated architecture after interpreting new client answer details.",
                )
            for item in capability_review:
                logger.info(
                    "Questionnaire capability candidate needs review for project %s: %s",
                    project.id,
                    item.get("title", "candidate"),
                )
    if questions_changed:
        draft.project_revision = project.state_revision
    answered_requirement_ids = {
        requirement_id
        for answer in body.answers
        for requirement_id in (question_map[answer.question_id].related_requirement_ids or [])
    }
    answered_requirement_ids.update(new_answer_requirement_ids)
    from app.services.workflows import invalidate_linked_workflows
    resolved_ids = set(db.scalars(select(Requirement.id).where(
        Requirement.project_id == project.id, Requirement.id.in_(answered_requirement_ids),
        Requirement.status == "confirmed"
    )).all())
    workflow_changes = invalidate_linked_workflows(db, project, resolved_ids)
    if workflow_changes:
        record_project_change(db, project, origin="system", operation_type="workflow_updated",
            affected_ids=list(workflow_changes), summary="Flagged linked workflows for review after client answers.")
    workflow_ids = reconcile_workflow_decisions(db, project)
    answered_requirement_ids.update(workflow_ids)
    if workflow_ids:
        record_project_change(db, project, origin="system", operation_type="workflow_decisions_reconciled",
            affected_ids=list(workflow_ids), summary="Reconciled accepted workflow decisions after client answers.")
    expansion = expand_capability_requirements(
        db, project.id, affected_requirement_ids=answered_requirement_ids
    )
    if expansion.truncated:
        logger.warning("Capability expansion limit reached for project %s", project.id)
    graph_changed, graph_ids = resolve_project_architecture(db, project)
    semantic_decision_ids = _reconcile_semantic_capability_decisions(
        db, project, summary="Updated project-specific decisions after client answers."
    )
    if semantic_decision_ids:
        second_graph_changed, second_graph_ids = resolve_project_architecture(db, project)
        if second_graph_changed:
            graph_changed = True
            graph_ids = sorted(set(graph_ids) | set(second_graph_ids))
    if graph_changed:
        record_project_change(
            db,
            project,
            origin="system",
            operation_type="architecture_recalculated",
            affected_ids=graph_ids,
            summary="Recalculated project components and dependencies after client answers.",
        )
    requirements = db.scalars(
        select(Requirement)
        .where(Requirement.project_id == project.id)
        .order_by(Requirement.created_at, Requirement.id)
    ).all()
    _, stored_questions = _active_questionnaire(db, project.id)
    active_questions = _questions_for_open_requirements(stored_questions, requirements)
    questions_pruned = len(active_questions) != len(stored_questions)
    generated_questions = build_questions(
        supplemental_answer_candidate or AnalysisCandidate(),
        _canonical_data(requirements),
        answer_candidate_to_requirement,
        blocker_counts=blocker_counts_by_requirement(project_graph(db, project.id)["blockers"]),
        question_templates=[
            item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates
        ],
        limit=128,
    )
    attach_followup_questions(generated_questions, semantic_interpretations)
    latest_analysis = db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == project.id)
        .order_by(AnalysisRun.created_at.desc())
    )
    previous_backlog = (
        (latest_analysis.result or {}).get("question_backlog", [])
        if latest_analysis
        else []
    )
    if latest_analysis:
        recorded_versions = (latest_analysis.result or {}).get("registry_versions", {})
        if (
            recorded_versions.get("capabilities") != CAPABILITY_REGISTRY.registry_version
            or recorded_versions.get("question_templates")
            != QUESTION_TEMPLATE_REGISTRY.registry_version
        ):
            previous_backlog = []
    generated_questions = _merge_question_backlog(
        generated_questions, previous_backlog, requirements
    )
    next_questions = select_question_batch(
        generated_questions, active_questions, limit=CLIENT_QUESTION_BATCH_SIZE,
        preserve_existing=True,
    )
    if latest_analysis:
        latest_analysis.result = {
            **(latest_analysis.result or {}),
            "question_backlog": generated_questions,
        }
    if next_questions or questions_pruned:
        draft, draft_changed, draft_ids = reconcile_questionnaire_draft(
            db, project, next_questions
        )
        if draft_changed:
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="questionnaire_draft_reconciled",
                affected_ids=draft_ids,
                summary="Prepared the next focused client clarification questions.",
            )
            draft.project_revision = project.state_revision
    if questions_changed or next_questions or questions_pruned:
        draft = db.scalar(
            select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project.id)
        )
        if draft:
            draft.project_revision = project.state_revision
    db.commit()
    return QuestionnaireSubmitRead(
        submitted=True,
        response_id=response.id,
        project_revision=project.state_revision,
        updated_requirement_count=updated_count,
    )


@app.get(
    "/api/v1/projects/{project_id}/questionnaire-responses",
    response_model=list[QuestionnaireResponseRead],
)
def get_questionnaire_responses(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_membership(db, project_id, user)
    response_rows = db.scalars(
        select(QuestionnaireResponse)
        .join(QuestionnaireShare, QuestionnaireResponse.share_id == QuestionnaireShare.id)
        .where(QuestionnaireShare.project_id == project_id)
        .order_by(QuestionnaireResponse.submitted_at.desc())
    ).all()
    output = []
    dedup_changes = db.scalars(select(ProjectChange).where(
        ProjectChange.project_id == project_id,
        ProjectChange.operation_type == "response_questions_deduplicated",
    ).order_by(ProjectChange.revision)).all()
    dedup_reports = {}
    for change in dedup_changes:
        report = json.loads(change.summary)
        dedup_reports.setdefault(report["response_id"], []).extend(report["removed"])
    for response in response_rows:
        share = db.get(QuestionnaireShare, response.share_id)
        from app.services.questionnaire import repeated_answer_report, response_question_progress
        shared_questions = [
            {"id": item["id"], "text": item.get("text", "")}
            for item in (share.question_snapshot if share else []) if item.get("id")
        ]
        progress, lifecycle = response_question_progress(
            db, share.draft_id, shared_questions, response.answers
        ) if share else ({}, [])
        question_texts = {
            item.get("id"): item.get("text", "Question no longer available")
            for item in (share.question_snapshot if share else [])
        }
        output.append(
            QuestionnaireResponseRead(
                id=response.id,
                client_name=response.client_name,
                submitted_at=response.submitted_at,
                removed_repetitive_questions=dedup_reports.get(response.id, []),
                shared_questions=shared_questions,
                question_progress=progress,
                question_lifecycle=lifecycle,
                repeated_question_answers=repeated_answer_report(db, share.draft_id, response.id) if share else [],
                answers=[
                    {
                        "id": answer.id,
                        "question_id": answer.question_id,
                        "question_text": question_texts.get(
                            answer.question_id, "Question no longer available"
                        ),
                        "answer_value": answer.answer_value,
                        "answer_text": answer.answer_text,
                        "validation_result": answer.validation_result,
                        "language_code": answer.language_code,
                        "translated_text": answer.translated_text,
                        "corrected_translation": answer.corrected_translation,
                        "translation_status": answer.translation_status,
                        "translation_model": answer.translation_model,
                        "source_id": answer.source_id,
                    }
                    for answer in response.answers
                ],
            )
        )
    return output


@app.post("/api/v1/projects/{project_id}/questionnaire-responses/{response_id}/deduplicate")
def deduplicate_response_questions(
    project_id: str, response_id: str, user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.services.post_response_questions import answered_repeats, duplicate_questions

    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    response = db.scalar(select(QuestionnaireResponse).join(
        QuestionnaireShare, QuestionnaireResponse.share_id == QuestionnaireShare.id
    ).where(QuestionnaireResponse.id == response_id, QuestionnaireShare.project_id == project_id))
    if not project or not response:
        raise HTTPException(404, "Client response not found.")
    draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
    if not draft:
        return {"removed": []}
    questions = db.scalars(select(ClarificationQuestion).where(
        ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True)
    )).all()
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    pairs = duplicate_questions(questions, requirements)
    removed = []
    share = db.get(QuestionnaireShare, response.share_id)
    repeats = answered_repeats(questions, requirements, share.question_snapshot if share else [],
                               response.answers)
    repeated_ids = {question.id for question, _ in repeats}
    for question, prior in repeats:
        question.active = False
        removed.append({"id": question.id, "text": question.text, "kept_id": prior.id,
                        "kept_text": prior.text,
                        "reason": "Already answered in the loaded response. Review the answer if the decision remains open."})
    pairs = [(question, kept) for question, kept in pairs
             if question.id not in repeated_ids and kept.id not in repeated_ids]
    for question, kept in pairs:
        question.active = False
        removed.append({"id": question.id, "text": question.text, "kept_id": kept.id,
                        "kept_text": kept.text, "reason": "Same decision and answer format."})
    if removed:
        draft.revision += 1
        record_project_change(db, project, origin="system",
            operation_type="response_questions_deduplicated",
            affected_ids=[response_id, *[item["id"] for item in removed]],
            summary=json.dumps({"response_id": response_id, "removed": removed}))
        draft.project_revision = project.state_revision
        db.commit()
    return {"removed": removed}


@app.patch(
    "/api/v1/projects/{project_id}/questionnaire-answers/{answer_id}/translation",
    response_model=QuestionnaireResponseRead,
)
def correct_questionnaire_translation(
    project_id: str,
    answer_id: str,
    body: TranslationCorrection,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    answer = db.scalar(
        select(QuestionnaireAnswer)
        .join(QuestionnaireResponse, QuestionnaireAnswer.response_id == QuestionnaireResponse.id)
        .join(QuestionnaireShare, QuestionnaireResponse.share_id == QuestionnaireShare.id)
        .where(QuestionnaireAnswer.id == answer_id, QuestionnaireShare.project_id == project_id)
    )
    if not project or not answer:
        raise HTTPException(404, "Translated client answer not found.")
    if answer.language_code == "en":
        raise HTTPException(422, "English responses do not have a translation to correct.")
    corrected = body.translated_text.strip()
    if not corrected:
        raise HTTPException(422, "The corrected translation cannot be empty.")
    answer.corrected_translation = corrected
    answer.translation_status = "corrected"
    answer.translation_corrected_by = user.id
    answer.translation_corrected_at = datetime.now(UTC)
    response_id = answer.response_id
    question = db.get(ClarificationQuestion, answer.question_id)
    draft = db.get(QuestionnaireDraft, question.draft_id) if question else None
    # Keep the submitted question historical. Any unresolved decision receives
    # a new question through normal draft reconciliation.
    for requirement_id in db.scalars(
        select(ClarificationQuestion.related_requirement_ids).where(
            ClarificationQuestion.id == answer.question_id
        )
    ).all():
        for related_id in requirement_id or []:
            requirement = db.scalar(
                select(Requirement)
                .where(
                    Requirement.id == related_id,
                    Requirement.project_id == project_id,
                )
                .with_for_update()
            )
            if requirement:
                if requirement.status == "confirmed" and "status" not in (
                    requirement.manual_fields or []
                ):
                    requirement.status = "unclear"
                requirement.review_state = "required"
                requirement.uncertainty_reason = "A developer corrected the translated client answer; review this decision against the original response."
    if draft:
        rows = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
        generated = build_questions(
            AnalysisCandidate(), _canonical_data(rows), {},
            question_templates=[t.model_dump(mode="json") for t in QUESTION_TEMPLATE_REGISTRY.templates],
            blocker_counts=blocker_counts_by_requirement(project_graph(db, project_id)["blockers"]),
            limit=128,
        )
        _, previous = _active_questionnaire(db, project_id)
        previous = _questions_for_open_requirements(previous, rows)
        selected = select_question_batch(generated, previous, limit=CLIENT_QUESTION_BATCH_SIZE, preserve_existing=True)
        draft, _, _ = reconcile_questionnaire_draft(db, project, selected)
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="client_translation_corrected",
        affected_ids=[answer.id, answer.question_id],
        summary="Corrected the English translation of a client response; linked decisions need review.",
    )
    if draft:
        draft.project_revision = project.state_revision
    db.commit()
    return next(
        item for item in get_questionnaire_responses(project_id, user, db) if item.id == response_id
    )


@app.get("/api/v1/projects/{project_id}/readiness", response_model=ReadinessRead)
def get_project_readiness(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    return project_readiness(db, project)


@app.post(
    "/api/v1/projects/{project_id}/approval-links", response_model=ApprovalLinkRead, status_code=201
)
def create_approval_link(
    project_id: str,
    body: ShareCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    analysis = db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == project_id)
        .order_by(AnalysisRun.created_at.desc())
    )
    if not project or not analysis:
        raise HTTPException(404, "Analyze a source before requesting scope approval.")
    draft = db.scalar(select(BriefDraft).where(BriefDraft.project_id == project_id))
    if not draft:
        raise HTTPException(409, "Save the reviewed brief before requesting client approval.")
    for previous in db.scalars(
        select(ProjectApprovalLink).where(
            ProjectApprovalLink.project_id == project_id,
            ProjectApprovalLink.revoked_at.is_(None),
        )
    ).all():
        previous.revoked_at = datetime.now(UTC)
    token = token_urlsafe(32)
    expires_at = datetime.now(UTC).replace(microsecond=0) + timedelta(days=body.expires_in_days)
    link = ProjectApprovalLink(
        project_id=project_id,
        token_hash=_token_digest(token),
        project_revision=project.state_revision + 1,
        scope_revision=project.scope_revision,
        brief_draft_revision=draft.revision if draft else None,
        expires_at=expires_at,
        created_by=user.id,
    )
    db.add(link)
    db.flush()
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="approval_link_created",
        affected_ids=[link.id],
        summary="Created a client scope review link.",
    )
    link.project_revision = project.state_revision
    db.commit()
    return ApprovalLinkRead(
        id=link.id,
        url=f"{settings.frontend_url.rstrip('/')}/client/approval/{token}",
        expires_at=link.expires_at,
    )


@app.get("/api/v1/public/approvals/{token}", response_model=PublicApprovalRead)
def get_public_approval(token: str, db: Session = Depends(get_db)):
    link, project, draft = _load_live_approval_link(db, token)
    analysis = db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == project.id)
        .order_by(AnalysisRun.created_at.desc())
    )
    requirements = db.scalars(
        select(Requirement)
        .where(Requirement.project_id == project.id)
        .order_by(Requirement.created_at, Requirement.id)
    ).all()
    graph = project_graph(db, project.id)
    return PublicApprovalRead(
        project_name=project.name,
        project_revision=link.project_revision,
        brief_draft_revision=link.brief_draft_revision,
        overview=(analysis.result or {}).get("overview", "") if analysis else "",
        edited_text=draft.edited_text if draft else "",
        requirements=[
            {
                "id": row.id,
                "title": row.title,
                "description": row.description,
                "status": row.status,
                "disposition": row.disposition,
                "review_state": row.review_state,
                "evidence": [
                    {"quote": item.get("quote", "")}
                    for item in (row.evidence or [])
                    if item.get("verified") and item.get("quote")
                ],
            }
            for row in requirements
        ],
        deliverables=(analysis.result or {}).get("deliverables", []) if analysis else [],
        proposed_components=[
            {"label": node["label"], "description": node["description"], "status": node["status"]}
            for node in graph["nodes"]
            if node["type"] == "component"
        ],
        unresolved_decisions=[
            row.title
            for row in requirements
            if row.disposition != "excluded"
            and (row.status != "confirmed" or row.review_state != "clear")
        ],
    )


@app.post("/api/v1/public/approvals/{token}", status_code=201)
def submit_public_approval(
    token: str,
    body: PublicApprovalSubmit,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    if not idempotency_key or len(idempotency_key) > 120:
        raise HTTPException(400, "A valid Idempotency-Key header is required.")
    link = db.scalar(
        select(ProjectApprovalLink).where(ProjectApprovalLink.token_hash == _token_digest(token))
    )
    if not link:
        raise HTTPException(404, "This approval link is invalid or expired.")
    existing = db.scalar(select(ProjectApproval).where(ProjectApproval.link_id == link.id))
    if existing:
        if (
            existing.idempotency_key == idempotency_key
            and existing.decision == body.decision
            and existing.client_name == body.client_name.strip()
            and existing.comment == body.comment.strip()
        ):
            return {"recorded": True, "approval_id": existing.id, "decision": existing.decision}
        raise HTTPException(409, "A decision has already been recorded for this approval link.")
    link, project, _draft = _load_live_approval_link(db, token)
    project = db.scalar(select(Project).where(Project.id == project.id).with_for_update())
    existing = db.scalar(select(ProjectApproval).where(ProjectApproval.link_id == link.id))
    if existing:
        if (
            existing.idempotency_key == idempotency_key
            and existing.decision == body.decision
            and existing.comment == body.comment
        ):
            return {"recorded": True, "approval_id": existing.id, "decision": existing.decision}
        raise HTTPException(409, "A decision has already been recorded for this approval link.")
    # Revalidate after acquiring the project lock so stale links cannot approve a changed scope.
    link, project, _draft = _load_live_approval_link(db, token)
    approval = ProjectApproval(
        link_id=link.id,
        idempotency_key=idempotency_key,
        project_revision=link.project_revision,
        scope_revision=link.scope_revision,
        brief_draft_revision=link.brief_draft_revision,
        decision=body.decision,
        client_name=body.client_name.strip(),
        comment=body.comment.strip(),
    )
    db.add(approval)
    link.revoked_at = datetime.now(UTC)
    db.flush()
    record_project_change(
        db,
        project,
        origin="client",
        operation_type="client_scope_approved"
        if body.decision == "approved"
        else "client_scope_changes_requested",
        affected_ids=[approval.id, link.id],
        summary="Client recorded a scope approval decision."
        if body.decision == "approved"
        else "Client requested changes to the reviewed scope.",
    )
    db.commit()
    return {"recorded": True, "approval_id": approval.id, "decision": approval.decision}


@app.delete("/api/v1/projects/{project_id}/approval-links/{link_id}", status_code=204)
def revoke_approval_link(
    project_id: str,
    link_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_membership(db, project_id, user, write=True)
    link = db.scalar(
        select(ProjectApprovalLink).where(
            ProjectApprovalLink.id == link_id,
            ProjectApprovalLink.project_id == project_id,
        )
    )
    if not link:
        raise HTTPException(404, "Approval link not found.")
    if not link.revoked_at:
        link.revoked_at = datetime.now(UTC)
        db.commit()


@app.patch("/api/v1/questions/{question_id}", response_model=QuestionnaireDraftRead)
def update_question(
    question_id: str,
    body: QuestionUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    draft_id = db.scalar(
        select(ClarificationQuestion.draft_id).where(ClarificationQuestion.id == question_id)
    )
    draft = db.get(QuestionnaireDraft, draft_id) if draft_id else None
    if not draft:
        raise HTTPException(404, "Question not found.")
    require_project_membership(db, draft.project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == draft.project_id).with_for_update())
    row = db.scalar(
        select(ClarificationQuestion)
        .where(ClarificationQuestion.id == question_id)
        .with_for_update()
    )
    if not project or not row or not row.active:
        raise HTTPException(404, "Question not found.")
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        draft, questions = _active_questionnaire(db, project.id)
        return {
            "project_id": project.id,
            "project_revision": draft.project_revision,
            "revision": draft.revision,
            "questions": questions,
        }
    if "options" in updates:
        options = updates["options"] or []
        values = [item.get("value") for item in options if isinstance(item, dict)]
        if (
            len(values) != len(options)
            or any(not isinstance(value, str) or not value for value in values)
            or len(values) != len(set(values))
        ):
            raise HTTPException(422, "Question options need unique, non-empty canonical values.")
    target_type = updates.get("question_type", row.question_type)
    target_options = updates.get("options", row.options or [])
    if target_type in {"single_choice", "multiple_choice", "yes_no"} and len(target_options) < 2:
        raise HTTPException(422, "Choice questions need at least two answer options.")
    for field, value in updates.items():
        if field != "position":
            setattr(row, field, value)
    row.manually_reviewed = True
    row.manual_fields = sorted(set(row.manual_fields or []) | set(updates))
    if "position" in updates:
        active_rows = db.scalars(
            select(ClarificationQuestion)
            .where(
                ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True)
            )
            .order_by(ClarificationQuestion.position)
        ).all()
        ordered = [question for question in active_rows if question.id != row.id]
        ordered.insert(min(updates["position"], len(ordered)), row)
        for position, question in enumerate(ordered):
            if question.position != position:
                question.position = position
                question.manually_reviewed = True
                question.manual_fields = sorted(set(question.manual_fields or []) | {"position"})
    draft.revision += 1
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="question_updated",
        affected_ids=[row.id],
        summary="Edited a client clarification question.",
    )
    draft.project_revision = project.state_revision
    db.commit()
    draft, questions = _active_questionnaire(db, project.id)
    return {
        "project_id": project.id,
        "project_revision": draft.project_revision,
        "revision": draft.revision,
        "questions": questions,
    }


@app.patch("/api/v1/architecture/components/{component_id}", response_model=ProjectGraphRead)
def update_architecture_component(
    component_id: str,
    body: ArchitectureComponentUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project_id = db.scalar(
        select(ArchitectureComponent.project_id).where(ArchitectureComponent.id == component_id)
    )
    if not project_id:
        raise HTTPException(404, "Architecture component not found.")
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    component = db.scalar(
        select(ArchitectureComponent)
        .where(ArchitectureComponent.id == component_id)
        .with_for_update()
    )
    if not project or not component:
        raise HTTPException(404, "Architecture component not found.")
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return project_graph(db, project_id)
    issue_keys = updates.pop("acknowledge_issue_keys", [])
    for field, value in updates.items():
        setattr(component, field, value)
    if issue_keys:
        found: set[str] = set()
        issues = []
        for issue in component.review_issues or []:
            if issue.get("key") in issue_keys:
                issue = {**issue, "status": "acknowledged", "blocks_development": False}
                found.add(issue["key"])
            issues.append(issue)
        if found != set(issue_keys):
            db.rollback()
            raise HTTPException(404, "One or more architecture review issues no longer exist.")
        component.review_issues = issues
    component.manually_reviewed = True
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="architecture_component_reviewed",
        affected_ids=[component.id],
        summary=f"Reviewed the {component.label} architecture proposal.",
    )
    graph_changed, graph_ids = resolve_project_architecture(db, project)
    if graph_changed:
        record_project_change(
            db,
            project,
            origin="system",
            operation_type="architecture_recalculated",
            affected_ids=graph_ids,
            summary="Recalculated dependencies and readiness after component review.",
        )
    draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
    if draft:
        requirements = db.scalars(
            select(Requirement)
            .where(Requirement.project_id == project_id)
            .order_by(Requirement.created_at, Requirement.id)
        ).all()
        _, current_questions = _active_questionnaire(db, project_id)
        candidates = build_questions(
            AnalysisCandidate(),
            _canonical_data(requirements),
            blocker_counts=blocker_counts_by_requirement(project_graph(db, project_id)["blockers"]),
            question_templates=[
                item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
            limit=128,
        )
        selected_questions = select_question_batch(
            candidates, current_questions, limit=CLIENT_QUESTION_BATCH_SIZE
        )
        draft, changed, question_ids = reconcile_questionnaire_draft(
            db, project, selected_questions
        )
        if changed:
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="questionnaire_draft_reconciled",
                affected_ids=question_ids,
                summary="Updated clarification priorities after component review.",
            )
            draft.project_revision = project.state_revision
    db.commit()
    return project_graph(db, project_id)


@app.patch("/api/v1/capabilities/{capability_id}", response_model=ProjectGraphRead)
def update_project_capability(
    capability_id: str,
    body: ProjectCapabilityUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Review a project-specific capability and activate only its scoped decisions."""
    project_id = db.scalar(
        select(ProjectCapability.project_id).where(ProjectCapability.id == capability_id)
    )
    if not project_id:
        raise HTTPException(404, "Project capability not found.")
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    capability = db.scalar(
        select(ProjectCapability)
        .where(ProjectCapability.id == capability_id)
        .with_for_update()
    )
    if not project or not capability:
        raise HTTPException(404, "Project capability not found.")
    if not capability.active:
        raise HTTPException(409, "This capability is no longer active in the project.")

    capability.review_state = body.review_state
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="capability_reviewed",
        affected_ids=[capability.id],
        summary=f"Reviewed the {capability.label} capability proposal.",
    )
    _reconcile_semantic_capability_decisions(
        db, project, summary="Updated project-specific decisions after capability review."
    )
    graph_changed, graph_ids = resolve_project_architecture(db, project)
    if graph_changed:
        record_project_change(
            db,
            project,
            origin="system",
            operation_type="architecture_recalculated",
            affected_ids=graph_ids,
            summary="Recalculated the architecture after capability review.",
        )

    draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
    if draft:
        requirements = db.scalars(
            select(Requirement)
            .where(Requirement.project_id == project_id)
            .order_by(Requirement.created_at, Requirement.id)
        ).all()
        _, current_questions = _active_questionnaire(db, project_id)
        candidates = build_questions(
            AnalysisCandidate(),
            _canonical_data(requirements),
            blocker_counts=blocker_counts_by_requirement(project_graph(db, project_id)["blockers"]),
            question_templates=[
                item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
            limit=128,
        )
        selected_questions = select_question_batch(
            candidates, current_questions, limit=CLIENT_QUESTION_BATCH_SIZE
        )
        draft, changed, question_ids = reconcile_questionnaire_draft(
            db, project, selected_questions
        )
        if changed:
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="questionnaire_draft_reconciled",
                affected_ids=question_ids,
                summary="Updated clarification questions after capability review.",
            )
            draft.project_revision = project.state_revision
    db.commit()
    return project_graph(db, project_id)


@app.get("/api/v1/projects/{project_id}/sources", response_model=list[SourceRead])
def list_sources(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user)
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found.")
    return db.scalars(
        select(Source).where(Source.project_id == project_id).order_by(Source.created_at)
    ).all()


async def analyze_project(
    project_id: str,
    body: AnalysisRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    token = analysis_deadline.set(time.monotonic() + ANALYSIS_REQUEST_TIMEOUT_SECONDS)
    try:
        async with asyncio.timeout(ANALYSIS_REQUEST_TIMEOUT_SECONDS):
            return await _analyze_project(
                project_id=project_id, body=body, user=user, db=db
            )
    except TimeoutError as exc:
        raise HTTPException(504, ANALYSIS_TIMEOUT_DETAIL) from exc
    finally:
        analysis_deadline.reset(token)


@app.post("/api/v1/projects/{project_id}/analyses", response_model=AnalysisResponse)
async def analyze_project_route(
    project_id: str,
    body: AnalysisRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await analyze_project(project_id, body, user, db)


async def _analyze_project(
    project_id: str,
    body: AnalysisRequest,
    user: User,
    db: Session,
):
    require_project_membership(db, project_id, user, write=True)
    # Serialize source de-duplication for concurrent requests on the same project.
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found.")

    source_text, references = normalize_input(project_id, body, db)
    digest = sha256(source_text.encode("utf-8")).hexdigest()
    source = db.scalar(
        select(Source).where(Source.project_id == project_id, Source.content_hash == digest)
    )
    if source is None:
        source = Source(
            project_id=project_id,
            source_type="multimodal" if references else body.source_type,
            media_refs=references or None,
            original_text=source_text,
            content_hash=digest,
        )
        db.add(source)
        db.flush()
        record_project_change(
            db,
            project,
            origin="developer",
            operation_type="source_added",
            affected_ids=[source.id],
            summary="Added a reviewed media source." if references else "Added a text source to the project.",
        )
        db.commit()
        db.refresh(source)
    else:
        if references:
            previous = source.media_refs or []
            source.media_refs = previous + [item for item in references if item not in previous]
        db.commit()

    cache_key = make_cache_key(
        project_id,
        digest,
        settings.gemini_default_model,
        registry_version=(
            f"{DOMAIN_REGISTRY.registry_version}:{CAPABILITY_REGISTRY.registry_version}:"
            f"{COMPONENT_REGISTRY.registry_version}:{QUESTION_TEMPLATE_REGISTRY.registry_version}"
        ),
    )
    cached = db.scalar(
        select(AnalysisCache).where(
            AnalysisCache.project_id == project_id, AnalysisCache.cache_key == cache_key
        )
    )
    invalid_cache = False
    if cached:
        cached_candidate, _ = _cached_candidate(cached)
        if not _has_verified_analysis(cached_candidate, source.id, source_text):
            cached = None
            invalid_cache = True
    project_context = _semantic_project_context(db, project_id)
    context_fingerprint = sha256(
        json.dumps(project_context, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    base_candidate: AnalysisCandidate
    cache_refresh = invalid_cache
    if cached:
        candidate, envelope = _cached_candidate(cached)
        model_id = envelope.get("model_id", settings.gemini_default_model)
        base_candidate = AnalysisCandidate.model_validate(
            envelope.get("base_candidate", candidate.model_dump(mode="json"))
        )
        base_usage = envelope.get(
            "initial_usage",
            {
                "prompt_tokens": envelope.get("prompt_tokens") or 0,
                "output_tokens": envelope.get("output_tokens") or 0,
                "latency_ms": envelope.get("latency_ms") or 0,
            },
        )
        coverage_retried = False
        if envelope.get("coverage_status") == "failed":
            try:
                recovered = await recover_coverage(source_text, candidate_coverage(base_candidate))
            except (ProviderFailure, ProviderNotConfigured) as exc:
                logger.warning("Cached coverage retry failed error=%s", type(exc).__name__)
            else:
                base_candidate = base_candidate.model_copy(update={
                    "requirements": [*base_candidate.requirements, *recovered]})
                envelope = {**envelope, "coverage_status": "completed"}
                coverage_retried = True
        cached_gap_info = envelope.get("gap_investigation", {})
        context_sensitive = (
            int(cached_gap_info.get("target_count", 0)) >= 1
            and cached_gap_info.get("status") not in {"failed", "skipped_state_changed"}
        )
        if (
            coverage_retried or cached_gap_info.get("status") in {"failed", "skipped_state_changed"}
            or (envelope.get("context_fingerprint") != context_fingerprint and context_sensitive)
        ):
            candidate, gap_investigation, gap_input, gap_output, gap_latency = (
                await _run_targeted_gap_investigation(
                    source_text, base_candidate, project_context
                )
            )
            input_tokens = base_usage["prompt_tokens"] + gap_input
            output_tokens = base_usage["output_tokens"] + gap_output
            latency_ms = base_usage["latency_ms"] + gap_latency
            envelope = {
                **envelope,
                "candidate": candidate.model_dump(mode="json"),
                "base_candidate": base_candidate.model_dump(mode="json"),
                "initial_usage": base_usage,
                "prompt_tokens": input_tokens,
                "output_tokens": output_tokens,
                "latency_ms": latency_ms,
                "gap_investigation": gap_investigation,
                "context_fingerprint": context_fingerprint,
            }
            cache_refresh = coverage_retried or gap_investigation.get("status") == "completed"
        else:
            input_tokens = envelope.get("prompt_tokens") or 0
            output_tokens = envelope.get("output_tokens") or 0
            latency_ms = envelope.get("latency_ms", 0)
            gap_investigation = cached_gap_info or {
                "status": "not_recorded", "target_count": 0
            }
        cache_hit = True
    else:
        context_token = extraction_context.set(project_context)
        try:
            (
                candidate,
                model_id,
                input_tokens,
                output_tokens,
                latency_ms,
            ) = await analyze_with_gemini(source_text)
        except ProviderNotConfigured as exc:
            db.rollback()
            raise HTTPException(503, str(exc)) from exc
        except ProviderFailure as exc:
            db.rollback()
            logger.warning(
                "Gemini initial extraction failed category=%s status=%s finish=%s",
                exc.category, exc.provider_status, exc.finish_reason,
            )
            raise HTTPException(
                429 if exc.category == "quota_or_rate_limit" else (
                    504 if exc.category in {"timeout", "analysis_timeout"} else 502
                ),
                {"code": "external_ai_unavailable",
                 "message": "Google Gemini is temporarily unavailable."}
                if exc.category == "unavailable" and exc.provider_status and exc.provider_status >= 500
                else exc.public_detail or "Gemini could not complete this analysis. Try again shortly.",
            ) from exc
        finally:
            extraction_context.reset(context_token)
        if not _has_verified_analysis(candidate, source.id, source_text):
            db.rollback()
            raise HTTPException(
                502,
                "Gemini did not return any requirements with verifiable source evidence. "
                "Your source was preserved. Please retry the analysis.",
            )
        coverage_status = "completed"
        try:
            recovered = await recover_coverage(source_text, candidate_coverage(candidate))
        except (ProviderFailure, ProviderNotConfigured) as exc:
            logger.warning("Coverage recovery failed; preserving initial analysis error=%s category=%s",
                           type(exc).__name__, getattr(exc, "category", "not_configured"))
            recovered = []
            coverage_status = "failed"
        candidate = candidate.model_copy(update={"requirements": [*candidate.requirements, *recovered]})
        base_candidate = candidate
        initial_usage = {
            "prompt_tokens": input_tokens or 0,
            "output_tokens": output_tokens or 0,
            "latency_ms": latency_ms or 0,
        }
        candidate, gap_investigation, gap_input, gap_output, gap_latency = (
            await _run_targeted_gap_investigation(source_text, base_candidate, project_context)
        )
        input_tokens = initial_usage["prompt_tokens"] + gap_input
        output_tokens = initial_usage["output_tokens"] + gap_output
        latency_ms = initial_usage["latency_ms"] + gap_latency
        cache_hit = False
        envelope = {
            "candidate": candidate.model_dump(mode="json"),
            "base_candidate": base_candidate.model_dump(mode="json"),
            "initial_usage": initial_usage,
            "coverage_status": coverage_status,
            "model_id": model_id,
            "prompt_tokens": input_tokens,
            "output_tokens": output_tokens,
            "latency_ms": latency_ms,
            "gap_investigation": gap_investigation,
            "context_fingerprint": context_fingerprint,
        }

    if not _has_verified_analysis(candidate, source.id, source_text):
        db.rollback()
        raise HTTPException(
            502,
            "Gemini did not return any requirements with verifiable source evidence. "
            "Your source was preserved. Please retry the analysis.",
        )

    db.rollback()
    try:
        project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
        if project is None:
            raise HTTPException(404, "Project not found.")

        current_context = _semantic_project_context(db, project_id)
        current_context_fingerprint = sha256(
            json.dumps(current_context, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        if (
            current_context_fingerprint != context_fingerprint
            and gap_investigation.get("status") == "completed"
        ):
            candidate = base_candidate
            gap_investigation = {
                **gap_investigation,
                "status": "skipped_state_changed",
                "supplemental_count": 0,
            }
            input_tokens = envelope.get("initial_usage", {}).get("prompt_tokens", input_tokens)
            output_tokens = envelope.get("initial_usage", {}).get("output_tokens", output_tokens)
            latency_ms = envelope.get("initial_usage", {}).get("latency_ms", latency_ms)
            envelope = {
                **envelope,
                "candidate": candidate.model_dump(mode="json"),
                "gap_investigation": gap_investigation,
            }
            cache_refresh = True

        # A concurrent request may have populated the immutable cache while Gemini was running.
        concurrent_cache = db.scalar(
            select(AnalysisCache).where(
                AnalysisCache.project_id == project_id, AnalysisCache.cache_key == cache_key
            )
        )
        if concurrent_cache and not cache_refresh:
            cached_candidate, cached_envelope = _cached_candidate(concurrent_cache)
            candidate = cached_candidate
            envelope = cached_envelope
            model_id = envelope.get("model_id", model_id)
            input_tokens = envelope.get("prompt_tokens")
            output_tokens = envelope.get("output_tokens")
            latency_ms = envelope.get("latency_ms", latency_ms)
            cache_hit = True
        elif concurrent_cache:
            concurrent_cache.result = envelope
        else:
            db.add(AnalysisCache(project_id=project_id, cache_key=cache_key, result=envelope))

        prior_run = db.scalar(select(AnalysisRun.id).where(AnalysisRun.project_id == project_id).limit(1))
        before_assessment = assessment_snapshot(db, project) if prior_run else None
        prior_requirements = db.scalars(
            select(Requirement).where(Requirement.project_id == project_id)
        ).all()
        prior_signature = requirement_state_signature(prior_requirements)
        existing_requirement_details = {
            row.identity_key or requirement_identity(row.title): {
                "title": row.title,
                "category": row.category,
            }
            for row in prior_requirements
        }
        candidate = restore_source_quotations(candidate, source_text)
        # Cached analyses may contain unsupported "unclear" decisions from a
        # targeted investigation. Reconcile them as missing only when the
        # investigation links them to a source-backed activity and concern.
        candidate, _ = materialize_unresolved_assessments(
            candidate, candidate_gap_targets(candidate, source_text)
        )
        candidate = add_source_backed_responsibility_facts(candidate, source_text)
        candidate = contextualize_quality_questions(candidate, source_text)
        candidate_before_registry = candidate
        registry_result = augment_analysis_candidate(
            candidate, source_text, existing_requirement_details=existing_requirement_details
        )
        # Registry expansion can restate an already discovered decision with a
        # generic suffix (for example, "confirmation behavior" vs "confirmation
        # process"). Reconcile it against the pre-registry candidate before
        # persistence so one underlying choice does not become two client questions.
        candidate = merge_supplemental_candidate(
            candidate_before_registry, registry_result.candidate, source_text
        )
        candidate = candidate.model_copy(
            update={"project_type": registry_result.candidate.project_type}
        )
        candidate = contextualize_quality_questions(
            add_source_backed_responsibility_facts(
                assign_implementation_decision_owners(candidate, source_text), source_text
            ),
            source_text,
        )
        candidate = add_requirement_input_and_availability_questions(
            add_time_selection_confirmation_dependency(candidate, source_text),
            source_text,
        )
        candidate = apply_candidate_reviews(add_material_decision_questions(candidate, source_text))
        verified_goals, goal_review = verify_goal_candidates(candidate, source.id, source_text)
        goal_rows, goal_ids, changed_goal_ids = reconcile_project_goals(db, project, verified_goals)
        accepted, review_items = verify_requirements(
            candidate, source.id, source_text, goal_ids=goal_ids
        )
        review_items.extend(goal_review)
        review_items.extend(registry_result.review_items)
        if prior_run:
            # Recover older source coverage once per source and schema version.
            historical = db.scalars(select(Source).where(
                Source.project_id == project_id, Source.id != source.id,
                Source.source_type.notin_(["client_answer"])
            ).order_by(Source.created_at, Source.id)).all()
            for old_source in historical:
                marker = sha256(f"coverage:{SCHEMA_VERSION}:{old_source.id}".encode()).hexdigest()
                if db.scalar(select(AnalysisCache.id).where(
                    AnalysisCache.project_id == project_id, AnalysisCache.cache_key == marker
                )):
                    continue
                old_rows = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
                coverage = [{"title": r.title, "description": r.description,
                    "quotes": [e["quote"] for e in (r.evidence or [])
                        if e.get("source_id") == old_source.id and e.get("verified")]}
                    for r in old_rows]
                try:
                    recovered_old = await recover_coverage(old_source.original_text, coverage)
                except (ProviderFailure, ProviderNotConfigured) as exc:
                    logger.warning("Historical coverage failed source=%s error=%s",
                                   old_source.id, type(exc).__name__)
                    continue
                if recovered_old:
                    recovered_candidate = candidate.model_copy(update={"requirements": recovered_old})
                    recovered_rows, _ = verify_requirements(
                        recovered_candidate, old_source.id, old_source.original_text
                    )
                    old_matches = await match_decisions(old_rows, recovered_rows)
                    reconcile_reviewed_requirements(db, project, old_source, recovered_rows, old_matches)
                db.add(AnalysisCache(project_id=project_id, cache_key=marker,
                    result={"coverage_version": SCHEMA_VERSION, "source_id": old_source.id}))
                db.flush()
        existing_rows = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
        semantic_matches = await match_decisions(existing_rows, accepted) if prior_run else {}
        requirement_rows, candidate_to_requirement, match_review = reconcile_reviewed_requirements(
            db, project, source, accepted, semantic_matches
        )
        verified_workflows, workflow_review = verify_workflow_candidates(
            candidate, source.id, source_text, candidate_to_requirement, goal_ids
        )
        workflow_rows, changed_workflow_ids = reconcile_project_workflows(
            db, project, verified_workflows
        )
        component_candidates, component_review = verify_architecture_candidates(
            candidate, source.id, source_text, candidate_to_requirement,
            excluded_ids=frozenset(row.id for row in requirement_rows
                if row.disposition in {"excluded", "conflicting"}
                or (row.review_state == "required" and row.disposition == "uncertain")),
        )
        semantic_capabilities, capability_review = verify_capability_candidates(
            candidate, source.id, source_text, candidate_to_requirement
        )
        review_items.extend(match_review)
        review_items.extend(workflow_review)
        review_items.extend(component_review)
        review_items.extend(capability_review)
        if gap_investigation.get("status") in {"failed", "skipped_state_changed"}:
            review_items.append(
                {
                    "title": "Targeted discovery incomplete",
                    "reason": (
                        "The first-pass analysis was preserved, but a bounded follow-up "
                        "investigation did not produce a current result. Review applicable "
                        "gaps manually or rerun analysis."
                    ),
                }
            )
        db.flush()
        workflow_decision_ids = reconcile_workflow_decisions(db, project)
        expansion = expand_capability_requirements(
            db, project_id,
            complexity_assessments=gap_investigation.get("complexity_assessments", {}).get("states", {}),
        )
        requirement_rows = db.scalars(
            select(Requirement)
            .where(Requirement.project_id == project_id)
            .order_by(Requirement.created_at, Requirement.id)
        ).all()
        if expansion.truncated:
            review_items.append(
                {
                "title": "Requirement discovery limit",
                "reason": "The capability expansion safety limit was reached. Review the discovered requirements before proceeding.",
                }
            )
        current_requirements = db.scalars(
            select(Requirement).where(Requirement.project_id == project_id)
        ).all()
        if (
            requirement_state_signature(current_requirements) != prior_signature
            or changed_goal_ids
            or changed_workflow_ids
        ):
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="requirements_reconciled",
                affected_ids=sorted(
                    set(candidate_to_requirement.values())
                    | set(expansion.changed_ids)
                    | set(changed_goal_ids)
                    | set(changed_workflow_ids)
                    | set(workflow_decision_ids)
                ),
                summary=(
                    f"Reconciled {len(accepted)} requirement candidates and "
                    f"{len(verified_goals)} goals and {len(verified_workflows)} workflows from a source."
                ),
            )
        graph_changed, graph_ids = resolve_project_architecture(
            db,
            project,
            domain_key=candidate.project_type,
            domain_keys=registry_result.domain_keys,
            component_candidates=component_candidates,
            semantic_capabilities=semantic_capabilities,
        )
        if graph_changed:
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="architecture_recalculated",
                affected_ids=graph_ids,
                summary="Recalculated capabilities, proposed components, and dependencies.",
            )
        semantic_decision_ids = _reconcile_semantic_capability_decisions(
            db, project, summary="Added reviewable decisions from approved project capabilities."
        )
        if semantic_decision_ids:
            second_graph_changed, second_graph_ids = resolve_project_architecture(db, project)
            if second_graph_changed:
                record_project_change(
                    db,
                    project,
                    origin="system",
                    operation_type="architecture_recalculated",
                    affected_ids=second_graph_ids,
                    summary="Recalculated architecture after capability decision expansion.",
                )
            requirement_rows = db.scalars(
                select(Requirement)
                .where(Requirement.project_id == project_id)
                .order_by(Requirement.created_at, Requirement.id)
            ).all()
        canonical = _canonical_data(requirement_rows)
        blocker_counts = blocker_counts_by_requirement(project_graph(db, project_id)["blockers"])
        questions = build_questions(
            candidate,
            canonical,
            candidate_to_requirement,
            question_templates=[
                item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
            blocker_counts=blocker_counts,
            limit=128,
        )
        questions = contextualize_question_batch(candidate, questions, canonical, source_text)
        question_backlog = questions
        _, prior_questions = _active_questionnaire(db, project_id)
        questions = select_question_batch(
            questions, prior_questions, limit=CLIENT_QUESTION_BATCH_SIZE
        )
        questionnaire, questionnaire_changed, question_ids = reconcile_questionnaire_draft(
            db, project, questions
        )
        from app.services.website_design_questions import (
            prepare_application_design_question,
            prepare_website_design_questions,
        )
        design_ids = prepare_website_design_questions(db, project, questionnaire)
        design_ids.extend(prepare_application_design_question(db, project, questionnaire))
        if questionnaire_changed or design_ids:
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="questionnaire_draft_reconciled",
                affected_ids=sorted(set(question_ids) | set(design_ids)),
                summary="Prepared the current client clarification questions.",
            )
            questionnaire.project_revision = project.state_revision
        _, persisted_questions = _active_questionnaire(db, project_id)
        discovery_coverage = assess_project_coverage(db, project_id)
        analysis_result = {
            "overview": candidate.overview,
            "objective": candidate.objective,
            "project_type": candidate.project_type,
            "goals": [goal_read(row) for row in goal_rows],
            "workflows": [workflow_read(row) for row in workflow_rows],
            "domain_keys": list(registry_result.domain_keys),
            "domain_assessments": list(registry_result.domain_assessments),
            "project_revision": project.state_revision,
            "questionnaire_revision": questionnaire.revision,
            "registry_versions": {
                "domains": DOMAIN_REGISTRY.registry_version,
                "capabilities": CAPABILITY_REGISTRY.registry_version,
                "components": COMPONENT_REGISTRY.registry_version,
                "question_templates": QUESTION_TEMPLATE_REGISTRY.registry_version,
            },
            "capability_keys": list(registry_result.capability_keys),
            "deliverables": verified_deliverables(candidate, source_text),
            "questions": persisted_questions,
            "question_backlog": question_backlog,
            "review_items": review_items,
            "discovery_coverage": discovery_coverage,
            "gap_investigation": gap_investigation,
        }
        reevaluation = None
        if before_assessment is not None:
            db.flush()
            reevaluation = assessment_changes(before_assessment, assessment_snapshot(db, project))
            changed_ids = [item["id"] for item in reevaluation["requirements"]]
            reevaluation["change_impact"] = change_impact(db, project.id, changed_ids)
            analysis_result["reevaluation"] = reevaluation
        analysis = AnalysisRun(
            project_id=project_id,
            source_id=source.id,
            model_id=model_id,
            harness_version=HARNESS_VERSION,
            schema_version=SCHEMA_VERSION,
            result=analysis_result,
            prompt_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
        )
        db.add(analysis)
        db.flush()
        draft = db.scalar(select(BriefDraft).where(BriefDraft.project_id == project_id))
        db.commit()
    except (ProviderFailure, ProviderNotConfigured) as exc:
        db.rollback()
        raise HTTPException(502, "Decision comparison could not be completed. Please retry.") from exc
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Could not reconcile analysis for project %s", project_id)
        raise HTTPException(
            500, "The analysis was not applied. Existing project state was preserved."
        ) from exc

    return AnalysisResponse(
        reevaluation=reevaluation,
        project=project_read(project),
        source_id=source.id,
        cache_hit=cache_hit,
        model_id=model_id,
        gap_investigation=gap_investigation,
        brief=brief_from_result(
            analysis_result,
            requirement_rows,
            draft,
            project_revision=project.state_revision,
            questionnaire=persisted_questions,
            goals=goal_rows,
            workflows=workflow_rows,
            discovery_coverage=discovery_coverage,
        ),
    )


@app.get("/api/v1/projects/{project_id}/reevaluation")
def get_latest_reevaluation(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user)
    runs = db.scalars(select(AnalysisRun).where(
        AnalysisRun.project_id == project_id
    ).order_by(AnalysisRun.created_at.desc()))
    for run in runs:
        if "reevaluation" in (run.result or {}):
            return run.result["reevaluation"]
    return None


@app.post(
    "/api/v1/projects/{project_id}/sources/{source_id}/retry-discovery",
    response_model=AnalysisResponse,
)
async def retry_supplemental_discovery(
    project_id: str,
    source_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_membership(db, project_id, user, write=True)
    source = db.scalar(select(Source).where(Source.id == source_id, Source.project_id == project_id))
    if not source:
        raise HTTPException(404, "Source not found.")
    settings = get_settings()
    key = make_cache_key(
        project_id, source.content_hash, settings.gemini_default_model,
        registry_version=(
            f"{DOMAIN_REGISTRY.registry_version}:{CAPABILITY_REGISTRY.registry_version}:"
            f"{COMPONENT_REGISTRY.registry_version}:{QUESTION_TEMPLATE_REGISTRY.registry_version}"
        ),
    )
    cache = db.scalar(select(AnalysisCache).where(
        AnalysisCache.project_id == project_id, AnalysisCache.cache_key == key
    ))
    if not cache or "base_candidate" not in (cache.result or {}):
        raise HTTPException(409, "No current validated initial analysis is available.")
    if (cache.result or {}).get("gap_investigation", {}).get("status") not in {
        "failed", "skipped_state_changed"
    }:
        raise HTTPException(409, "Supplemental discovery does not need a retry.")
    return await analyze_project(
        project_id, AnalysisRequest(source_text=source.original_text, source_type=source.source_type),
        user, db,
    )


@app.get("/api/v1/projects/{project_id}/brief", response_model=BriefRead)
def get_brief(
    project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_project_membership(db, project_id, user)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    analysis = db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == project_id)
        .order_by(AnalysisRun.created_at.desc())
    )
    result = analysis.result if analysis else {}
    requirements = db.scalars(
        select(Requirement)
        .where(Requirement.project_id == project_id)
        .order_by(Requirement.created_at, Requirement.id)
    ).all()
    if analysis is None or not requirements:
        raise HTTPException(
            409,
            "This project has no completed analysis with requirements yet. "
            "Review the saved source and retry analysis.",
        )
    goals = db.scalars(
        select(ProjectGoal)
        .where(ProjectGoal.project_id == project_id)
        .order_by(ProjectGoal.goal_type, ProjectGoal.created_at, ProjectGoal.id)
    ).all()
    workflows = db.scalars(
        select(ProjectWorkflow)
        .where(ProjectWorkflow.project_id == project_id)
        .order_by(ProjectWorkflow.actor, ProjectWorkflow.goal, ProjectWorkflow.id)
    ).all()
    draft = db.scalar(select(BriefDraft).where(BriefDraft.project_id == project_id))
    question_draft, questionnaire = _active_questionnaire(db, project_id)
    return brief_from_result(
        result,
        requirements,
        draft,
        project_revision=project.state_revision,
        questionnaire=questionnaire if question_draft is not None else None,
        goals=goals,
        workflows=workflows,
        discovery_coverage=assess_project_coverage(db, project_id),
    )


@app.patch("/api/v1/projects/{project_id}/brief", response_model=BriefRead)
def update_brief(
    project_id: str,
    body: BriefUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found.")
    analysis = db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == project_id)
        .order_by(AnalysisRun.created_at.desc())
    )
    if not analysis:
        raise HTTPException(404, "Analyze a source before editing the brief.")
    draft = db.scalar(select(BriefDraft).where(BriefDraft.project_id == project_id))
    if draft:
        draft.edited_text = body.edited_text
        draft.revision += 1
    else:
        draft = BriefDraft(project_id=project_id, edited_text=body.edited_text, revision=1)
        db.add(draft)
    db.flush()
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="brief_draft_updated",
        affected_ids=[draft.id],
        summary="Updated the editable project brief.",
    )
    db.commit()
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    goals = db.scalars(select(ProjectGoal).where(ProjectGoal.project_id == project_id)).all()
    workflows = db.scalars(
        select(ProjectWorkflow)
        .where(ProjectWorkflow.project_id == project_id)
        .order_by(ProjectWorkflow.actor, ProjectWorkflow.goal, ProjectWorkflow.id)
    ).all()
    question_draft, questionnaire = _active_questionnaire(db, project_id)
    return brief_from_result(
        analysis.result,
        requirements,
        draft,
        project_revision=project.state_revision,
        questionnaire=questionnaire if question_draft is not None else None,
        goals=goals,
        workflows=workflows,
        discovery_coverage=assess_project_coverage(db, project_id),
    )


@app.patch("/api/v1/requirements/{requirement_id}")
def update_requirement(
    requirement_id: str,
    body: RequirementUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project_id = db.scalar(select(Requirement.project_id).where(Requirement.id == requirement_id))
    if not project_id:
        raise HTTPException(404, "Requirement not found.")
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    row = db.scalar(select(Requirement).where(Requirement.id == requirement_id).with_for_update())
    if not project or not row:
        raise HTTPException(404, "Requirement not found.")
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return requirement_read(row)
    if row.decision_owner in {"client", "joint"} and any(
        c.resolution_status == "open" and (c.review_details or {}).get("key") for c in row.conflicts
    ) and (updates.get("status") == "confirmed" or "canonical_value" in updates or "description" in updates):
        raise HTTPException(403, "Resolve this client-owned conflict through the client questionnaire.")
    if (
        updates.get("status") in {"confirmed", "unclear"}
        and not row.evidence_links
        and not row.evidence
    ):
        raise HTTPException(
            422, "Confirmed and unclear requirements need verified source evidence."
        )
    for field, value in updates.items():
        setattr(row, field, value.value if hasattr(value, "value") else value)
    from app.services.answer_validation import DEFERRED_REASON
    if row.uncertainty_reason == DEFERRED_REASON and {"status", "description"} & updates.keys():
        row.uncertainty_reason = None
    mark_manual_fields(row, set(updates))
    if "status" in updates and updates["status"] == "confirmed" and row.review_state == "required":
        row.review_state = "clear"
        if "disposition" not in updates:
            row.disposition = "included"
            mark_manual_fields(row, {"disposition"})
        for conflict in row.conflicts:
            if conflict.resolution_status == "open":
                conflict.resolution_status = "resolved"
    expansion = expand_capability_requirements(db, project_id)
    graph_changed, graph_ids = resolve_project_architecture(db, project)
    semantic_decision_ids = _reconcile_semantic_capability_decisions(
        db, project, summary="Updated project-specific decisions after requirement review."
    )
    if semantic_decision_ids:
        second_graph_changed, second_graph_ids = resolve_project_architecture(db, project)
        if second_graph_changed:
            graph_changed = True
            graph_ids = sorted(set(graph_ids) | set(second_graph_ids))
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="requirement_updated",
        affected_ids=sorted({row.id, *expansion.changed_ids}),
        summary="Updated a project requirement.",
    )
    question_draft = db.scalar(
        select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id)
    )
    retired_question_ids = []
    if question_draft and (row.status == "confirmed" or row.disposition == "excluded"):
        for question in question_draft.questions:
            if question.active and row.id in (question.related_requirement_ids or []):
                question.active = False
                retired_question_ids.append(question.id)
        if retired_question_ids:
            question_draft.revision += 1
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="question_closed",
                affected_ids=retired_question_ids,
                summary="Closed questions answered by a reviewed project requirement.",
            )
            question_draft.project_revision = project.state_revision
    if question_draft:
        _, stored_questions = _active_questionnaire(db, project_id)
        current_requirements = db.scalars(
            select(Requirement)
            .where(Requirement.project_id == project_id)
            .order_by(Requirement.created_at, Requirement.id)
        ).all()
        active_questions = _questions_for_open_requirements(stored_questions, current_requirements)
        questions_pruned = len(active_questions) != len(stored_questions)
        generated = build_questions(
            AnalysisCandidate(),
            _canonical_data(current_requirements),
            blocker_counts=blocker_counts_by_requirement(project_graph(db, project_id)["blockers"]),
            question_templates=[
                item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
            limit=128,
        )
        next_questions = select_question_batch(
            generated, active_questions, limit=CLIENT_QUESTION_BATCH_SIZE
        )
        if next_questions or questions_pruned:
            draft, draft_changed, question_ids = reconcile_questionnaire_draft(
                db, project, next_questions
            )
            if draft_changed:
                record_project_change(
                    db,
                    project,
                    origin="system",
                    operation_type="questionnaire_draft_reconciled",
                    affected_ids=question_ids,
                    summary="Updated clarification questions after a developer requirement review.",
                )
                draft.project_revision = project.state_revision
    if graph_changed:
        record_project_change(
            db,
            project,
            origin="system",
            operation_type="architecture_recalculated",
            affected_ids=graph_ids,
            summary="Recalculated capabilities, proposed components, and dependencies.",
        )
    db.commit()
    db.refresh(row)
    return requirement_read(row)


@app.patch("/api/v1/workflows/{workflow_id}")
def update_workflow(
    workflow_id: str,
    body: WorkflowUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project_id = db.scalar(
        select(ProjectWorkflow.project_id).where(ProjectWorkflow.id == workflow_id)
    )
    if not project_id:
        raise HTTPException(404, "Workflow not found.")
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    workflow = db.scalar(
        select(ProjectWorkflow)
        .where(
            ProjectWorkflow.id == workflow_id,
            ProjectWorkflow.project_id == project_id,
        )
        .with_for_update()
    )
    if not project or not workflow:
        raise HTTPException(404, "Workflow not found.")
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return workflow_read(workflow)
    for field, value in updates.items():
        if value is not None:
            setattr(workflow, field, value)
    workflow.manual_fields = sorted(set(workflow.manual_fields or []) | set(updates))
    workflow.origin = "manual"
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="workflow_updated",
        affected_ids=[workflow.id],
        summary="Reviewed or edited a project workflow.",
    )
    workflow_decision_ids = reconcile_workflow_decisions(db, project)
    if workflow_decision_ids:
        record_project_change(
            db,
            project,
            origin="system",
            operation_type="workflow_decisions_reconciled",
            affected_ids=list(workflow_decision_ids),
            summary="Reconciled missing decisions from developer-accepted workflow exceptions.",
        )
    expansion = expand_capability_requirements(db, project_id)
    if expansion.truncated:
        logger.warning(
            "Capability expansion limit reached for project %s after workflow review", project_id
        )
    graph_changed, graph_ids = resolve_project_architecture(db, project)
    semantic_decision_ids = _reconcile_semantic_capability_decisions(
        db, project, summary="Updated project-specific decisions after workflow review."
    )
    if semantic_decision_ids:
        second_graph_changed, second_graph_ids = resolve_project_architecture(db, project)
        if second_graph_changed:
            graph_changed = True
            graph_ids = sorted(set(graph_ids) | set(second_graph_ids))
    if graph_changed:
        record_project_change(
            db,
            project,
            origin="system",
            operation_type="architecture_recalculated",
            affected_ids=graph_ids,
            summary="Recalculated project architecture after workflow review.",
        )

    requirements = db.scalars(
        select(Requirement)
        .where(Requirement.project_id == project_id)
        .order_by(Requirement.created_at, Requirement.id)
    ).all()
    question_draft, stored_questions = _active_questionnaire(db, project_id)
    active_questions = _questions_for_open_requirements(stored_questions, requirements)
    questions_pruned = len(active_questions) != len(stored_questions)
    generated_questions = build_questions(
        AnalysisCandidate(),
        _canonical_data(requirements),
        blocker_counts=blocker_counts_by_requirement(project_graph(db, project_id)["blockers"]),
        question_templates=[
            item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates
        ],
        limit=128,
    )
    additional_questions = select_question_batch(
        generated_questions, active_questions, limit=CLIENT_QUESTION_BATCH_SIZE
    )
    if additional_questions or questions_pruned:
        question_draft, questionnaire_changed, question_ids = reconcile_questionnaire_draft(
            db, project, additional_questions
        )
        if questionnaire_changed:
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="questionnaire_draft_reconciled",
                affected_ids=question_ids,
                summary="Refreshed clarification questions after workflow review.",
            )
            question_draft.project_revision = project.state_revision
    db.commit()
    db.refresh(workflow)
    return workflow_read(workflow)

import logging
from hashlib import sha256

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.prompts import HARNESS_VERSION
from app.ai.provider import ProviderFailure, ProviderNotConfigured, analyze_with_gemini
from app.config import get_settings
from app.database import get_db
from app.engines import (
    SCHEMA_VERSION,
    build_questions,
    make_cache_key,
    question_read,
    requirement_identity,
    requirement_read,
    verified_deliverables,
    verify_requirements,
)
from app.models import (
    AnalysisCache,
    AnalysisRun,
    ArchitectureComponent,
    BriefDraft,
    ClarificationQuestion,
    Project,
    ProjectChange,
    ProjectRelationship,
    QuestionnaireDraft,
    Requirement,
    Source,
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
    ArchitectureComponentUpdate,
    BriefRead,
    BriefUpdate,
    ProjectChangeRead,
    ProjectCreate,
    ProjectGraphRead,
    ProjectRead,
    QuestionnaireDraftRead,
    QuestionUpdate,
    RequirementUpdate,
    SourceRead,
)
from app.services.architecture import project_graph, resolve_project_architecture
from app.services.project_state import record_project_change, requirement_state_signature
from app.services.questionnaire import draft_question_read, reconcile_questionnaire_draft
from app.services.reconciliation import mark_manual_fields, reconcile_requirements

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("briefready")
settings = get_settings()

app = FastAPI(title="BriefReady API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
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
) -> BriefRead:
    ordered_requirements = sorted(
        requirements, key=lambda row: (row.status != "confirmed", row.title.casefold())
    )
    output = [requirement_read(row) for row in ordered_requirements]
    questions = [
        question_read(q, requirements) for q in (
            questionnaire if questionnaire is not None else result.get("questions", [])
        )
    ]
    unresolved = sum(1 for r in output if r.status != "confirmed")
    return BriefRead(
        overview=result.get("overview", ""),
        objective=result.get("objective", ""),
        project_type=result.get("project_type", "general"),
        deliverables=result.get("deliverables", []),
        requirements=output,
        open_questions=questions,
        edited_text=draft.edited_text if draft else None,
        draft_revision=draft.revision if draft else None,
        review_items=result.get("review_items", []),
        project_revision=project_revision,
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


def _canonical_data(rows: list[Requirement]) -> list[dict]:
    data = []
    for row in rows:
        item = requirement_read(row).model_dump(mode="json")
        item["identity_key"] = row.identity_key
        item["importance"] = row.importance
        data.append(item)
    return data


def _active_questionnaire(db: Session, project_id: str) -> tuple[QuestionnaireDraft | None, list[dict]]:
    draft = db.scalar(select(QuestionnaireDraft).where(QuestionnaireDraft.project_id == project_id))
    if draft is None:
        return None, []
    rows = db.scalars(
        select(ClarificationQuestion)
        .where(ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True))
        .order_by(ClarificationQuestion.position)
    ).all()
    return draft, [draft_question_read(row) for row in rows]


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "environment": settings.app_env}


@app.post("/api/v1/projects", response_model=ProjectRead, status_code=201)
def create_project(body: ProjectCreate, db: Session = Depends(get_db)):
    project = Project(name=body.name.strip())
    db.add(project)
    db.flush()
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
def list_projects(db: Session = Depends(get_db)):
    return [
        project_read(project)
        for project in db.scalars(select(Project).order_by(Project.updated_at.desc())).all()
    ]


@app.get("/api/v1/projects/{project_id}/changes", response_model=list[ProjectChangeRead])
def list_project_changes(project_id: str, db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found.")
    return db.scalars(
        select(ProjectChange)
        .where(ProjectChange.project_id == project_id)
        .order_by(ProjectChange.revision)
    ).all()


@app.get("/api/v1/projects/{project_id}/architecture", response_model=ProjectGraphRead)
def get_project_architecture(project_id: str, db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found.")
    return project_graph(db, project_id)


@app.get("/api/v1/projects/{project_id}/questionnaire-draft", response_model=QuestionnaireDraftRead)
def get_questionnaire_draft(project_id: str, db: Session = Depends(get_db)):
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


@app.patch("/api/v1/questions/{question_id}", response_model=QuestionnaireDraftRead)
def update_question(question_id: str, body: QuestionUpdate, db: Session = Depends(get_db)):
    draft_id = db.scalar(
        select(ClarificationQuestion.draft_id).where(ClarificationQuestion.id == question_id)
    )
    draft = db.get(QuestionnaireDraft, draft_id) if draft_id else None
    if not draft:
        raise HTTPException(404, "Question not found.")
    project = db.scalar(select(Project).where(Project.id == draft.project_id).with_for_update())
    row = db.scalar(
        select(ClarificationQuestion).where(ClarificationQuestion.id == question_id).with_for_update()
    )
    if not project or not row or not row.active:
        raise HTTPException(404, "Question not found.")
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        draft, questions = _active_questionnaire(db, project.id)
        return {
            "project_id": project.id, "project_revision": draft.project_revision,
            "revision": draft.revision, "questions": questions,
        }
    if "options" in updates:
        options = updates["options"] or []
        values = [item.get("value") for item in options if isinstance(item, dict)]
        if len(values) != len(options) or any(not isinstance(value, str) or not value for value in values) or len(values) != len(set(values)):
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
            .where(ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True))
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
        db, project, origin="developer", operation_type="question_updated",
        affected_ids=[row.id], summary="Edited a client clarification question.",
    )
    draft.project_revision = project.state_revision
    db.commit()
    draft, questions = _active_questionnaire(db, project.id)
    return {
        "project_id": project.id, "project_revision": draft.project_revision,
        "revision": draft.revision, "questions": questions,
    }


@app.patch("/api/v1/architecture/components/{component_id}", response_model=ProjectGraphRead)
def update_architecture_component(
    component_id: str, body: ArchitectureComponentUpdate, db: Session = Depends(get_db)
):
    project_id = db.scalar(
        select(ArchitectureComponent.project_id).where(ArchitectureComponent.id == component_id)
    )
    if not project_id:
        raise HTTPException(404, "Architecture component not found.")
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
    for field, value in updates.items():
        setattr(component, field, value)
    component.manually_reviewed = True
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="architecture_component_reviewed",
        affected_ids=[component.id],
        summary=f"Reviewed the {component.label} architecture proposal.",
    )
    db.commit()
    return project_graph(db, project_id)


@app.get("/api/v1/projects/{project_id}/sources", response_model=list[SourceRead])
def list_sources(project_id: str, db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found.")
    return db.scalars(
        select(Source).where(Source.project_id == project_id).order_by(Source.created_at)
    ).all()


@app.post("/api/v1/projects/{project_id}/analyses", response_model=AnalysisResponse)
async def analyze_project(project_id: str, body: AnalysisRequest, db: Session = Depends(get_db)):
    # Serialize source de-duplication for concurrent requests on the same project.
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found.")

    source_text = body.source_text
    digest = sha256(source_text.encode("utf-8")).hexdigest()
    source = db.scalar(
        select(Source).where(Source.project_id == project_id, Source.content_hash == digest)
    )
    if source is None:
        source = Source(
            project_id=project_id,
            source_type=body.source_type,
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
            summary="Added a text source to the project.",
        )
        db.commit()
        db.refresh(source)
    else:
        db.commit()

    cache_key = make_cache_key(project_id, digest, settings.gemini_default_model)
    cached = db.scalar(
        select(AnalysisCache).where(
            AnalysisCache.project_id == project_id, AnalysisCache.cache_key == cache_key
        )
    )
    if cached:
        candidate, envelope = _cached_candidate(cached)
        model_id = envelope.get("model_id", settings.gemini_default_model)
        input_tokens = envelope.get("prompt_tokens")
        output_tokens = envelope.get("output_tokens")
        latency_ms = envelope.get("latency_ms", 0)
        cache_hit = True
    else:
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
            logger.warning("Gemini analysis failed for project %s (%s)", project_id, str(exc))
            raise HTTPException(
                502, "Gemini could not complete this analysis. Try again shortly."
            ) from exc
        cache_hit = False
        envelope = {
            "candidate": candidate.model_dump(mode="json"),
            "model_id": model_id,
            "prompt_tokens": input_tokens,
            "output_tokens": output_tokens,
            "latency_ms": latency_ms,
        }

    db.rollback()
    try:
        project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
        if project is None:
            raise HTTPException(404, "Project not found.")

        # A concurrent request may have populated the immutable cache while Gemini was running.
        concurrent_cache = db.scalar(
            select(AnalysisCache).where(
                AnalysisCache.project_id == project_id, AnalysisCache.cache_key == cache_key
            )
        )
        if concurrent_cache:
            cached_candidate, cached_envelope = _cached_candidate(concurrent_cache)
            candidate = cached_candidate
            envelope = cached_envelope
            model_id = envelope.get("model_id", model_id)
            input_tokens = envelope.get("prompt_tokens")
            output_tokens = envelope.get("output_tokens")
            latency_ms = envelope.get("latency_ms", latency_ms)
            cache_hit = True
        else:
            db.add(AnalysisCache(project_id=project_id, cache_key=cache_key, result=envelope))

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
        registry_result = augment_analysis_candidate(
            candidate, source_text, existing_requirement_details=existing_requirement_details
        )
        candidate = registry_result.candidate
        accepted, review_items = verify_requirements(candidate, source.id, source_text)
        review_items.extend(registry_result.review_items)
        requirement_rows, candidate_to_requirement, match_review = reconcile_requirements(
            db, project, source, accepted
        )
        review_items.extend(match_review)
        db.flush()
        current_requirements = db.scalars(
            select(Requirement).where(Requirement.project_id == project_id)
        ).all()
        if requirement_state_signature(current_requirements) != prior_signature:
            record_project_change(
                db,
                project,
                origin="system",
                operation_type="requirements_reconciled",
                affected_ids=list(candidate_to_requirement.values()),
                summary=f"Reconciled {len(accepted)} requirement candidates from a source.",
            )
        graph_changed, graph_ids = resolve_project_architecture(
            db, project, domain_key=candidate.project_type
        )
        if graph_changed:
            record_project_change(
                db, project, origin="system", operation_type="architecture_recalculated",
                affected_ids=graph_ids, summary="Recalculated capabilities, proposed components, and dependencies.",
            )
        canonical = _canonical_data(requirement_rows)
        blocker_counts: dict[str, int] = {}
        for requirement_id in db.scalars(
            select(ProjectRelationship.source_id).where(
                ProjectRelationship.project_id == project_id,
                ProjectRelationship.source_type == "requirement",
                ProjectRelationship.relationship_type == "blocks",
                ProjectRelationship.blocking.is_(True),
            )
        ).all():
            blocker_counts[requirement_id] = blocker_counts.get(requirement_id, 0) + 1
        questions = build_questions(
            candidate,
            canonical,
            candidate_to_requirement,
            question_templates=[item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates],
            blocker_counts=blocker_counts,
        )
        questionnaire, questionnaire_changed, question_ids = reconcile_questionnaire_draft(
            db, project, questions
        )
        if questionnaire_changed:
            record_project_change(
                db, project, origin="system", operation_type="questionnaire_draft_reconciled",
                affected_ids=question_ids, summary="Prepared the current client clarification questions.",
            )
            questionnaire.project_revision = project.state_revision
        _, persisted_questions = _active_questionnaire(db, project_id)
        analysis_result = {
            "overview": candidate.overview,
            "objective": candidate.objective,
            "project_type": candidate.project_type,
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
            "review_items": review_items,
        }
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
        project=project_read(project),
        source_id=source.id,
        cache_hit=cache_hit,
        model_id=model_id,
        brief=brief_from_result(
            analysis_result, requirement_rows, draft,
            project_revision=project.state_revision, questionnaire=persisted_questions,
        ),
    )


@app.get("/api/v1/projects/{project_id}/brief", response_model=BriefRead)
def get_brief(project_id: str, db: Session = Depends(get_db)):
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
    draft = db.scalar(select(BriefDraft).where(BriefDraft.project_id == project_id))
    _, questionnaire = _active_questionnaire(db, project_id)
    return brief_from_result(
        result, requirements, draft, project_revision=project.state_revision,
        questionnaire=questionnaire if questionnaire else None,
    )


@app.patch("/api/v1/projects/{project_id}/brief", response_model=BriefRead)
def update_brief(project_id: str, body: BriefUpdate, db: Session = Depends(get_db)):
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
    _, questionnaire = _active_questionnaire(db, project_id)
    return brief_from_result(
        analysis.result, requirements, draft, project_revision=project.state_revision,
        questionnaire=questionnaire if questionnaire else None,
    )


@app.patch("/api/v1/requirements/{requirement_id}")
def update_requirement(requirement_id: str, body: RequirementUpdate, db: Session = Depends(get_db)):
    project_id = db.scalar(select(Requirement.project_id).where(Requirement.id == requirement_id))
    if not project_id:
        raise HTTPException(404, "Requirement not found.")
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    row = db.scalar(select(Requirement).where(Requirement.id == requirement_id).with_for_update())
    if not project or not row:
        raise HTTPException(404, "Requirement not found.")
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return requirement_read(row)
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
    mark_manual_fields(row, set(updates))
    if "status" in updates and updates["status"] == "confirmed" and row.review_state == "required":
        row.review_state = "clear"
        if "disposition" not in updates:
            row.disposition = "included"
            mark_manual_fields(row, {"disposition"})
        for conflict in row.conflicts:
            if conflict.resolution_status == "open":
                conflict.resolution_status = "resolved"
    graph_changed, graph_ids = resolve_project_architecture(db, project)
    record_project_change(
        db,
        project,
        origin="developer",
        operation_type="requirement_updated",
        affected_ids=[row.id],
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
                db, project, origin="system", operation_type="question_closed",
                affected_ids=retired_question_ids,
                summary="Closed questions answered by a reviewed project requirement.",
            )
            question_draft.project_revision = project.state_revision
    if graph_changed:
        record_project_change(
            db, project, origin="system", operation_type="architecture_recalculated",
            affected_ids=graph_ids, summary="Recalculated capabilities, proposed components, and dependencies.",
        )
    db.commit()
    db.refresh(row)
    return requirement_read(row)

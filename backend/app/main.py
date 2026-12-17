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
    requirement_read,
    verified_deliverables,
    verify_requirements,
)
from app.models import (
    AnalysisCache,
    AnalysisRun,
    BriefDraft,
    Project,
    Requirement,
    Source,
)
from app.schemas import (
    AnalysisCandidate,
    AnalysisRequest,
    AnalysisResponse,
    BriefRead,
    BriefUpdate,
    ProjectCreate,
    ProjectRead,
    RequirementUpdate,
    SourceRead,
)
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
    return ProjectRead(id=project.id, name=project.name, created_at=project.created_at)


def brief_from_result(
    result: dict, requirements: list[Requirement], draft: BriefDraft | None = None
) -> BriefRead:
    output = [requirement_read(row) for row in requirements]
    questions = [question_read(q, requirements) for q in result.get("questions", [])]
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


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "environment": settings.app_env}


@app.post("/api/v1/projects", response_model=ProjectRead, status_code=201)
def create_project(body: ProjectCreate, db: Session = Depends(get_db)):
    project = Project(name=body.name.strip())
    db.add(project)
    db.commit()
    db.refresh(project)
    return project_read(project)


@app.get("/api/v1/projects", response_model=list[ProjectRead])
def list_projects(db: Session = Depends(get_db)):
    return [
        project_read(project)
        for project in db.scalars(select(Project).order_by(Project.updated_at.desc())).all()
    ]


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

        accepted, review_items = verify_requirements(candidate, source.id, source_text)
        requirement_rows, candidate_to_requirement, match_review = reconcile_requirements(
            db, project, source, accepted
        )
        review_items.extend(match_review)
        canonical = _canonical_data(requirement_rows)
        questions = build_questions(candidate, canonical, candidate_to_requirement)
        analysis_result = {
            "overview": candidate.overview,
            "objective": candidate.objective,
            "project_type": candidate.project_type,
            "deliverables": verified_deliverables(candidate, source_text),
            "questions": questions,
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
        brief=brief_from_result(analysis_result, requirement_rows, draft),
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
    return brief_from_result(result, requirements, draft)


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
    db.commit()
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    return brief_from_result(analysis.result, requirements, draft)


@app.patch("/api/v1/requirements/{requirement_id}")
def update_requirement(requirement_id: str, body: RequirementUpdate, db: Session = Depends(get_db)):
    row = db.scalar(select(Requirement).where(Requirement.id == requirement_id).with_for_update())
    if not row:
        raise HTTPException(404, "Requirement not found.")
    updates = body.model_dump(exclude_unset=True)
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
    db.commit()
    db.refresh(row)
    return requirement_read(row)

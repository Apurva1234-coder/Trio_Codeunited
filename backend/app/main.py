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
    verified_requirements,
)
from app.models import AnalysisCache, AnalysisRun, Project, Requirement, Source
from app.schemas import (
    AnalysisRequest,
    AnalysisResponse,
    BriefRead,
    BriefUpdate,
    ProjectCreate,
    ProjectRead,
    RequirementUpdate,
    SourceRead,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("briefready")
settings = get_settings()


app = FastAPI(title="BriefReady API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


def project_read(project: Project) -> ProjectRead:
    return ProjectRead(id=project.id, name=project.name, created_at=project.created_at)


def brief_from_result(result: dict, requirements: list[Requirement]) -> BriefRead:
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
        edited_text=result.get("edited_text"),
        completion_note=(
            "Open decisions are marked To be confirmed. No unsupported details have been added."
            if unresolved
            else "Requirements are based on verified source evidence."
        ),
    )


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
        project_read(p)
        for p in db.scalars(select(Project).order_by(Project.updated_at.desc())).all()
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
    project = db.get(Project, project_id)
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

    cache_key = make_cache_key(project_id, digest, settings.gemini_default_model)
    cached = db.scalar(
        select(AnalysisCache).where(
            AnalysisCache.project_id == project_id, AnalysisCache.cache_key == cache_key
        )
    )
    if cached:
        result = cached.result
        cache_hit = True
        model_id = settings.gemini_default_model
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
            logger.exception("Gemini analysis failed for project %s", project_id)
            db.rollback()
            raise HTTPException(
                502, "Gemini could not complete this analysis. Try again shortly."
            ) from exc

        requirements_data = verified_requirements(candidate, source.id, source_text)
        questions_data = build_questions(candidate, requirements_data)
        db.query(Requirement).filter(Requirement.project_id == project_id).delete(
            synchronize_session=False
        )
        requirement_rows = [
            Requirement(project_id=project_id, **item) for item in requirements_data
        ]
        db.add_all(requirement_rows)
        db.flush()
        requirement_ids_by_title = {row.title.casefold(): row.id for row in requirement_rows}
        for question in questions_data:
            question["related_requirement_ids"] = [
                requirement_ids_by_title[title.casefold()]
                for title in question.pop("related_titles", [])
                if title.casefold() in requirement_ids_by_title
            ]
        result = {
            "overview": candidate.overview,
            "objective": candidate.objective,
            "project_type": candidate.project_type,
            "deliverables": verified_deliverables(candidate, source_text),
            "questions": questions_data,
        }
        db.add(
            AnalysisRun(
                project_id=project_id,
                model_id=model_id,
                harness_version=HARNESS_VERSION,
                schema_version=SCHEMA_VERSION,
                result=result,
                prompt_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
            )
        )
        db.add(AnalysisCache(project_id=project_id, cache_key=cache_key, result=result))
        cache_hit = False

    db.commit()
    requirement_rows = db.scalars(
        select(Requirement)
        .where(Requirement.project_id == project_id)
        .order_by(Requirement.created_at)
    ).all()
    return AnalysisResponse(
        project=project_read(project),
        source_id=source.id,
        cache_hit=cache_hit,
        model_id=model_id,
        brief=brief_from_result(result, requirement_rows),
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
    cache = db.scalar(
        select(AnalysisCache)
        .where(AnalysisCache.project_id == project_id)
        .order_by(AnalysisCache.created_at.desc())
    )
    result = analysis.result if analysis else (cache.result if cache else {})
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    return brief_from_result(result, requirements)


@app.patch("/api/v1/projects/{project_id}/brief", response_model=BriefRead)
def update_brief(project_id: str, body: BriefUpdate, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    analysis = db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == project_id)
        .order_by(AnalysisRun.created_at.desc())
    )
    if not analysis:
        raise HTTPException(404, "Analyze a source before editing the brief.")
    analysis.result = {**analysis.result, "edited_text": body.edited_text}
    for cached in db.scalars(
        select(AnalysisCache).where(AnalysisCache.project_id == project_id)
    ).all():
        cached.result = {**cached.result, "edited_text": body.edited_text}
    db.commit()
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    return brief_from_result(analysis.result, requirements)


@app.patch("/api/v1/requirements/{requirement_id}")
def update_requirement(requirement_id: str, body: RequirementUpdate, db: Session = Depends(get_db)):
    row = db.get(Requirement, requirement_id)
    if not row:
        raise HTTPException(404, "Requirement not found.")
    updates = body.model_dump(exclude_unset=True)
    if updates.get("status") in {"confirmed", "unclear"} and not row.evidence:
        raise HTTPException(
            422, "Confirmed and unclear requirements need verified source evidence."
        )
    for field, value in updates.items():
        setattr(row, field, value.value if hasattr(value, "value") else value)
    row.origin = "manual"
    db.commit()
    db.refresh(row)
    return requirement_read(row)

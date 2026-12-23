"""Compare branch discovery with and without the new registry using fixed extraction."""

import json
from time import perf_counter
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.engines import build_questions
from app.models import Project, Requirement
from app.registries.service import (
    CAPABILITY_REGISTRY,
    QUESTION_TEMPLATE_REGISTRY,
    augment_analysis_candidate,
)
from app.schemas import AnalysisCandidate
from app.services.discovery import expand_capability_requirements

CASES = [
    ("furniture", "Customers can customize furniture and place an order.",
     "website", ["Product customization", "Checkout"]),
    ("restaurant", "A website lets customers order food online and reserve tables.",
     "website", ["Online ordering", "Appointment booking"]),
    ("hotel", "Customers use a website for room booking.",
     "website", ["Appointment booking"]),
    ("video", "People use a mobile app for video editing and upload files.",
     "mobile application", ["Video editing", "File uploads"]),
    ("offline", "The mobile app should work offline and save on the device.",
     "mobile application", ["Offline functionality", "On-device storage"]),
    ("saas", "A SaaS platform has recurring billing for subscribers.",
     "saas", ["Recurring billing"]),
    ("marketplace", "An online marketplace lets customers place an order for delivery.",
     "website", ["Checkout", "Shipping"]),
    ("portfolio", "A simple portfolio website displays examples of past work.",
     "website", ["Portfolio display"]),
]


def evaluate(source, project_type, activities, branches):
    candidate = AnalysisCandidate.model_validate({
        "project_type": project_type,
        "requirements": [
            {"title": title, "status": "confirmed", "evidence": [{"quote": source}]}
            for title in activities
        ],
    })
    started = perf_counter()
    domains = augment_analysis_candidate(candidate, source).domain_keys
    registry = CAPABILITY_REGISTRY if branches else CAPABILITY_REGISTRY.model_copy(
        update={"complexity_nodes": []}
    )
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db, patch("app.services.discovery.CAPABILITY_REGISTRY", registry):
        project = Project(name="Evaluation")
        db.add(project)
        db.flush()
        for title in activities:
            db.add(Requirement(
                project_id=project.id, identity_key=title.casefold(), title=title,
                description=title, category="general", status="confirmed",
                disposition="included", applicability="applicable", review_state="clear",
                origin="source", evidence=[{"quote": source}],
            ))
        db.flush()
        simulated = {node.key: "relevant_unresolved" for node in registry.complexity_nodes}
        expand_capability_requirements(db, project.id, complexity_assessments=simulated)
        rows = db.scalars(select(Requirement).where(Requirement.project_id == project.id)).all()
        canonical = [
            {"id": row.id, "identity_key": row.identity_key, "title": row.title,
             "status": row.status, "applicability": row.applicability,
             "disposition": row.disposition, "importance": row.importance,
             "decision_owner": row.decision_owner, "activation_reason": row.activation_reason}
            for row in rows
        ]
        questions = build_questions(
            AnalysisCandidate(), canonical,
            question_templates=[t.model_dump() for t in QUESTION_TEMPLATE_REGISTRY.templates],
        )
        texts = [q["text"] for q in questions]
    engine.dispose()
    return {
        "domains": list(domains), "questions": texts,
        "duplicate_count": len(texts) - len(set(texts)),
        "elapsed_ms": round((perf_counter() - started) * 1000, 1),
        "gemini_requests": 0,
    }


if __name__ == "__main__":
    results = {
        name: {"without_branches": evaluate(source, kind, activities, False),
               "with_branches": evaluate(source, kind, activities, True)}
        for name, source, kind, activities in CASES
    }
    print(json.dumps({
        "method": "Fixed synthetic extraction and simulated relevance approval. "
                  "This measures deterministic behavior only, without semantic quality scoring.",
        "cases": results,
    }, indent=2))

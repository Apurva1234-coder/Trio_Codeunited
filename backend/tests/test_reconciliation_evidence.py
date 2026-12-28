from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Project, Requirement, RequirementEvidence, Source
from app.services.decision_review import reconcile_reviewed_requirements
from app.services.reconciliation import _add_evidence


def test_repeated_evidence_is_tracked_before_flush():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as db:
        project = Project(name="Evidence regression")
        db.add(project)
        db.flush()
        source = Source(project_id=project.id, original_text="Orders are confirmed by email.",
                        content_hash="test")
        db.add(source)
        db.flush()
        row = Requirement(project_id=project.id, identity_key="order confirmation email",
                          title="Order confirmation email", description=source.original_text,
                          category="notifications", status="confirmed")
        db.add(row)
        db.flush()
        evidence = [{"source_id": source.id, "quote": source.original_text,
                     "start_offset": 0, "end_offset": len(source.original_text), "verified": True}]
        _add_evidence(db, row, evidence)
        _add_evidence(db, row, evidence)
        db.flush()
        assert db.scalar(select(func.count()).select_from(RequirementEvidence)) == 1
        assert row.evidence == evidence
    engine.dispose()


def test_conflicting_update_preserves_previous_and_records_incoming():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as db:
        project = Project(name="Conflict regression")
        db.add(project)
        db.flush()
        source = Source(project_id=project.id, original_text="Email notifications are excluded.",
                        content_hash="conflict")
        db.add(source)
        db.flush()
        original = Source(project_id=project.id, original_text="Email notifications are included.",
                          content_hash="original")
        db.add(original)
        db.flush()
        row = Requirement(project_id=project.id, identity_key="email notifications",
                          title="Email notifications", description=original.original_text,
                          category="notifications", status="confirmed", disposition="included")
        db.add(row)
        db.flush()
        _add_evidence(db, row, [{"source_id": original.id, "quote": original.original_text,
                                "start_offset": 0, "end_offset": len(original.original_text),
                                "verified": True}])
        incoming = [{"source_id": source.id, "quote": source.original_text, "start_offset": 0,
                     "end_offset": len(source.original_text), "verified": True}]
        candidate = {"identity_key": row.identity_key, "title": row.title,
                     "description": source.original_text, "category": row.category,
                     "disposition": "excluded", "evidence": incoming}
        reconcile_reviewed_requirements(db, project, source, [candidate])
        db.flush()
        assert row.description == "Email notifications are included."
        assert row.review_state == "required"
        assert row.conflicts[0].review_details["incoming_evidence"] == incoming
    engine.dispose()

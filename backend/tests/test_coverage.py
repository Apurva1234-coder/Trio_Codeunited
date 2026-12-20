from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Project, ProjectCapability, Requirement
from app.services.coverage import assess_project_coverage


def _database():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine


def test_applicable_capability_gaps_are_stable_and_trace_to_decisions():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Payment workflow")
        db.add(project)
        db.flush()
        capability = ProjectCapability(
            project_id=project.id,
            capability_key="online_payments",
            label="Online payments",
            description="Customers can pay online.",
            evidence=[],
            requirement_ids=[],
            provenance="ai_registry",
            review_state="approved",
            active=True,
        )
        db.add(capability)
        decision = Requirement(
            project_id=project.id,
            identity_key="payment failure handling",
            title="Payment failure handling",
            description="What happens when payment fails?",
            category="payments",
            status="missing",
            kind="decision",
            importance="high",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
        db.add(decision)
        db.flush()
        capability.requirement_ids = [decision.id]

        first = assess_project_coverage(db, project.id)
        again = assess_project_coverage(db, project.id)

        gap = next(
            item for item in first["gaps"] if item["dimension"] == "exceptions"
        )
        assert gap["state"] == "unexplored"
        assert gap["recommended_action"] == "ask_client"
        assert decision.id in gap["requirement_ids"]
        assert gap["id"] == next(
            item["id"] for item in again["gaps"] if item["dimension"] == "exceptions"
        )
        assert first["summary"]["open_gaps"] > 0
    engine.dispose()


def test_unreviewed_proposals_wait_for_developer_and_rejected_capability_is_inactive():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Capability review")
        db.add(project)
        db.flush()
        db.add_all([
            ProjectCapability(
                project_id=project.id,
                capability_key="image_generation",
                label="Image generation",
                description="Generate images.",
                evidence=[],
                requirement_ids=[],
                provenance="ai_inferred",
                review_state="required",
                active=True,
            ),
            ProjectCapability(
                project_id=project.id,
                capability_key="accounts",
                label="User accounts",
                description="Accounts.",
                evidence=[],
                requirement_ids=[],
                provenance="ai_registry",
                review_state="rejected",
                active=False,
            ),
        ])
        db.flush()

        result = assess_project_coverage(db, project.id)

        proposal_gaps = [
            gap for gap in result["gaps"] if gap["capability_key"] == "image_generation"
        ]
        rejected_records = [
            record
            for record in result["records"]
            if record["capability_key"] == "accounts"
        ]
        assert proposal_gaps
        assert all(gap["recommended_action"] == "review_capability" for gap in proposal_gaps)
        assert all(record["applicability"] == "not_applicable" for record in rejected_records)
        assert not any(gap["capability_key"] == "accounts" for gap in result["gaps"])
    engine.dispose()

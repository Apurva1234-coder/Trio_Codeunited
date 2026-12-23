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


def test_coverage_uses_decision_owner_instead_of_guessing_from_dimension():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Payment failure ownership")
        db.add(project)
        db.flush()
        decision = Requirement(
            project_id=project.id,
            identity_key="payment failure handling",
            title="Payment failure handling",
            description="How the payment service responds to provider errors.",
            category="payments",
            status="missing",
            kind="decision",
            importance="high",
            decision_owner="developer",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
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
        db.add_all([decision, capability])
        db.flush()
        capability.requirement_ids = [decision.id]

        result = assess_project_coverage(db, project.id)

        exception_gap = next(gap for gap in result["gaps"] if gap["dimension"] == "exceptions")
        assert exception_gap["owner"] == "developer"
        assert exception_gap["recommended_action"] == "developer_review"
    engine.dispose()


def test_excluded_and_conditional_decisions_do_not_become_current_scope_gaps():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Payment scope exclusions")
        db.add(project)
        db.flush()
        excluded = Requirement(
            project_id=project.id,
            identity_key="refund handling",
            title="Refund handling",
            description="How refunds work.",
            category="payments",
            status="missing",
            kind="decision",
            importance="medium",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="excluded",
            review_state="clear",
        )
        conditional = Requirement(
            project_id=project.id,
            identity_key="payment failure handling",
            title="Payment failure handling",
            description="What customers see if payment fails.",
            category="payments",
            status="missing",
            kind="decision",
            applicability="conditional",
            importance="high",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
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
        db.add_all([excluded, conditional, capability])
        db.flush()
        capability.requirement_ids = [excluded.id, conditional.id]

        result = assess_project_coverage(db, project.id)
        gaps = [gap for gap in result["gaps"] if gap["dimension"] in {"exceptions", "recovery"}]
        records = {
            record["dimension"]: record
            for record in result["records"]
            if record["dimension"] in {"exceptions", "recovery"}
        }

        assert not gaps
        assert records["exceptions"]["state"] == "conditional"
        assert records["recovery"]["state"] == "not_applicable"
        assert records["recovery"]["applicability"] == "not_applicable"
    engine.dispose()


def test_requirement_title_keywords_do_not_claim_dimension_coverage():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Keyword coverage guard")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="security",
            title="Security",
            description="The product should be secure.",
            category="security",
            status="confirmed",
            kind="requirement",
            importance="medium",
            decision_owner="developer",
            evidence=[{"quote": "the product should be secure"}],
            origin="client",
            disposition="included",
            review_state="clear",
        )
        capability = ProjectCapability(
            project_id=project.id,
            capability_key="notifications",
            label="Notifications",
            description="The app sends reminders.",
            evidence=[],
            requirement_ids=[],
            provenance="ai_registry",
            review_state="approved",
            active=True,
        )
        db.add_all([requirement, capability])
        db.flush()
        capability.requirement_ids = [requirement.id]

        result = assess_project_coverage(db, project.id)
        quality = next(
            item for item in result["records"] if item["dimension"] == "quality_expectations"
        )

        assert quality["state"] == "unexplored"
        assert requirement.id in quality["requirement_ids"]
    engine.dispose()

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.engines import build_questions
from app.models import Project, Requirement
from app.registries.schemas import ActivationCondition
from app.registries.service import QUESTION_TEMPLATE_REGISTRY
from app.schemas import AnalysisCandidate
from app.services.discovery import (
    _condition_value,
    expand_capability_requirements,
)
from app.services.readiness import project_readiness


def _database():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine


def _decision(db: Session, project: Project, value: str | None, status="confirmed") -> Requirement:
    row = Requirement(
        project_id=project.id,
        identity_key="payment method",
        title="Payment method",
        description="How customers pay.",
        category="payments",
        status=status,
        importance="high",
        decision_owner="client",
        evidence=[],
        canonical_value=value,
        origin="client",
        disposition="included",
        review_state="clear",
    )
    db.add(row)
    db.flush()
    return row


def _children(db: Session, project: Project) -> list[Requirement]:
    return [
        row for row in db.scalars(
            select(Requirement).where(Requirement.project_id == project.id)
        ).all()
        if "online_payments" in (row.parent_capability_keys or [])
    ]


def test_capability_activation_creates_stable_questions_and_deactivates_without_deletion():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Payment workflow test")
        db.add(project)
        db.flush()
        payment = _decision(db, project, "online")

        activated = expand_capability_requirements(db, project.id)
        children = _children(db, project)

        assert "online_payments" in activated.active_capabilities
        assert {row.identity_key for row in children} == {
            "accepted payment method",
            "payment failure handling",
            "refund handling",
        }
        assert all(row.applicability == "applicable" for row in children)
        assert all(row.origin == "rule_derived" for row in children)

        stable_ids = {row.identity_key: row.id for row in children}
        again = expand_capability_requirements(db, project.id)
        assert again.changed_ids == ()

        payment.canonical_value = "collection"
        expand_capability_requirements(db, project.id)
        db.flush()
        deactivated = _children(db, project)
        assert {row.identity_key: row.id for row in deactivated} == stable_ids
        assert all(row.applicability == "not_applicable" for row in deactivated)
    engine.dispose()


def test_unknown_activation_stays_conditional_and_does_not_claim_readiness():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Undecided payment test")
        db.add(project)
        db.flush()
        _decision(db, project, None, status="missing")

        result = expand_capability_requirements(db, project.id)
        children = _children(db, project)

        assert "online_payments" not in result.active_capabilities
        assert len(children) == 3
        assert all(row.applicability == "conditional" for row in children)
    engine.dispose()


def test_activation_operators_use_three_valued_results():
    row = Requirement(
        project_id="p",
        identity_key="payment method",
        title="Payment method",
        description="",
        category="payments",
        status="confirmed",
        importance="medium",
        decision_owner="client",
        evidence=[],
        canonical_value=["online", "collection"],
        origin="client",
        disposition="included",
        review_state="clear",
    )
    decisions = {"payment method": row}

    assert _condition_value(
        ActivationCondition(
            decision_identity="payment method", operator="contains", value="online"
        ),
        decisions,
    ) is True
    assert _condition_value(
        ActivationCondition(
            decision_identity="payment method", operator="all_of", value=["online", "collection"]
        ),
        decisions,
    ) is True
    assert _condition_value(
        ActivationCondition(decision_identity="unknown decision", operator="known"),
        decisions,
    ) is False


def test_explicit_capability_evidence_activates_only_its_own_reviewed_followups():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Description to image test")
        db.add(project)
        db.flush()
        quote = "describe a sticker and have the app create it"
        requirement = Requirement(
            project_id=project.id,
            identity_key="sticker generation",
            title="Sticker generation",
            description="Create stickers from a written description.",
            category="creative",
            status="confirmed",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": quote}],
            origin="ai",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()

        result = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "image_generation" in (row.parent_capability_keys or [])
        ]

        assert "image_generation" in result.active_capabilities
        assert {row.identity_key for row in children} == {
            "generated image style",
            "review generated image",
        }
        assert all(row.applicability == "applicable" for row in children)
        assert all(row.parent_requirement_ids == [requirement.id] for row in children)
    engine.dispose()


def test_manual_sticker_editing_activates_plain_language_followups_only_when_selected():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Manual sticker workflow test")
        db.add(project)
        db.flush()
        decision = Requirement(
            project_id=project.id,
            identity_key="image editing approach",
            title="Image editing approach",
            description="How people create stickers.",
            category="creative",
            status="missing",
            importance="high",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
        db.add(decision)
        db.flush()

        conditional = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "manual_image_editing" in (row.parent_capability_keys or [])
        ]
        assert "manual_image_editing" not in conditional.active_capabilities
        assert {row.identity_key for row in children} == {
            "sticker editing tool",
            "sticker saving behavior",
        }
        assert all(row.applicability == "conditional" for row in children)

        decision.status = "confirmed"
        decision.canonical_value = "manual_editing"
        decision.description = "People upload and manually edit images."
        applicable = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "manual_image_editing" in (row.parent_capability_keys or [])
        ]
        assert "manual_image_editing" in applicable.active_capabilities
        assert all(row.applicability == "applicable" for row in children)

        question_rows = [
            {
                "id": row.id,
                "title": row.title,
                "description": row.description,
                "category": row.category,
                "identity_key": row.identity_key,
                "status": row.status,
                "applicability": row.applicability,
                "importance": row.importance,
                "disposition": row.disposition,
            }
            for row in children
        ]
        questions = build_questions(
            AnalysisCandidate(),
            question_rows,
            question_templates=[
                item.model_dump(mode="json")
                for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
        )
        assert {question["text"] for question in questions} == {
            "What should people be able to change when they edit a sticker?",
            "After someone finishes a sticker, where should they be able to find it?",
        }
        assert next(q for q in questions if q["question_type"] == "multiple_choice")["options"]

        stable_ids = {row.identity_key: row.id for row in children}
        decision.canonical_value = "generated_from_description"
        expand_capability_requirements(db, project.id)
        inactive = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if row.identity_key in stable_ids
        ]
        assert {row.identity_key: row.id for row in inactive} == stable_ids
        assert all(row.applicability == "not_applicable" for row in inactive)
    engine.dispose()


def test_explicitly_excluded_capability_does_not_activate_generation_component_rules():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="No generation test")
        db.add(project)
        db.flush()
        db.add(Requirement(
            project_id=project.id,
            identity_key="sticker generation",
            title="Sticker generation",
            description="Do not generate stickers from a written description.",
            category="creative",
            status="confirmed",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": "do not generate stickers from a written description"}],
            origin="ai",
            disposition="excluded",
            review_state="clear",
        ))
        db.flush()

        result = expand_capability_requirements(db, project.id)
        derived = db.scalars(
            select(Requirement).where(Requirement.project_id == project.id)
        ).all()

        assert "image_generation" not in result.active_capabilities
        assert len(derived) == 1
    engine.dispose()


def test_conditional_decisions_do_not_become_questions_or_readiness_items():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Conditional readiness test")
        db.add(project)
        db.flush()
        _decision(db, project, None, status="missing")
        expand_capability_requirements(db, project.id)
        children = _children(db, project)
        question_rows = [
            {
                "id": row.id,
                "title": row.title,
                "description": row.description,
                "category": row.category,
                "identity_key": row.identity_key,
                "status": row.status,
                "applicability": row.applicability,
                "importance": row.importance,
                "disposition": row.disposition,
            }
            for row in children
        ]
        questions = build_questions(
            AnalysisCandidate(),
            question_rows,
            question_templates=[
                item.model_dump(mode="json")
                for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
        )
        readiness = project_readiness(db, project)

        assert questions == []
        assert readiness["requirement_completeness"] == 0.0
        assert readiness["development_ready"] is False
    engine.dispose()

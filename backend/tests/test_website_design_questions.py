from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    ClarificationQuestion,
    Project,
    ProjectMembership,
    QuestionnaireDraft,
    QuestionnaireShare,
    Requirement,
    Source,
    User,
)
from app.services.website_design_questions import (
    prepare_application_design_question,
    prepare_website_design_questions,
)


def setup_project(db, text):
    project = Project(name="Test")
    db.add(project)
    db.flush()
    db.add(Source(project_id=project.id, original_text=text, content_hash="test"))
    draft = QuestionnaireDraft(project_id=project.id, project_revision=0)
    db.add(draft)
    db.flush()
    return project, draft


def test_unspecified_design_preferences_are_added_once_without_removing_questions():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db, "Build a shopping website. We have not decided on design styles or colours.")
        assert prepare_website_design_questions(db, project, draft)
        questions = list(db.scalars(select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True))))
        assert len(questions) == 3
        assert not prepare_website_design_questions(db, project, draft)


def test_explicit_preferences_only_skip_the_specified_dimensions():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db,
            "Build a modern minimalist website. The colour palette should be blue and white. "
            "We have not decided on typography.")
        prepare_website_design_questions(db, project, draft)
        questions = list(db.scalars(select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True))))
        assert [q.text for q in questions] == ["What font style would you prefer for headings and body text?"]


def test_non_web_project_does_not_get_website_questions():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db, "Build a desktop accounting application.")
        assert not prepare_website_design_questions(db, project, draft)


def test_unspecified_non_website_digital_product_gets_one_visual_direction_question():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db,
            "I need a mobile app for pet groomers to manage customer bookings and visit notes.")
        added = prepare_application_design_question(db, project, draft)
        questions = list(db.scalars(select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True))))
        assert len(added) == 1
        assert len(questions) == 1
        assert questions[0].internal_intent == "brand direction"
        assert questions[0].question_type == "single_choice"
        assert {option["value"] for option in questions[0].options} == {
            "existing_materials", "new_identity", "simple_design", "undecided",
        }
        assert not prepare_application_design_question(db, project, draft)


def test_application_design_question_preserves_existing_project_questions():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db,
            "I need a system for a mobile pet-grooming service with home visits and scheduling.")
        for position in range(4):
            requirement = Requirement(
                project_id=project.id,
                identity_key=f"service decision {position}",
                title=f"Service decision {position}",
                description="Clarify unresolved service behavior.",
                kind="decision", status="missing", decision_owner="client",
            )
            db.add(requirement)
            db.flush()
            db.add(ClarificationQuestion(
                draft_id=draft.id, stable_key=f"service-{position}",
                text=f"How should service decision {position} work?",
                related_requirement_ids=[requirement.id], position=position,
            ))
        db.flush()
        assert prepare_application_design_question(db, project, draft)
        questions = list(db.scalars(select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True))))
        assert len(questions) == 5
        assert sum(question.internal_intent == "brand direction" for question in questions) == 1


def test_specific_frontend_details_suppress_generic_design_question():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db,
            "Build a modern mobile app using our blue logo and existing brand colours.")
        assert not prepare_application_design_question(db, project, draft)
        assert not prepare_website_design_questions(db, project, draft)


def test_explicit_no_preference_does_not_create_frontend_question():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db,
            "Build a mobile app. We have no visual preference; the designer can decide.")
        assert not prepare_application_design_question(db, project, draft)


def test_newly_supplied_frontend_details_deactivate_generated_question():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db, "I need a mobile app for managing service visits.")
        assert prepare_application_design_question(db, project, draft)
        question = db.scalar(select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id))
        assert question.active
        db.add(Source(project_id=project.id, original_text=
            "Use our existing logo and dark blue brand colours.", content_hash="new-details"))
        db.flush()
        assert prepare_application_design_question(db, project, draft) == [question.id]
        assert not question.active


def test_share_snapshot_keeps_existing_and_visual_questions():
    from app.main import ShareCreate, create_questionnaire_link
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project, draft = setup_project(db, "Build a portfolio website.")
        user = User(email="test@example.invalid", password_hash="unused")
        db.add(user)
        db.flush()
        db.add(ProjectMembership(project_id=project.id, user_id=user.id, role="owner"))
        requirement = Requirement(project_id=project.id, identity_key="content ownership",
            title="Content ownership", status="missing", decision_owner="client")
        db.add(requirement)
        db.flush()
        db.add(ClarificationQuestion(draft_id=draft.id, stable_key="content",
            text="Who owns the content?", related_requirement_ids=[requirement.id], position=0))
        db.commit()
        share = create_questionnaire_link(project.id, ShareCreate(), user, db)
        snapshot = db.get(QuestionnaireShare, share.id).question_snapshot
        assert len(snapshot) == 4
        assert {q.get("visual_kind") for q in snapshot} >= {"style", "palette", "typography"}
        assert any(q["text"] == "Who owns the content?" for q in snapshot)

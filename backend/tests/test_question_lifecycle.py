from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    ClarificationQuestion, Project, QuestionnaireAnswer, QuestionnaireResponse,
    QuestionnaireShare, Requirement, Source,
)
from app.services.questionnaire import (
    reconcile_questionnaire_draft, repeated_answer_report, response_question_progress,
)


def test_partial_answer_keeps_history_and_followup_is_idempotent():
    from datetime import UTC, datetime, timedelta

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Lifecycle")
        db.add(project)
        db.flush()
        requirement = Requirement(project_id=project.id, identity_key="payment method",
            title="Payment method", status="unclear", kind="decision",
            description="Online payments", uncertainty_reason="Individual methods are unspecified.")
        db.add(requirement)
        db.flush()
        question = {"text": "Which payment methods are supported?",
                    "related_requirement_ids": [requirement.id]}
        draft, _, _ = reconcile_questionnaire_draft(db, project, [question])
        original = db.scalar(select(ClarificationQuestion).where(ClarificationQuestion.draft_id == draft.id))
        share = QuestionnaireShare(project_id=project.id, draft_id=draft.id, token_hash="test", created_by="test-user",
            expires_at=datetime.now(UTC) + timedelta(days=1), project_revision=0,
            questionnaire_revision=0, question_snapshot=[{"id": original.id, "text": original.text}])
        source = Source(project_id=project.id, original_text="Online payments", content_hash="test")
        db.add_all([share, source])
        db.flush()
        response = QuestionnaireResponse(share_id=share.id, idempotency_key="test",
            project_revision=0, questionnaire_revision=0)
        db.add(response)
        db.flush()
        db.add(QuestionnaireAnswer(response_id=response.id, question_id=original.id,
            answer_text="Online payments", source_id=source.id))
        db.flush()
        followup = {**question, "follow_up_question": "Which online methods should be supported?"}
        reconcile_questionnaire_draft(db, project, [followup])
        active = db.scalars(select(ClarificationQuestion).where(
            ClarificationQuestion.draft_id == draft.id, ClarificationQuestion.active.is_(True))).all()
        assert len(active) == 1 and active[0].id != original.id
        assert original.text == question["text"] and not original.active
        assert active[0].text == followup["follow_up_question"]
        followup_id = active[0].id
        reconcile_questionnaire_draft(db, project, [followup])
        assert db.get(ClarificationQuestion, followup_id).active
        progress, states = response_question_progress(db, draft.id, share.question_snapshot, response.answers)
        assert progress["answered"] == 1 and progress["resolved"] == 0
        assert progress["follow_up"] == 1 and states[0]["state"] == "superseded"
        requirement.status = "confirmed"
        requirement.review_state = "clear"
        reconcile_questionnaire_draft(db, project, [followup])
        assert not db.get(ClarificationQuestion, followup_id).active
        progress, _ = response_question_progress(db, draft.id, share.question_snapshot, response.answers)
        assert progress["resolved"] == 1 and progress["follow_up"] == 0

        # A retry after an incomplete answer is not a duplicate.
        response.answers[0].validation_result = {"status": "incomplete"}
        second_share = QuestionnaireShare(project_id=project.id, draft_id=draft.id, token_hash="second",
            created_by="test-user", expires_at=datetime.now(UTC) + timedelta(days=1),
            project_revision=0, questionnaire_revision=0, question_snapshot=[])
        db.add(second_share)
        db.flush()
        second = QuestionnaireResponse(share_id=second_share.id, idempotency_key="second",
            project_revision=0, questionnaire_revision=0)
        db.add(second)
        db.flush()
        db.add(QuestionnaireAnswer(response_id=second.id, question_id=followup_id,
            answer_text="Online payments", source_id=source.id, validation_result={"status": "valid"}))
        db.flush()
        assert repeated_answer_report(db, draft.id, second.id) == []
        response.answers[0].validation_result = {"status": "valid"}
        assert len(repeated_answer_report(db, draft.id, second.id)) == 1

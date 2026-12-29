from types import SimpleNamespace

import pytest

from app.services.adaptive_questioning.written_check import visual_kind, visual_index, visual_presentation_kinds
from app.services.question_consolidation import consolidate_questions, linked_equivalent


def row(rid, title, identity, status="missing", evidence=None):
    return SimpleNamespace(id=rid, title=title, identity_key=identity, category="design",
        decision_owner="client", disposition="included", status=status, review_state="clear",
        evidence=evidence or [], description=title, parent_requirement_ids=[])


def question(qid, text, rid):
    return {"id": qid, "text": text, "related_requirement_ids": [rid], "options": []}


@pytest.mark.parametrize(("text", "kind"), [
    ("What font style do you prefer for headings and body text?", "typography"),
    ("Which typeface should headings use?", "typography"),
    ("What colour scheme should the portfolio use?", "palette"),
    ("How should your portfolio look and feel?", "style"),
    ("What colour indicates an error status?", None),
    ("What is the font size limit?", None),
])
def test_visual_classification(text, kind):
    assert visual_kind({"text": text}) == kind


def test_context_and_font_option_mapping():
    design = row("r", "Website visual style", "website_design_style")
    assert visual_kind({"text": "Which direction do you prefer?"}, [design]) == "style"
    assert visual_index("Elegant serif") == 12


def test_combined_design_presentation_does_not_change_primary_kind():
    q = {"text": "What website style, colours and typography do you prefer?"}
    assert visual_kind(q) == "typography"
    assert visual_presentation_kinds(q) == ["style", "palette", "typography"]


def test_font_style_does_not_request_website_previews():
    q = {"text": "What font style would you prefer for headings and body text?"}
    assert visual_presentation_kinds(q) == ["typography"]
    assert visual_presentation_kinds({"text": "What design style and font style do you prefer?"}) == [
        "style", "typography"
    ]


def test_unlinked_exact_duplicates_preserve_question_ids():
    questions = [{"id": qid, "text": "Which design style?", "related_requirement_ids": []}
                 for qid in ("a", "b")]
    result = consolidate_questions(questions, [], projection=True)
    assert len(result) == 1
    assert result[0]["associated_question_ids"] == ["a", "b"]


def test_consolidates_same_decision_and_preserves_links():
    rows = [row("a", "Payment preferences", "payment preferences"),
            row("b", "Payment preferences", "payment preferences")]
    questions = [question("q1", "How should customers pay?", "a"),
                 question("q2", "Which payment options are needed?", "b")]
    draft = consolidate_questions(questions, rows)
    assert len(draft) == 1
    assert set(draft[0]["related_requirement_ids"]) == {"a", "b"}
    projected = consolidate_questions(draft, rows, projection=True)
    assert len(projected) == 1
    assert len(projected[0]["related_requirement_ids"]) == 1
    assert set(projected[0]["associated_requirement_ids"]) == {"a", "b"}
    assert linked_equivalent(["a", "b"], {r.id: r for r in rows}, questions[0]["text"])


def test_confirmed_evidence_prevents_reasking_alias():
    rows = [row("a", "Payment preferences", "payment preferences"),
            row("b", "Payment preferences", "payment preferences", "confirmed",
                [{"verified": True, "quote": "Cash only"}])]
    assert consolidate_questions([question("q", "How should customers pay?", "a")],
                                 rows, projection=True) == []


def test_distinct_details_remain_separate():
    rows = [row("a", "Payment method", "payment method"), row("b", "Delivery radius", "delivery radius")]
    questions = [question("q1", "Please specify details", "a"),
                 question("q2", "Please specify details", "b")]
    assert len(consolidate_questions(questions, rows, projection=True)) == 2


def test_consolidated_answer_preserves_both_requirement_links():
    from datetime import UTC, datetime, timedelta
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.database import Base
    from app.models import ClarificationQuestion, Project, QuestionnaireShare, Requirement
    from app.schemas import QuestionnaireAnswerInput
    from app.services.public_questionnaire import apply_questionnaire_response
    from app.services.questionnaire import reconcile_questionnaire_draft

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Test")
        db.add(project)
        db.flush()
        rows = [Requirement(project_id=project.id, identity_key="payment method", title="Payment method",
                category="payments", kind="decision", status="missing", decision_owner="client",
                disposition="uncertain") for _ in range(2)]
        db.add_all(rows)
        db.flush()
        questions = [{"text": "How should customers pay?", "related_requirement_ids": [r.id],
                      "question_type": "single_choice", "options": [{"value": "cash", "label": "Cash"}]}
                     for r in rows]
        draft, _, _ = reconcile_questionnaire_draft(db, project, questions)
        q = db.scalar(select(ClarificationQuestion).where(ClarificationQuestion.draft_id == draft.id,
                                                          ClarificationQuestion.active.is_(True)))
        assert set(q.related_requirement_ids) == {r.id for r in rows}
        share = QuestionnaireShare(project_id=project.id, draft_id=draft.id, token_hash="test",
            created_by="test", expires_at=datetime.now(UTC) + timedelta(days=1),
            project_revision=0, questionnaire_revision=0, question_snapshot=[])
        db.add(share)
        db.flush()
        apply_questionnaire_response(db, project, share, draft, {q.id: q},
            [QuestionnaireAnswerInput(question_id=q.id, value="cash")], "test", "Client")
        assert all(r.status == "confirmed" and r.evidence for r in rows)
        assert not q.active

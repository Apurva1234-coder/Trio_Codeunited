from app.services.questionnaire import order_questions_by_priority, select_question_batch


def test_question_priority_order_is_stable_and_unknown_is_last():
    questions = [
        {"id": "none"},
        {"id": "medium", "priority": "medium"},
        {"id": "high-a", "priority": "high"},
        {"id": "low", "priority": "low"},
        {"id": "critical", "priority": "critical"},
        {"id": "high-b", "priority": "HIGH"},
    ]
    assert [q["id"] for q in order_questions_by_priority(questions)] == [
        "critical", "high-a", "high-b", "medium", "low", "none"
    ]


def test_binary_questions_offer_choices_and_open_questions_remain_written():
    from app.engines import build_questions
    from app.schemas import AnalysisCandidate

    candidate = AnalysisCandidate.model_validate({"questions": [
        {"text": "Can customers cancel an order?", "related_titles": ["Cancellation"]},
        {"text": "Who should update the menu?", "related_titles": ["Menu ownership"]},
    ]})
    rows = [
        {"id": "a", "identity_key": "cancellation", "title": "Cancellation",
         "status": "missing", "disposition": "included", "importance": "medium"},
        {"id": "b", "identity_key": "menu ownership", "title": "Menu ownership",
         "status": "missing", "disposition": "included", "importance": "medium"},
    ]
    questions = {q["related_requirement_ids"][0]: q for q in build_questions(candidate, rows)}
    assert questions["a"]["question_type"] == "yes_no"
    assert [o["value"] for o in questions["a"]["options"]] == ["yes", "no"]
    assert questions["b"]["question_type"] == "short_text"
    assert not questions["b"]["options"]


def test_draft_keeps_generated_conditional_questions():
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.database import Base
    from app.models import Project, Requirement, ClarificationQuestion
    from app.services.questionnaire import reconcile_questionnaire_draft

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Conditional draft")
        db.add(project)
        db.flush()
        requirement = Requirement(project_id=project.id, identity_key="delivery exception",
            title="Delivery exception", status="missing", kind="decision",
            applicability="conditional", decision_owner="client")
        db.add(requirement)
        db.flush()
        reconcile_questionnaire_draft(db, project, [{
            "text": "What happens if delivery fails?",
            "related_requirement_ids": [requirement.id],
        }])
        db.flush()
        assert db.scalar(select(ClarificationQuestion).where(
            ClarificationQuestion.active.is_(True))) is not None


def test_submission_preserves_unanswered_questions_before_newly_ranked_items():
    existing = [
        {"text": "Who can invite members?", "internal_intent": "Invitations",
         "related_requirement_ids": ["invites"]},
        {"text": "How long is data retained?", "internal_intent": "Retention",
         "related_requirement_ids": ["retention"]},
    ]
    generated = [
        {"text": "Which payment provider?", "internal_intent": "Payments",
         "related_requirement_ids": ["payments"]},
        {"text": "Who can invite new members?", "internal_intent": "New wording",
         "related_requirement_ids": ["invites"]},
    ]
    selected = select_question_batch(generated, existing, limit=2, preserve_existing=True)
    assert selected == existing
    assert select_question_batch(generated, existing, limit=2) == generated


def test_new_ranked_questions_replace_unreviewed_draft_items_but_keep_manual_edits():
    existing = [
        {
            "id": "manual-id",
            "text": "Please keep this developer-edited question.",
            "internal_intent": "manual client decision",
            "related_requirement_ids": ["manual-requirement"],
            "manually_reviewed": True,
        },
        {
            "id": "stale-id",
            "text": "A lower priority question from the previous draft.",
            "internal_intent": "old low priority decision",
            "related_requirement_ids": ["stale-requirement"],
            "manually_reviewed": False,
        },
    ]
    generated = [
        {
            "text": "Resolve the critical payment decision first.",
            "internal_intent": "critical payment decision",
            "related_requirement_ids": ["payment-requirement"],
            "priority": "critical",
        },
        {
            "text": "Clarify a lower impact detail.",
            "internal_intent": "minor presentation decision",
            "related_requirement_ids": ["presentation-requirement"],
            "priority": "low",
        },
    ]

    selected = select_question_batch(generated, existing, limit=2)

    assert [item["internal_intent"] for item in selected] == [
        "manual client decision",
        "critical payment decision",
    ]


def test_full_manual_batch_does_not_append_generated_questions():
    reviewed = [
        {
            "text": f"Reviewed decision {index}",
            "internal_intent": f"decision {index}",
            "related_requirement_ids": [f"requirement-{index}"],
            "manually_reviewed": True,
        }
        for index in range(5)
    ]
    generated = [
        {
            "text": "A newly discovered question",
            "internal_intent": "new decision",
            "related_requirement_ids": ["new-requirement"],
            "priority": "critical",
        }
    ]

    selected = select_question_batch(generated, reviewed, limit=5)

    assert selected == reviewed
    assert len(selected) == 5


def test_reviewed_questions_are_not_removed_when_existing_batch_exceeds_display_limit():
    reviewed = [
        {
            "text": f"Reviewed project decision {index}",
            "internal_intent": f"decision {index}",
            "related_requirement_ids": [f"requirement-{index}"],
            "manually_reviewed": True,
        }
        for index in range(14)
    ]

    selected = select_question_batch([], reviewed, limit=12)

    assert selected == reviewed


def test_nonpositive_question_batch_limit_returns_no_questions():
    generated = [{"text": "Do not select this", "internal_intent": "x"}]

    assert select_question_batch(generated, limit=0) == []


def test_refresh_preserves_contextual_wording_for_same_unresolved_decision():
    existing = [{
        'text': 'Who may invite a researcher into this study?',
        'why_it_matters': 'This determines who controls access to private study notes.',
        'internal_intent': 'Study invitation responsibility',
        'related_requirement_ids': ['invitation'],
        'priority': 'medium',
        'question_type': 'short_text',
    }]
    regenerated = [{
        'text': 'What should be included in invitation responsibility?',
        'internal_intent': 'invitation responsibility',
        'related_requirement_ids': ['invitation'],
        'priority': 'high',
    }]
    selected = select_question_batch(regenerated, existing)
    assert selected[0]['text'] == existing[0]['text']
    assert selected[0]['internal_intent'] == existing[0]['internal_intent']
    assert selected[0]['priority'] == 'high'


def test_distinct_cross_requirement_question_survives_shared_decision_overlap():
    generated = [
        {
            "text": "Should orders be confirmed automatically?",
            "internal_intent": "Order confirmation method",
            "related_requirement_ids": ["confirmation"],
            "priority": "high",
        },
        {
            "text": "Should the selected pickup date be held when the order request is submitted, or only after confirmation?",
            "internal_intent": "Pickup date reservation timing",
            "related_requirement_ids": ["confirmation", "pickup-date", "reservation-timing"],
            "priority": "high",
        },
    ]

    selected = select_question_batch(generated)

    assert len(selected) == 2
    assert "held when the order request" in selected[1]["text"]


def test_application_deadline_leaves_both_commercial_slots_available():
    generated = [
        {"related_requirement_ids": [key], "related_identity_keys": [key],
         "text": text, "internal_intent": text}
        for key, text in [
            ("submission deadline", "When is the application submission deadline?"),
            ("budget", "What can you spend?"),
            ("timeline", "When should we deliver?"),
        ]
    ]
    assert select_question_batch(generated, limit=1) == generated

from app.services.questionnaire import select_question_batch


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


def test_nonpositive_question_batch_limit_returns_no_questions():
    generated = [{"text": "Do not select this", "internal_intent": "x"}]

    assert select_question_batch(generated, limit=0) == []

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

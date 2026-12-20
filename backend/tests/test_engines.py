import pytest

from app.engines import (
    build_questions,
    infer_disposition,
    make_cache_key,
    verified_deliverables,
    verified_requirements,
)
from app.registries.service import QUESTION_TEMPLATE_REGISTRY
from app.schemas import AnalysisCandidate


def test_confirmed_requirement_keeps_exact_verified_source_span():
    source = "We need online payments at launch."
    candidate = AnalysisCandidate.model_validate(
        {
            "requirements": [
                {
                    "title": "Online payments",
                    "status": "confirmed",
                    "evidence": [{"quote": "online payments at launch"}],
                }
            ]
        }
    )

    result = verified_requirements(candidate, "source-1", source)

    assert result[0]["status"] == "confirmed"
    assert result[0]["evidence"] == [
        {
            "source_id": "source-1",
            "quote": "online payments at launch",
            "start_offset": 8,
            "end_offset": 33,
            "verified": True,
        }
    ]


def test_unverified_claim_is_never_saved_as_confirmed_or_unclear():
    candidate = AnalysisCandidate.model_validate(
        {
            "requirements": [
                {
                    "title": "Stripe integration",
                    "status": "confirmed",
                    "evidence": [{"quote": "Use Stripe for payments"}],
                }
            ]
        }
    )

    result = verified_requirements(candidate, "source-1", "I want online payments.")

    assert result == []


def test_missing_decision_is_retained_without_fabricated_evidence():
    candidate = AnalysisCandidate.model_validate(
        {"requirements": [{"title": "Launch date", "status": "missing", "evidence": []}]}
    )

    result = verified_requirements(candidate, "source-1", "Build a small website for my business.")

    assert result[0]["status"] == "missing"
    assert result[0]["evidence"] == []


def test_vague_quality_preference_is_unresolved_and_gets_a_specific_question():
    source = "The app should be easy to use."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Ease of Use",
            "status": "confirmed",
            "evidence": [{"quote": "easy to use"}],
        }]
    })

    requirements = verified_requirements(candidate, "source-1", source)
    questions = build_questions(
        candidate,
        requirements,
        question_templates=[item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates],
    )

    assert requirements[0]["status"] == "unclear"
    assert "acceptance criteria" in requirements[0]["uncertainty_reason"]
    assert questions[0]["text"] == "What should feel especially simple for people to do in the app?"


def test_question_links_only_to_unresolved_requirements():
    candidate = AnalysisCandidate.model_validate(
        {
            "requirements": [
                {
                    "title": "Product catalogue",
                    "status": "confirmed",
                    "evidence": [{"quote": "product catalogue"}],
                },
                {"title": "Launch timing", "status": "missing"},
            ],
            "questions": [
                {"text": "When should the project launch?", "related_titles": ["Launch timing"]},
                {"text": "What products are included?", "related_titles": ["Product catalogue"]},
            ],
        }
    )

    requirements = verified_requirements(candidate, "source-1", "Need a product catalogue.")
    questions = build_questions(candidate, requirements)

    assert [question["text"] for question in questions] == ["When should the project launch?"]
    assert questions[0]["related_identity_keys"] == ["launch timing"]


def test_question_generation_can_return_full_queue_for_followup_refill():
    requirements = [
        {
            "id": f"decision-{index}",
            "identity_key": f"decision {index}",
            "title": f"Decision {index}",
            "description": "",
            "category": "general",
            "status": "missing",
            "applicability": "applicable",
            "importance": "medium",
            "disposition": "included",
        }
        for index in range(8)
    ]
    questions = build_questions(AnalysisCandidate(), requirements, limit=128)
    assert len(questions) == 8
    assert len(build_questions(AnalysisCandidate(), requirements)) == 5


def test_project_specific_capability_decision_keeps_its_client_question_wording():
    requirements = [{
        "id": "decision-members",
        "identity_key": "semantic_capability_decision_members",
        "title": "Who can invite members?",
        "description": "Clarify who can invite members for the team_workspaces capability.",
        "category": "project_specific_decision",
        "status": "missing",
        "applicability": "applicable",
        "activation_reason": "semantic_capability:capability-1:who can invite members",
        "importance": "high",
        "decision_owner": "joint",
        "disposition": "included",
    }]
    questions = build_questions(AnalysisCandidate(), requirements)

    assert len(questions) == 1
    assert questions[0]["text"] == "Who can invite members?"


def test_model_question_options_get_stable_values_from_labels():
    candidate = AnalysisCandidate.model_validate({
        "questions": [{
            "text": "Which mobile platforms should the app support?",
            "related_titles": ["Supported mobile platforms"],
            "question_type": "multiple_choice",
            "options": [
                {"label": "iOS only"},
                {"label": "Android only"},
                {"label": "Both iOS and Android"},
            ],
        }],
    })

    assert [option["value"] for option in candidate.questions[0].options] == [
        "ios_only", "android_only", "both_ios_and_android"
    ]


def test_duplicate_model_question_option_values_are_rejected():
    with pytest.raises(ValueError, match="must be unique"):
        AnalysisCandidate.model_validate({
            "questions": [{
                "text": "Choose a platform.",
                "options": [{"label": "Web"}, {"label": "Web!"}],
            }],
        })


def test_cache_key_is_version_and_project_scoped():
    baseline = make_cache_key("project-a", "hash", "model-a")

    assert baseline != make_cache_key("project-b", "hash", "model-a")
    assert baseline != make_cache_key("project-a", "other-hash", "model-a")
    assert baseline != make_cache_key("project-a", "hash", "model-b")
    assert baseline != make_cache_key("project-a", "hash", "model-a", "capabilities-2")


def test_deliverables_require_an_exact_source_quote():
    candidate = AnalysisCandidate.model_validate(
        {
            "deliverables": [
                {"title": "Online store", "evidence": [{"quote": "online store"}]},
                {"title": "Stripe checkout", "evidence": [{"quote": "Stripe checkout"}]},
            ]
        }
    )

    assert verified_deliverables(candidate, "I need an online store for my business.") == [
        "Online store"
    ]


def test_negation_uncertainty_and_same_source_conflicts_are_not_positive_confirmations():
    assert (
        infer_disposition("Online payments", "We do not want online payments.", "included")[0]
        == "excluded"
    )
    assert (
        infer_disposition("Subscriptions", "We are unsure about subscriptions.", "included")[0]
        == "uncertain"
    )
    disposition, reason = infer_disposition(
        "Subscriptions", "We need subscriptions, but we do not want subscriptions.", "included"
    )
    assert disposition == "conflicting"
    assert reason

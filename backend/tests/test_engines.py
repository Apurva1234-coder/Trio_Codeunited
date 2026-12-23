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

    alternate_title = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Usability Standard",
            "description": "The app should be easy to use.",
            "status": "confirmed",
            "evidence": [{"quote": "easy to use"}],
        }]
    })
    alternate_requirements = verified_requirements(alternate_title, "source-1", source)
    alternate_questions = build_questions(
        alternate_title,
        alternate_requirements,
        question_templates=[
            item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates
        ],
    )
    assert alternate_questions[0]["text"] == questions[0]["text"]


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
    assert questions == []
    assert build_questions(AnalysisCandidate(), requirements) == []


def test_question_generation_default_keeps_more_than_five_distinct_decisions():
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
        for index in range(20)
    ]
    candidate = AnalysisCandidate.model_validate({
        "questions": [
            {"text": f"How should decision {index} work?", "related_titles": [f"Decision {index}"]}
            for index in range(20)
        ]
    })

    questions = build_questions(candidate, requirements)

    assert len(questions) == 20
    assert len({question["related_requirement_ids"][0] for question in questions}) == 20


def test_registry_options_do_not_replace_contextual_model_question():
    candidate = AnalysisCandidate.model_validate({
        "questions": [{
            "text": "When two bands request the same rehearsal room, who decides which band gets it?",
            "why_it_matters": "This determines how the studio handles a real scheduling conflict.",
            "related_titles": ["Rehearsal room conflict"],
            "question_type": "short_text",
        }]
    })
    requirements = [{
        "id": "room-conflict",
        "identity_key": "rehearsal room conflict",
        "title": "Rehearsal room conflict",
        "description": "",
        "category": "booking",
        "status": "missing",
        "applicability": "applicable",
        "importance": "high",
        "disposition": "included",
    }]

    questions = build_questions(candidate, requirements, question_templates=[{
        "requirement_identity": "rehearsal room conflict",
        "text": "How should customers resolve booking conflicts?",
        "why_it_matters": "Conflicts affect scheduling.",
        "priority": "medium",
        "question_type": "single_choice",
        "options": [{"value": "owner", "label": "The studio decides"},
                    {"value": "first", "label": "First request gets the room"}],
    }])

    assert questions[0]["text"] == candidate.questions[0].text
    assert questions[0]["why_it_matters"] == candidate.questions[0].why_it_matters
    assert questions[0]["question_type"] == "single_choice"
    assert [option["value"] for option in questions[0]["options"]] == ["owner", "first"]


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


def test_choice_question_without_real_options_becomes_written_question():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{"title": "Incident handoff mode", "status": "missing", "kind": "decision"}],
        "questions": [{
            "text": "How should incidents be handed to the next team?",
            "related_titles": ["Incident handoff mode"],
            "question_type": "single_choice",
            "options": [],
        }],
    })
    requirements = verified_requirements(candidate, "source-1", "People can book appointments.")
    questions = build_questions(candidate, requirements)
    assert questions[0]["question_type"] == "short_text"
    assert questions[0]["options"] == []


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


def test_negation_scope_covers_coordinated_exclusions_without_tainting_other_features():
    source = "I want separate Contact and Portfolio pages. I don't need a contact form, accounts or online payments."
    assert infer_disposition("Contact Form", source, "included")[0] == "excluded"
    assert infer_disposition("Customer Accounts", source, "included")[0] == "excluded"
    assert infer_disposition("Online Payments", source, "included")[0] == "excluded"
    assert infer_disposition("Portfolio Page", source, "included")[0] == "included"


def test_unverified_model_conflict_does_not_override_a_source_supported_inclusion():
    assert infer_disposition(
        "Pages and content",
        "I will provide all the photographs, written content and logo.",
        "conflicting",
    )[0] == "included"


def test_unknown_policy_is_not_an_explicit_scope_exclusion():
    from app.engines import infer_disposition

    disposition, reason = infer_disposition('Late returns policy', 'We have no decided policy for late returns.', 'included')
    assert disposition == 'uncertain'
    assert reason


def test_cache_key_tracks_the_active_prompt_harness_version():
    from unittest.mock import patch

    from app import engines
    from app.ai.prompts import HARNESS_VERSION
    from app.engines import make_cache_key

    assert engines.HARNESS_VERSION == HARNESS_VERSION
    with patch('app.engines.HARNESS_VERSION', 'previous-version'):
        previous = make_cache_key('project', 'source', 'model')
    with patch('app.engines.HARNESS_VERSION', HARNESS_VERSION):
        current = make_cache_key('project', 'source', 'model')
    assert previous != current


def test_contextual_uncertainty_precedes_empty_intake_at_equal_importance():
    rows = [
        {'id': 'budget', 'identity_key': 'budget', 'title': 'Budget', 'description': '', 'status': 'missing', 'disposition': 'included', 'importance': 'high', 'kind': 'decision'},
        {'id': 'rejection', 'identity_key': 'rejection outcome', 'title': 'Rejection outcome', 'description': '', 'status': 'missing', 'disposition': 'included', 'importance': 'high', 'kind': 'decision', 'uncertainty_reason': 'The recorded stock quantity must remain consistent when an adjustment is rejected.'},
    ]
    questions = build_questions(AnalysisCandidate(), rows)
    assert questions == []


def test_missing_decisions_without_reviewed_or_contextual_wording_are_not_padded():
    rows = [
        {'id': 'inventory', 'identity_key': 'inventory fields', 'title': 'Inventory fields',
         'description': 'Information required for an inventory item remains unresolved.',
         'status': 'missing', 'disposition': 'included', 'importance': 'medium', 'kind': 'decision'}
    ]
    assert build_questions(AnalysisCandidate(), rows) == []


def test_generic_model_question_is_not_persisted_even_when_it_targets_one_decision():
    candidate = AnalysisCandidate.model_validate({"questions": [{
        "text": "What information should customers provide when requesting faculty approval requirement?",
        "related_titles": ["Faculty approval requirement information requirements"],
    }]})
    rows = [{
        "id": "approval-info", "identity_key": "faculty approval requirement information requirements",
        "title": "Faculty approval requirement information requirements", "description": "",
        "status": "missing", "disposition": "uncertain", "importance": "high",
    }]

    assert build_questions(candidate, rows) == []


def test_provider_contract_requests_core_discovery_arrays_and_bounded_goal_references():
    from app.ai.provider import analysis_response_schema

    schema = analysis_response_schema()
    assert {'requirements', 'goals', 'workflows', 'questions'}.issubset(schema['required'])
    reference = schema['$defs']['RequirementCandidate']['properties']['parent_goal_key']
    strings = [part for part in reference['anyOf'] if part.get('type') == 'string']
    assert strings[0]['maxLength'] == 80


def test_negation_does_not_exclude_neighboring_requests():
    from app.engines import infer_disposition

    for title, source in [
        ("User account", "The app must work without internet and allow a user account."),
        ("Search", "We do not need payments and we do need search."),
        ("Crop monitoring", "Crop monitoring must work without the internet."),
    ]:
        assert infer_disposition(title, source, "included")[0] == "included"
    assert infer_disposition("Payments", "We do not need payments and we do need search.", "excluded")[0] == "excluded"


def test_contextual_information_question_survives_selection():
    title = "Damage report contents"
    candidate = AnalysisCandidate.model_validate({"questions": [{
        "text": "What information should riders provide about their damaged bicycle?",
        "related_titles": [title],
    }]})
    rows = [{"id": "damage", "identity_key": "damage report content", "title": title, "disposition": "included",
             "status": "missing", "kind": "decision", "description": ""}]
    assert build_questions(candidate, rows)[0]["text"] == candidate.questions[0].text


def test_whitespace_quote_recovery_preserves_exact_source_and_rejects_rewording():
    from app.engines import restore_source_quotations, verify_requirements
    source = "People submit reference photos and\nmeasurements. Ready within\nfive weeks."
    source = source.replace("\\n", "\n")
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Photo submission", "status": "confirmed", "evidence": [{"quote": "People submit reference photos and measurements."}]},
            {"title": "Invented import", "status": "confirmed", "evidence": [{"quote": "People import reference photos and measurements."}]},
        ],
        "goals": [{"key": "submit", "description": "Submit reference material", "evidence": [{"quote": "People submit reference photos and measurements."}]}],
    })
    repaired = restore_source_quotations(candidate, source)
    assert repaired.goals[0].evidence[0].quote in source
    accepted, rejected = verify_requirements(repaired, "source", source)
    assert len(accepted) == 1
    evidence = accepted[0]["evidence"][0]
    assert source[evidence["start_offset"]:evidence["end_offset"]] == evidence["quote"]
    assert rejected[0]["title"] == "Invented import"
    assert candidate.requirements[0].evidence[0].quote == "People submit reference photos and measurements."

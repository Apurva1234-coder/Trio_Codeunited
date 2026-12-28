import pytest
from pydantic import ValidationError

from app.engines import verify_requirements
from app.registries import (
    CAPABILITY_REGISTRY,
    COMPONENT_REGISTRY,
    DOMAIN_REGISTRY,
    QUESTION_TEMPLATE_REGISTRY,
    augment_analysis_candidate,
    canonical_domain_key,
    capabilities_for_requirements,
    evidence_backed_domain_key,
)
from app.registries.schemas import CapabilityRegistry, ComponentRegistry, RegistryBundle
from app.schemas import AnalysisCandidate


def _candidate(project_type: str, requirements: list[dict] | None = None):
    return AnalysisCandidate.model_validate(
        {"project_type": project_type, "requirements": requirements or []}
    )


def _requirement(title: str, quote: str, category: str = "general", disposition: str = "included"):
    return {
        "title": title,
        "category": category,
        "status": "confirmed",
        "disposition": disposition,
        "evidence": [{"quote": quote}],
    }


@pytest.mark.parametrize("title", ["Upload PDF documents", "PDF uploads"])
def test_pdf_uploads_map_to_existing_file_upload_capability(title):
    assert "file_uploads" in capabilities_for_requirements([
        _requirement(title, "Users can upload PDF documents.")
    ])


def test_versioned_registries_validate_all_expected_domains_and_capabilities():
    assert DOMAIN_REGISTRY.registry_version
    assert CAPABILITY_REGISTRY.registry_version
    assert {domain.key for domain in DOMAIN_REGISTRY.domains} == {
        "general",
        "website",
        "mobile_application",
        "e_commerce",
        "saas",
        "internal_tool",
        "booking",
        "marketplace",
        "education",
        "healthcare",
        "social_networking",
        "content_management",
        "ai_application",
        "financial_application",
        "logistics",
    }
    assert "accounts" in {capability.key for capability in CAPABILITY_REGISTRY.capabilities}


def test_registry_allows_shared_requirement_identity_only_for_matching_definitions():
    slot = {
        "key": "shared_decision",
        "identity": "shared delivery preference",
        "title": "Delivery preference",
        "description": "How the item is delivered.",
        "category": "delivery",
        "importance": "medium",
        "decision_owner": "client",
    }
    registry = CapabilityRegistry.model_validate({
        "registry_version": "1.0.0",
        "capabilities": [
            {"key": "courier", "label": "Courier delivery", "aliases": ["courier"], "generated_requirement_slots": [slot]},
            {"key": "collection", "label": "Store collection", "aliases": ["collection"], "generated_requirement_slots": [slot]},
        ],
    })
    assert len(registry.capabilities) == 2

    mismatched = {**slot, "title": "Collection preference"}
    with pytest.raises(ValidationError, match="same reviewed requirement definition"):
        CapabilityRegistry.model_validate({
            "registry_version": "1.0.0",
            "capabilities": [
                {"key": "courier", "label": "Courier delivery", "aliases": ["courier"], "generated_requirement_slots": [slot]},
                {"key": "collection", "label": "Store collection", "aliases": ["collection"], "generated_requirement_slots": [mismatched]},
            ],
        })
    assert COMPONENT_REGISTRY.registry_version
    assert QUESTION_TEMPLATE_REGISTRY.registry_version


def test_registry_bundle_rejects_invalid_conditional_capability_references():
    data = {
        "domains": DOMAIN_REGISTRY.model_dump(),
        "capabilities": CAPABILITY_REGISTRY.model_dump(),
    }
    data["domains"]["domains"][0]["slots"][0]["requires_any_capability"] = [
        "unregistered_capability"
    ]

    with pytest.raises(ValidationError, match="unknown capabilities"):
        RegistryBundle.model_validate(data)


def test_component_registry_rejects_dependency_cycles():
    with pytest.raises(ValidationError, match="contain a cycle"):
        ComponentRegistry.model_validate(
            {
                "registry_version": "1.0.0",
                "components": [
                    {"key": "alpha", "label": "Alpha", "description": "Alpha component", "depends_on": ["beta"]},
                    {"key": "beta", "label": "Beta", "description": "Beta component", "depends_on": ["alpha"]},
                ],
            }
        )


def test_domain_aliases_are_normalized_and_unknown_types_fall_back_to_general():
    assert canonical_domain_key("Mobile App") == "mobile_application"
    assert canonical_domain_key("online shop") == "e_commerce"
    assert canonical_domain_key("bakery website") == "website"
    assert canonical_domain_key("scientific research mobile app") == "mobile_application"
    assert canonical_domain_key("a niche new product type") == "general"


def test_model_product_format_is_ignored_unless_the_client_named_it():
    assert evidence_backed_domain_key("website", "We need one place to track this process.") == "general"
    assert evidence_backed_domain_key("website", "I need a website for the studio.") == "website"


def test_prior_product_format_is_preserved_when_a_followup_only_answers_its_platform():
    result = augment_analysis_candidate(
        _candidate("mobile app", [{"title": "Target platform", "status": "confirmed", "evidence": [{"quote": "Android only"}]}]),
        "The client says Android only.",
        existing_requirement_details={"supported mobile platform": {"title": "Supported mobile platforms", "category": "platform"}},
    )
    assert result.domain_key == "mobile_application"


def test_registry_requirement_renaming_updates_capability_links():
    source = "My manager will update cake photos on the bakery website."
    candidate = AnalysisCandidate.model_validate({
        "project_type": "bakery website",
        "requirements": [{
            "title": "Content Maintenance Responsibility",
            "status": "confirmed",
            "evidence": [{"quote": "My manager will update cake photos"}],
        }],
        "capabilities": [{
            "key": "cake_photo_management",
            "label": "Cake photo management",
            "description": "Staff can update cake photos.",
            "supporting_requirement_titles": ["Content Maintenance Responsibility"],
            "evidence": [{"quote": "My manager will update cake photos"}],
            "origin": "explicit",
        }],
    })

    result = augment_analysis_candidate(candidate, source)

    assert result.domain_key == "website"
    canonical_title = result.candidate.requirements[0].title
    assert result.candidate.capabilities[0].supporting_requirement_titles == [canonical_title]


def test_mobile_sticker_request_gets_relevant_missing_decisions_not_assumed_components():
    source = "People can create stickers in a mobile app and share them on WhatsApp."
    candidate = _candidate(
        "mobile app",
        [
            _requirement("Sticker creation", "create stickers", "creative"),
            _requirement("WhatsApp sharing", "share them on WhatsApp", "sharing"),
        ],
    )

    result = augment_analysis_candidate(candidate, source)
    by_title = {item.title: item for item in result.candidate.requirements}

    assert result.domain_key == "mobile_application"
    assert "image_editing" in result.capability_keys
    assert by_title["Supported mobile platforms"].status.value == "missing"
    assert by_title["Image editing approach"].status.value == "missing"
    assert not any("payment" in title.casefold() for title in by_title)
    assert not any("account" in title.casefold() for title in by_title)
    assert all(not item.evidence for item in result.candidate.requirements if item.status.value == "missing")
    assert any(
        question.text == "How should people create or customize their images or stickers?"
        for question in result.candidate.questions
    )


def test_domain_augmentation_adds_standard_budget_and_timing_constraints():
    source = (
        "Build a website where neighbors can reserve places in weekend workshops. "
        "Organizers need to see who is coming."
    )
    candidate = _candidate("website", [
        _requirement("Workshop reservations", "reserve places in weekend workshops", "booking"),
        _requirement("Attendee list", "see who is coming", "attendees"),
    ])

    result = augment_analysis_candidate(candidate, source)

    titles = {item.title for item in result.candidate.requirements}
    assert {"Budget", "Timeline"}.issubset(titles)
    assert not titles.intersection({"Scope boundaries", "Completion expectations", "Target users"})
    assert any("budget range" in question.text.casefold() for question in result.candidate.questions)
    assert any("date or event" in question.text.casefold() for question in result.candidate.questions)


def test_explicitly_identified_timeline_decision_is_preserved():
    source = "Build a website for my bakery."
    candidate = _candidate("website", [{
        "title": "Timeline",
        "description": "The requested launch date is not known yet.",
        "category": "timeline",
        "status": "missing",
    }])

    result = augment_analysis_candidate(candidate, source)

    timeline = next(item for item in result.candidate.requirements if item.title == "Timeline")
    assert timeline.status.value == "missing"


def test_explicitly_excluded_capability_does_not_activate_dependent_questions():
    source = "We do not want online payments for this online store."
    candidate = _candidate(
        "ecommerce",
        [
            _requirement(
                "Online payments",
                "do not want online payments",
                "payments",
            )
        ],
    )

    result = augment_analysis_candidate(candidate, source)

    assert "online_payments" not in result.capability_keys
    payment = next(
        item for item in result.candidate.requirements if item.title == "Payment method"
    )
    assert payment.status.value == "confirmed"
    accepted, _ = verify_requirements(result.candidate, "source-1", source)
    assert (
        next(item for item in accepted if item["title"] == "Payment method")["disposition"]
        == "excluded"
    )
    assert not any("pay" in item.text.casefold() for item in result.candidate.questions)


def test_unrecognized_project_uses_generic_slots_without_ecommerce_assumptions():
    result = augment_analysis_candidate(_candidate("custom workshop planner"), "A new project request.")

    titles = {item.title for item in result.candidate.requirements}
    assert result.domain_key == "general"
    assert "Business objective" in titles
    assert "Payment method" not in titles
    assert "User accounts" not in titles
    assert not result.capability_keys


def test_secondary_domain_requires_registry_signal_and_verified_source_evidence():
    candidate = AnalysisCandidate.model_validate(
        {
            "project_type": "mobile app",
            "domain_candidates": [
                {
                    "domain_id": "e_commerce",
                    "supporting_evidence": [{"quote": "online store"}],
                }
            ],
        }
    )

    result = augment_analysis_candidate(
        candidate,
        "Build a mobile app that connects to our online store.",
    )

    assert result.domain_keys == ("mobile_application", "e_commerce")
    titles = {item.title for item in result.candidate.requirements}
    assert "Supported mobile platforms" in titles
    assert "Product catalogue" in titles
    assert "Order checkout" in titles

    unsupported = augment_analysis_candidate(
        AnalysisCandidate.model_validate(
            {
                "project_type": "mobile app",
                "domain_candidates": [{
                    "domain_id": "e_commerce",
                    "supporting_evidence": [{"quote": "connects to our app"}],
                }],
            }
        ),
        "Build a mobile app that connects to our app.",
    )
    assert unsupported.domain_keys == ("mobile_application",)
    assert any("reviewed signal" in item["reason"] for item in unsupported.review_items)


def test_specific_platform_is_discovered_even_when_extraction_omits_it():
    source = "Please make an Android app for our customers."
    result = augment_analysis_candidate(_candidate("mobile app"), source)

    platform = [item for item in result.candidate.requirements if item.title == "Supported mobile platforms"]
    assert len(platform) == 1
    assert platform[0].kind == "decision"
    assert platform[0].status.value == "confirmed"
    assert platform[0].canonical_value == "android"
    assert platform[0].evidence[0].quote == "Android"


def test_broad_mobile_product_category_never_confirms_supported_platforms():
    source = "I want a mobile app where people can create stickers by editing their own photos."
    candidate = _candidate("mobile app", [{
        "title": "Supported mobile platforms",
        "description": "The mobile application must be available on supported platforms.",
        "category": "platform",
        "status": "confirmed",
        "evidence": [{"quote": "mobile app"}],
    }])

    result = augment_analysis_candidate(candidate, source)
    platform = next(
        item for item in result.candidate.requirements
        if item.title == "Supported mobile platforms"
    )

    assert platform.kind == "decision"
    assert platform.status.value == "missing"
    assert platform.canonical_value is None
    assert any(
        "Android phones" in question.text
        for question in result.candidate.questions
    )


def test_platform_choice_with_or_remains_unresolved():
    source = "The mobile app should work on Android or iPhone."
    result = augment_analysis_candidate(_candidate("mobile app"), source)
    platform = next(
        item for item in result.candidate.requirements
        if item.title == "Supported mobile platforms"
    )

    assert platform.status.value == "unclear"
    assert platform.canonical_value is None


def test_negated_platform_is_not_treated_as_a_supported_value():
    source = "Build a mobile app, but it should not support Android."
    result = augment_analysis_candidate(_candidate("mobile app"), source)
    platform = next(
        item for item in result.candidate.requirements
        if item.title == "Supported mobile platforms"
    )

    assert platform.status.value == "missing"
    assert platform.canonical_value is None


def test_unverifiable_extracted_objective_is_not_displayed_as_project_fact():
    candidate = AnalysisCandidate.model_validate(
        {"project_type": "website", "objective": "Increase online revenue by 40 percent."}
    )

    result = augment_analysis_candidate(candidate, "Create a website for my bakery.")

    assert result.candidate.objective == ""
    assert any(item["title"] == "Business objective" for item in result.review_items)


def test_exact_objective_is_saved_as_a_verified_requirement():
    source = "Build a website to help customers find our bakery."
    candidate = AnalysisCandidate.model_validate(
        {
            "project_type": "website",
            "objective": "help customers find our bakery",
        }
    )

    result = augment_analysis_candidate(candidate, source)
    objective = next(
        item for item in result.candidate.requirements if item.title == "Business objective"
    )

    assert objective.status.value == "confirmed"
    assert objective.evidence[0].quote == "help customers find our bakery"


def test_capability_aliases_normalize_without_accepting_excluded_or_missing_items():
    requirements = [
        {"title": "Customers sign in", "description": "Account access", "status": "confirmed", "disposition": "included"},
        {"title": "Stripe checkout", "description": "", "status": "confirmed", "disposition": "excluded"},
        {"title": "Cross-device synchronization", "description": "", "status": "missing", "disposition": "included"},
    ]

    assert capabilities_for_requirements(requirements) == {"accounts"}


def test_shared_scope_category_does_not_merge_independent_exclusions_into_one_slot():
    source = 'No forms, customer accounts, online ordering or payments.'
    candidate = _candidate('website', [
        _requirement('No customer accounts', 'customer accounts', 'scope', 'excluded'),
        _requirement('No online ordering', 'online ordering', 'scope', 'excluded'),
    ])
    result = augment_analysis_candidate(candidate, source)
    titles = {item.title for item in result.candidate.requirements}
    assert 'No customer accounts' in titles
    assert 'No online ordering' in titles
    assert 'Scope boundaries' not in titles

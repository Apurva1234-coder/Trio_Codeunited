from app.schemas import AnalysisCandidate
from scripts.evaluate_intelligence import _run_persisted_approach, _score_final, candidate_summary


def _candidate():
    return AnalysisCandidate.model_validate({
        "project_type": "marine acoustics",
        "requirements": [
            {
                "title": "Compare spectrograms",
                "description": "Researchers compare spectrograms.",
                "status": "confirmed",
                "evidence": [{"quote": "Researchers compare spectrograms from marine acoustic recordings."}],
            },
            {
                "title": "Align marine recordings",
                "description": "A processing engine aligns recordings.",
                "status": "confirmed",
                "evidence": [{"quote": "The processing engine aligns recordings before the spectrogram analysis."}],
            },
        ],
        "architecture_components": [
            {
                "key": "marine_processing",
                "label": "Marine data processing engine",
                "description": "Aligns marine acoustic recordings before analysis.",
                "category": "processing",
                "supporting_requirement_titles": ["Align marine recordings"],
                "evidence": [{"quote": "The processing engine aligns recordings before the spectrogram analysis."}],
            },
            {
                "key": "spectrogram_analysis",
                "label": "Spectrogram analysis module",
                "description": "Compares spectrograms from recorded acoustic data.",
                "category": "processing",
                "supporting_requirement_titles": ["Compare spectrograms"],
                "evidence": [{"quote": "Researchers compare spectrograms from marine acoustic recordings."}],
                "dependencies": [{
                    "component_key": "marine_processing",
                    "relationship_type": "depends_on",
                    "explanation": "Spectrogram analysis requires aligned recordings.",
                }],
            },
        ],
    })


def test_evaluation_approaches_persist_independent_component_sets():
    case = {
        "id": "marine_test",
        "category": "unfamiliar marine software",
        "domain": "general_software",
        "source": (
            "Researchers compare spectrograms from marine acoustic recordings. "
            "The processing engine aligns recordings before the spectrogram analysis."
        ),
        "expected_requirement_terms": [["spectrograms"], ["aligns recordings"]],
        "expected_component_terms": ["Marine data processing", "Spectrogram analysis"],
        "expected_question_terms": [],
        "expected_dependency_pairs": [],
        "forbidden_assumptions": [],
    }
    candidate = _candidate()

    gemini = _run_persisted_approach(case, "Gemini-only", candidate)
    registry = _run_persisted_approach(case, "Registry-only", candidate)
    hybrid = _run_persisted_approach(case, "Hybrid", candidate)

    assert {item["key"] for item in gemini["persisted_components"]} == {
        "custom_marine_processing", "custom_spectrogram_analysis"
    }
    assert not any(item["key"].startswith("custom_") for item in registry["persisted_components"])
    assert {item["key"] for item in hybrid["persisted_components"]} == {
        "custom_marine_processing", "custom_spectrogram_analysis"
    }
    assert gemini["persisted_dependency_pairs"] == [
        {
            "prerequisite_key": "custom_marine_processing",
            "prerequisite_label": "Marine data processing engine",
            "dependent_key": "custom_spectrogram_analysis",
            "dependent_label": "Spectrogram analysis module",
            "relationship_type": "depends_on",
        }
    ]


def test_registry_and_gemini_baselines_do_not_run_hybrid_gap_investigation(monkeypatch):
    from app import main as api

    calls = []

    async def record_gap_call(*args):
        calls.append(args)
        return args[1], {"status": "completed", "provider_requests": 1}, 7, 5, 11

    monkeypatch.setattr(api, "_run_targeted_gap_investigation", record_gap_call)
    case = {
        "id": "baseline_isolation",
        "category": "billing",
        "domain": "saas",
        "source": "Teams pay monthly for shared storage.",
        "expected_requirement_terms": [],
        "expected_component_terms": [],
        "expected_question_terms": [],
        "expected_dependency_pairs": [],
        "forbidden_assumptions": [],
    }
    candidate = AnalysisCandidate.model_validate({
        "project_type": "saas",
        "requirements": [{
            "title": "Pay monthly for shared storage",
            "status": "confirmed",
            "evidence": [{"quote": "pay monthly for shared storage"}],
        }],
        "capabilities": [{
            "key": "recurring_billing",
            "registry_key": "recurring_billing",
            "label": "Recurring billing",
            "description": "Charge every month.",
            "supporting_requirement_titles": ["Pay monthly for shared storage"],
            "evidence": [{"quote": "pay monthly for shared storage"}],
        }],
    })

    gemini = _run_persisted_approach(case, "Gemini-only", candidate)
    registry = _run_persisted_approach(case, "Registry-only", candidate)
    replay_hybrid = _run_persisted_approach(
        case, "Hybrid", candidate, include_supplemental_gap_pass=False
    )
    live_hybrid = _run_persisted_approach(
        case, "Hybrid", candidate, include_supplemental_gap_pass=True
    )

    assert len(calls) == 1
    assert gemini["approach"] == "Gemini-only"
    assert registry["approach"] == "Registry-only"
    assert replay_hybrid["approach"] == "Hybrid"
    assert live_hybrid["approach"] == "Hybrid"
    assert live_hybrid["supplemental_usage"]["gap_investigation"]["provider_requests"] == 1
    assert live_hybrid["supplemental_usage"]["input_tokens"] == 7
    assert replay_hybrid["supplemental_usage"]["gap_investigation"]["status"] == (
        "disabled_for_comparison"
    )


def test_evaluation_candidate_replay_preserves_complete_validated_payload():
    candidate = _candidate()

    replayed = AnalysisCandidate.model_validate(candidate_summary(candidate))

    assert replayed.model_dump(mode="json") == candidate.model_dump(mode="json")


def test_evaluation_runner_measures_real_questionnaire_answer_reconciliation():
    case = {
        "id": "sticker_answer_adaptation",
        "category": "mobile content creation",
        "domain": "mobile_application",
        "source": "Build a mobile app where people can make and share stickers.",
        "expected_requirement_terms": [["mobile app"], ["stickers"]],
        "expected_component_terms": ["Mobile application"],
        "expected_question_terms": ["Android", "iPhones"],
        "expected_dependency_pairs": [],
        "forbidden_assumptions": [],
        "answer_adaptation": {
            "decision_identity": "supported mobile platform",
            "answer_value": "android",
            "expected_canonical_value": "android",
        },
    }
    candidate = AnalysisCandidate.model_validate({
        "project_type": "mobile application",
        "requirements": [{
            "title": "Sticker sharing",
            "description": "People can make and share stickers.",
            "status": "confirmed",
            "evidence": [{"quote": "make and share stickers"}],
        }],
    })

    result = _run_persisted_approach(case, "Hybrid", candidate)

    adaptation = result["answer_adaptation"]
    assert adaptation["status"] == "submitted"
    assert adaptation["decision_resolved"] is True
    assert adaptation["requirement_status_before"] == "missing"
    assert adaptation["requirement_status_after"] == "confirmed"
    assert adaptation["linked_blockers_after"] < adaptation["linked_blockers_before"]


def test_evaluation_reports_active_persisted_capability_coverage_separately():
    state = {
        "requirements": [],
        "components": [],
        "capabilities": [
            {
                "id": "cap-1",
                "key": "team_workspace_membership",
                "label": "Team workspace membership",
                "description": "Owners can manage workspace members.",
                "review_state": "required",
                "active": True,
            },
            {
                "id": "cap-2",
                "key": "rejected_billing",
                "label": "Billing",
                "description": "Rejected proposal.",
                "review_state": "rejected",
                "active": False,
            },
        ],
        "questions": [],
        "dependency_pairs": [],
        "requirement_identity_by_id": {},
    }
    case = {
        "id": "capability-evaluation",
        "source": "Team owners manage workspace members.",
        "expected_capability_terms": [["workspace membership", "manage workspace members"]],
    }

    score = _score_final(case, "Hybrid", state, {"nodes": []}, {
        "requirement_completeness": 0,
        "architecture_readiness": None,
        "workflow_coverage": None,
        "critical_blockers": [],
        "development_ready": False,
    })

    assert score["capability_coverage_proxy"] == 1.0
    assert [item["key"] for item in score["persisted_capabilities"]] == [
        "team_workspace_membership",
        "rejected_billing",
    ]


def test_dependency_evaluation_accepts_compact_and_explicit_pair_annotations():
    state = {
        "requirements": [],
        "components": [
            {"id": "a", "key": "subscription_entitlement", "label": "Entitlement", "description": "", "category": ""},
            {"id": "b", "key": "recurring_billing", "label": "Billing", "description": "", "category": ""},
        ],
        "capabilities": [],
        "questions": [],
        "dependency_pairs": [{
            "prerequisite_key": "subscription_entitlement",
            "dependent_key": "recurring_billing",
        }],
        "requirement_identity_by_id": {},
    }
    case = {
        "id": "subscription-dependency",
        "source": "Teams pay monthly for storage.",
        "expected_dependency_pairs": [
            ["subscription_entitlement", "recurring_billing"],
            {
                "prerequisite_key": "subscription_entitlement",
                "dependent_key": "recurring_billing",
            },
        ],
    }

    score = _score_final(case, "Hybrid", state, {"nodes": []}, {
        "requirement_completeness": 0,
        "architecture_readiness": None,
        "workflow_coverage": None,
        "critical_blockers": [],
        "development_ready": False,
    })

    assert score["dependency_precision_proxy"] == 1.0
    assert score["dependency_recall_proxy"] == 1.0


def test_evaluation_records_full_persisted_question_backlog_separately_from_active_batch():
    state = {
        "requirements": [],
        "components": [],
        "capabilities": [],
        "questions": [{"text": "Active question", "priority": "high", "intent": "active",
                       "requirement_ids": [], "question_type": "short_text", "options": []}],
        "question_backlog": [
            {"text": "Active question", "priority": "high", "internal_intent": "active"},
            {"text": "A lower priority but still unresolved question", "priority": "low",
             "internal_intent": "backlog"},
        ],
        "dependency_pairs": [],
        "requirement_identity_by_id": {},
    }

    score = _score_final({"source": "A project.", "expected_question_terms": ["lower priority"]},
                         "Hybrid", state, {"nodes": []}, {
                             "requirement_completeness": 0,
                             "architecture_readiness": None,
                             "workflow_coverage": None,
                             "critical_blockers": [],
                             "development_ready": False,
                         })

    assert score["active_question_count"] == 1
    assert score["persisted_question_backlog_count"] == 2
    assert score["question_backlog_coverage_proxy"] == 1.0
    assert score["final_question_coverage_proxy"] == 0.0


def test_excluded_press_wire_distribution_is_flagged_if_it_becomes_a_component():
    case = {"source": "Draft press releases privately. No wire distribution.",
            "forbidden_assumptions": ["wire distribution"]}
    state = {"requirements": [], "components": [], "questions": [], "dependency_pairs": [],
             "requirement_identity_by_id": {}}
    readiness = {"requirement_completeness": 0, "architecture_readiness": None,
                 "workflow_coverage": None, "critical_blockers": [], "development_ready": False}
    assert not _score_final(case, "Hybrid", state, {"nodes": []}, readiness)["forbidden_assumptions_detected"]
    state["components"].append({"id": "a", "key": "wire", "label": "Wire distribution",
                                "description": "Publish releases", "category": "integration"})
    assert _score_final(case, "Hybrid", state, {"nodes": []}, readiness)["forbidden_assumptions_detected"] == [
        "wire distribution"
    ]

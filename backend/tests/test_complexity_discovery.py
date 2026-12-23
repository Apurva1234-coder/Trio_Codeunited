import asyncio
from types import SimpleNamespace

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.engines import requirement_identity
from app.models import Project, Requirement
from app.registries.schemas import ComplexityNode
from app.registries.service import augment_analysis_candidate
from app.schemas import AnalysisCandidate
from app.services.architecture import project_graph, resolve_project_architecture
from app.services.discovery import (
    candidate_gap_targets,
    complexity_exploration,
    expand_capability_requirements,
    validate_complexity_assessments,
)


def _node(key, children=()):
    return ComplexityNode.model_validate({
        "key": key,
        "capability_key": "booking",
        "decision": {"key": key, "identity": key, "title": key},
        "question": "What should happen here?",
        "children": list(children),
    })


def _known(identity, value="allowed"):
    return SimpleNamespace(
        id=identity, status="confirmed", disposition="included",
        applicability="applicable", review_state="clear", canonical_value=value,
    )


def test_complexity_breadth_limits_and_cycles():
    nodes = [_node("root", ["alpha"]), _node("alpha", ["beta"]), _node("beta", ["alpha"])]
    decisions = {key: _known(key) for key in ("root", "alpha", "beta")}
    plan = complexity_exploration({"booking"}, decisions, nodes=nodes)
    assert [entry["node"].key for entry in plan["entries"]] == ["root", "alpha", "beta"]
    assert plan["cycles_detected"] == 1
    assert complexity_exploration({"booking"}, decisions, nodes=nodes, max_depth=1)["truncated"]
    assert complexity_exploration({"booking"}, decisions, nodes=nodes, max_nodes=1)["truncated"]
    assert len(complexity_exploration({"booking"}, {}, nodes=nodes)["entries"]) == 1


def test_booking_branch_reacts_to_answers_and_preserves_identity():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Booking")
        db.add(project)
        db.flush()
        activity = Requirement(
            project_id=project.id, identity_key="appointment booking",
            title="Appointment booking", description="Book appointments",
            category="scheduling", status="confirmed", disposition="included",
            applicability="applicable", review_state="clear", origin="client",
            evidence=[{"quote": "Customers can book appointments."}],
        )
        db.add(activity)
        db.add(Requirement(
            project_id=project.id, identity_key="payment method", title="Payment method",
            description="Customers pay online.", category="payments", status="confirmed",
            disposition="included", applicability="applicable", review_state="clear",
            origin="client", canonical_value="online",
            evidence=[{"quote": "Customers pay online."}],
        ))
        db.flush()
        expand_capability_requirements(db, project.id)
        def find(identity):
            return db.scalar(select(Requirement).where(
                Requirement.project_id == project.id,
                Requirement.identity_key == requirement_identity(identity),
            ))
        cancellation = find("appointment changes")
        assert cancellation and cancellation.applicability == "applicable"
        resolve_project_architecture(db, project)
        assert any(
            blocker.get("requirement_id") == cancellation.id
            for blocker in project_graph(db, project.id)["blockers"]
        )
        assert find("booking refund eligibility") is None
        cancellation.status = "confirmed"
        cancellation.canonical_value = "change_or_cancel"
        expand_capability_requirements(db, project.id, affected_requirement_ids={cancellation.id})
        refund = find("booking refund eligibility")
        assert refund and refund.applicability == "applicable"
        refund_id = refund.id
        refund.status = "confirmed"
        refund.canonical_value = "refundable"
        expand_capability_requirements(db, project.id, affected_requirement_ids={refund.id})
        assert find("booking refund amount").applicability == "applicable"
        cancellation.canonical_value = "no_changes"
        expand_capability_requirements(db, project.id, affected_requirement_ids={cancellation.id})
        assert find("booking refund eligibility").applicability == "not_applicable"
        assert find("booking refund amount").applicability == "not_applicable"
        cancellation.canonical_value = "cancel_only"
        expand_capability_requirements(db, project.id, affected_requirement_ids={cancellation.id})
        assert find("booking refund eligibility").id == refund_id


def test_multiple_domains_require_explicit_evidence():
    source = "A website lets customers order food online and reserve tables."
    candidate = AnalysisCandidate.model_validate({
        "project_type": "website",
        "requirements": [{
            "title": "Food orders", "status": "confirmed",
            "evidence": [{"quote": source}],
        }],
    })
    result = augment_analysis_candidate(candidate, source)
    assert {"website", "e_commerce", "booking"} <= set(result.domain_keys)
    payment_only = "A website collects online payments for membership."
    candidate = AnalysisCandidate.model_validate({
        "project_type": "website",
        "requirements": [{"title": "Membership payments", "status": "confirmed",
                          "evidence": [{"quote": payment_only}]}],
    })
    assert "e_commerce" not in augment_analysis_candidate(candidate, payment_only).domain_keys


def test_domain_assessments_distinguish_unsupported_proposals():
    source = "A website collects payments for membership."
    candidate = AnalysisCandidate.model_validate({
        "project_type": "website",
        "domain_candidates": [
            {"domain_id": "e_commerce", "supporting_evidence": [{"quote": "invented store"}]},
            {"domain_id": "booking", "supporting_evidence": [{"quote": "collects payments"}]},
        ],
    })
    result = augment_analysis_candidate(candidate, source)
    states = {item["domain_id"]: item["status"] for item in result.domain_assessments}
    assert states["e_commerce"] == "unsupported"
    assert states["booking"] == "possible"
    assert "booking" not in result.domain_keys


def test_complexity_targets_include_paths_without_confirming_decisions():
    source = "Customers can book appointments."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{"title": "Appointment booking", "status": "confirmed",
                          "evidence": [{"quote": source}]}],
    })
    targets = candidate_gap_targets(candidate, source)
    breadth = next(item for item in targets if item["target_id"] == "project_context:breadth")
    nodes = breadth["complexity_exploration"]["nodes"]
    assert any(node["id"] == "booking_cancel" and node["path"] == ["booking_cancel"] for node in nodes)
    assert not any(node["id"] == "booking_refund" for node in nodes)
    assert len(candidate.requirements) == 1


def test_assessments_require_known_targets_and_exact_evidence():
    targets = [{"complexity_exploration": {"nodes": [
        {"id": "booking_cancel", "decision_identity": "booking cancellation policy"}
    ]}}]
    candidate = AnalysisCandidate.model_validate({"complexity_assessments": [
        {"node_id": "booking_cancel", "status": "relevant_unresolved",
         "explanation": "Customers reserve appointments.",
         "evidence": [{"quote": "Customers book appointments."}]},
        {"node_id": "invented", "status": "relevant_unresolved",
         "explanation": "An invented target.", "evidence": [{"quote": "Customers book appointments."}]},
    ]})
    report = validate_complexity_assessments(candidate, targets, "Customers book appointments.")
    assert report["states"] == {"booking_cancel": "relevant_unresolved"}
    assert report["rejected_count"] == 1
    assert not validate_complexity_assessments(candidate, targets, "Different source.")["states"]


def test_unassessed_and_excluded_complexities_do_not_open_questions():
    from app.registries.service import CAPABILITY_REGISTRY

    decisions = {}
    for assessments, expected in [
        ({}, None),
        ({"booking_cancel": "not_applicable"}, False),
        ({"booking_cancel": "relevant_unresolved"}, True),
    ]:
        plan = complexity_exploration(
            {"appointment_booking"}, decisions, nodes=CAPABILITY_REGISTRY.complexity_nodes,
            assessments=assessments,
        )
        entry = next(e for e in plan["entries"] if e["node"].key == "booking_cancel")
        assert entry["state"] is expected


def test_supplemental_call_assesses_existing_targets_once(monkeypatch):
    from app import main

    source = "Customers can book appointments."
    initial = AnalysisCandidate.model_validate({
        "requirements": [{"title": "Appointment booking", "status": "confirmed",
                          "evidence": [{"quote": source}]}],
    })
    calls = []

    async def investigate(source_text, candidate, targets, context):
        calls.append(targets)
        response = AnalysisCandidate.model_validate({"complexity_assessments": [{
            "node_id": "booking_cancel", "status": "relevant_unresolved",
            "explanation": "Customers book appointments and the change policy is unspecified.",
            "evidence": [{"quote": source}],
        }]})
        return response, "mock", 10, 20, 3, 1

    monkeypatch.setattr(main, "investigate_gaps_with_gemini", investigate)
    _, metadata, _, _, _ = asyncio.run(main._run_targeted_gap_investigation(source, initial, {}))
    assert len(calls) == 1
    assert metadata["complexity_assessments"]["states"] == {
        "booking_cancel": "relevant_unresolved"
    }


def test_refunds_remain_conditional_without_payment_context():
    from app.registries.service import CAPABILITY_REGISTRY

    plan = complexity_exploration(
        {"appointment_booking"}, {"appointment change": _known("change", "cancel_only")},
        nodes=CAPABILITY_REGISTRY.complexity_nodes,
    )
    refund = next(entry for entry in plan["entries"] if entry["node"].key == "booking_refund")
    assert refund["state"] is None

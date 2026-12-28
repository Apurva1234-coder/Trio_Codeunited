import asyncio
from types import SimpleNamespace

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.engines import build_questions, verify_requirements
from app.models import Project, ProjectCapability, Requirement
from app.registries.schemas import ActivationCondition
from app.registries.service import QUESTION_TEMPLATE_REGISTRY
from app.schemas import AnalysisCandidate
from app.services.architecture import project_graph, resolve_project_architecture
from app.services.discovery import (
    _condition_value,
    add_material_decision_questions,
    add_requirement_input_and_availability_questions,
    add_source_backed_responsibility_facts,
    add_time_selection_confirmation_dependency,
    assign_implementation_decision_owners,
    breadth_exploration_plan,
    candidate_gap_targets,
    contextualize_quality_questions,
    contextualize_question_batch,
    expand_capability_requirements,
    merge_supplemental_candidate,
    reconcile_project_capability_decisions,
)
from app.services.readiness import project_readiness


def _database():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine


def _decision(db: Session, project: Project, value: str | None, status="confirmed") -> Requirement:
    row = Requirement(
        project_id=project.id,
        identity_key="payment method",
        title="Payment method",
        description="How customers pay.",
        category="payments",
        status=status,
        importance="high",
        decision_owner="client",
        evidence=[],
        canonical_value=value,
        origin="client",
        disposition="included",
        review_state="clear",
    )
    db.add(row)
    db.flush()
    return row


def _children(db: Session, project: Project) -> list[Requirement]:
    return [
        row for row in db.scalars(
            select(Requirement).where(Requirement.project_id == project.id)
        ).all()
        if "online_payments" in (row.parent_capability_keys or [])
    ]


def test_capability_activation_creates_stable_questions_and_deactivates_without_deletion():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Payment workflow test")
        db.add(project)
        db.flush()
        payment = _decision(db, project, "online")

        activated = expand_capability_requirements(db, project.id)
        children = _children(db, project)

        assert "online_payments" in activated.active_capabilities
        assert {row.identity_key for row in children} == {
            "accepted payment method",
            "payment failure handling",
            "refund handling",
        }
        assert all(row.applicability == "applicable" for row in children)
        assert all(row.origin == "rule_derived" for row in children)

        stable_ids = {row.identity_key: row.id for row in children}
        again = expand_capability_requirements(db, project.id)
        assert again.changed_ids == ()

        payment.canonical_value = "collection"
        expand_capability_requirements(db, project.id)
        db.flush()
        deactivated = _children(db, project)
        assert {row.identity_key: row.id for row in deactivated} == stable_ids
        assert all(row.applicability == "not_applicable" for row in deactivated)
    engine.dispose()


def test_unknown_activation_stays_conditional_and_does_not_claim_readiness():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Undecided payment test")
        db.add(project)
        db.flush()
        _decision(db, project, None, status="missing")

        result = expand_capability_requirements(db, project.id)
        children = _children(db, project)

        assert "online_payments" not in result.active_capabilities
        assert len(children) == 3
        assert all(row.applicability == "conditional" for row in children)
    engine.dispose()


def test_approved_project_capability_persists_stable_decisions_and_deactivates_them():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Project capability review")
        db.add(project)
        db.flush()
        parent = Requirement(
            project_id=project.id,
            identity_key="shared workspaces",
            title="Shared workspaces",
            description="Teams can work in shared spaces.",
            category="collaboration",
            status="confirmed",
            decision_owner="client",
            evidence=[{"quote": "create shared workspaces"}],
            origin="client",
            disposition="included",
            review_state="clear",
        )
        db.add(parent)
        db.flush()
        capability = ProjectCapability(
            project_id=project.id,
            capability_key="project_team_workspaces",
            label="Team workspaces",
            description="Shared work areas for small teams.",
            evidence=[{"quote": "create shared workspaces"}],
            requirement_ids=[parent.id],
            decision_proposals=["Who can invite members?", "How can owners remove members?"],
            provenance="ai_inferred",
            review_state="required",
            active=True,
        )
        db.add(capability)
        db.flush()

        assert reconcile_project_capability_decisions(db, project.id) == ()
        capability.review_state = "approved"
        created = reconcile_project_capability_decisions(db, project.id)
        assert len(created) == 2
        decisions = db.scalars(select(Requirement).where(
            Requirement.project_id == project.id,
            Requirement.kind == "decision",
        )).all()
        assert {row.title for row in decisions} == {
            "Who can invite members?",
            "How can owners remove members?",
        }
        stable_ids = {row.title: row.id for row in decisions}
        assert all(row.status == "missing" and row.origin == "rule_derived" for row in decisions)

        assert reconcile_project_capability_decisions(db, project.id) == ()
        assert {row.title: row.id for row in db.scalars(select(Requirement).where(
            Requirement.project_id == project.id,
            Requirement.kind == "decision",
        )).all()} == stable_ids

        capability.active = False
        deactivated = reconcile_project_capability_decisions(db, project.id)
        assert set(deactivated) == set(stable_ids.values())
        assert all(row.applicability == "not_applicable" for row in decisions)
    engine.dispose()


def test_rejected_semantic_capability_stays_inactive_after_reanalysis():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Rejected semantic capability")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="specialized workspaces",
            title="Create specialized workspaces",
            description="People create project workspaces.",
            category="collaboration",
            status="confirmed",
            decision_owner="client",
            evidence=[{"source_id": "source-1", "quote": "create project workspaces", "start_offset": 0, "end_offset": 27, "verified": True}],
            origin="client",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()
        candidate = [{
            "key": "project_specialized_workspaces",
            "label": "Specialized workspaces",
            "description": "Project-specific workspace behavior.",
            "requirement_ids": [requirement.id],
            "evidence": [{"source_id": "source-1", "quote": "create project workspaces", "start_offset": 0, "end_offset": 27, "verified": True}],
            "provenance": "ai_inferred",
            "review_state": "required",
            "decision_proposals": ["Who can create a workspace?"],
        }]

        resolve_project_architecture(
            db, project, semantic_capabilities=candidate, include_registry_components=False
        )
        capability = db.scalar(select(ProjectCapability).where(
            ProjectCapability.project_id == project.id,
            ProjectCapability.capability_key == "project_specialized_workspaces",
        ))
        assert capability is not None and capability.active
        capability.review_state = "rejected"

        resolve_project_architecture(
            db, project, semantic_capabilities=candidate, include_registry_components=False
        )
        db.flush()
        assert capability.active is False
        assert capability.review_state == "rejected"
        assert all(node["id"] != capability.id for node in project_graph(db, project.id)["nodes"])
        assert reconcile_project_capability_decisions(db, project.id) == ()
    engine.dispose()


def test_reanalysis_deactivates_decisions_removed_from_capability_proposal():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Revised capability proposal")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="team workspace",
            title="Teams use a shared workspace",
            description="Team members share a workspace.",
            category="collaboration",
            status="confirmed",
            evidence=[],
            origin="client",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()
        proposal = {
            "key": "project_shared_workspace",
            "label": "Shared workspace",
            "description": "A project-specific shared area.",
            "requirement_ids": [requirement.id],
            "evidence": [],
            "provenance": "ai_inferred",
            "review_state": "required",
            "decision_proposals": ["Who can invite members?"],
        }
        resolve_project_architecture(
            db, project, semantic_capabilities=[proposal], include_registry_components=False
        )
        capability = db.scalar(select(ProjectCapability).where(
            ProjectCapability.project_id == project.id,
            ProjectCapability.capability_key == "project_shared_workspace",
        ))
        assert capability is not None
        capability.review_state = "approved"
        created = reconcile_project_capability_decisions(db, project.id)
        decision = db.get(Requirement, created[0])
        assert decision is not None and decision.applicability == "applicable"
        decision_id = decision.id

        proposal["decision_proposals"] = []
        resolve_project_architecture(
            db, project, semantic_capabilities=[proposal], include_registry_components=False
        )
        changed = reconcile_project_capability_decisions(db, project.id)

        assert capability.decision_proposals == []
        assert changed == (decision_id,)
        assert decision.applicability == "not_applicable"
    engine.dispose()


def test_accounts_capability_separates_account_need_from_sign_in_method():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Account method decision test")
        db.add(project)
        db.flush()
        db.add(Requirement(
            project_id=project.id,
            identity_key="user account",
            title="User accounts",
            description="People need an account.",
            category="accounts",
            status="confirmed",
            kind="decision",
            canonical_value="accounts_required",
            importance="medium",
            decision_owner="client",
            evidence=[{"quote": "Users need an account."}],
            origin="client",
            disposition="included",
            review_state="clear",
        ))
        db.flush()

        expansion = expand_capability_requirements(db, project.id)
        sign_in = db.scalar(select(Requirement).where(
            Requirement.project_id == project.id,
            Requirement.identity_key == "sign in method",
        ))

        assert "accounts" in expansion.active_capabilities
        assert sign_in is not None
        assert sign_in.kind == "decision"
        assert sign_in.status == "missing"
        assert sign_in.applicability == "applicable"

        questions = build_questions(
            AnalysisCandidate(),
            [{
                "id": sign_in.id,
                "identity_key": sign_in.identity_key,
                "title": sign_in.title,
                "status": sign_in.status,
                "applicability": sign_in.applicability,
                "disposition": sign_in.disposition,
                "importance": sign_in.importance,
            }],
            question_templates=[item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates],
        )
        assert questions[0]["text"] == "How should people sign in to their account?"
    engine.dispose()


def test_developer_owned_decisions_do_not_become_client_questions():
    from app.main import _questions_for_open_requirements

    candidate = AnalysisCandidate.model_validate({
        "requirements": [],
        "questions": [{
            "text": "Which database should the project use?",
            "related_titles": ["Database selection"],
        }],
    })
    requirements = [{
        "id": "database-decision",
        "identity_key": "database selection",
        "title": "Database selection",
        "status": "missing",
        "applicability": "applicable",
        "disposition": "included",
        "importance": "medium",
        "decision_owner": "developer",
    }]

    assert build_questions(candidate, requirements) == []
    developer_decision = Requirement(
        id="database-decision",
        project_id="project-1",
        identity_key="database selection",
        title="Database selection",
        description="Which database should the developer choose?",
        category="architecture",
        status="missing",
        kind="decision",
        importance="medium",
        decision_owner="developer",
        evidence=[],
        origin="rule_derived",
        disposition="included",
        review_state="clear",
    )
    existing_question = {
        "id": "database-question",
        "related_requirement_ids": ["database-decision"],
    }
    assert _questions_for_open_requirements([existing_question], [developer_decision]) == []


def test_paid_storage_expands_to_billing_and_storage_decisions_and_components():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Paid team storage")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="pay monthly for additional storage",
            title="Pay monthly for additional storage",
            description="Teams pay monthly to add storage.",
            category="commercial",
            status="confirmed",
            kind="requirement",
            importance="high",
            decision_owner="client",
            evidence=[{"source_id": "source-1", "quote": "pay monthly for additional storage", "verified": True}],
            origin="ai",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()

        expansion = expand_capability_requirements(db, project.id)
        decisions = {
            row.identity_key: row
            for row in db.scalars(select(Requirement).where(
                Requirement.project_id == project.id,
            )).all()
        }
        resolve_project_architecture(db, project, domain_keys=["general"])
        graph = project_graph(db, project.id)
        component_labels = {
            node["label"] for node in graph["nodes"] if node["type"] == "component"
        }

        assert {"recurring_billing", "storage_entitlements"}.issubset(
            set(expansion.active_capabilities)
        )
        assert decisions["billing collection method"].kind == "decision"
        assert decisions["billing collection method"].status == "missing"
        assert decisions["storage limit behavior"].kind == "decision"
        assert decisions["storage limit behavior"].status == "missing"
        assert "Recurring billing management" in component_labels
        assert "Storage allowance management" in component_labels
        blocking_decisions = {
            graph_node["label"]
            for blocker in graph["blockers"]
            if (graph_node := next(
                node for node in graph["nodes"] if node["id"] == blocker["requirement_id"]
            ))
        }
        assert {"Billing collection method", "Storage limit behavior"}.issubset(blocking_decisions)
    engine.dispose()


def test_activation_operators_use_three_valued_results():
    row = Requirement(
        project_id="p",
        identity_key="payment method",
        title="Payment method",
        description="",
        category="payments",
        status="confirmed",
        importance="medium",
        decision_owner="client",
        evidence=[],
        canonical_value=["online", "collection"],
        origin="client",
        disposition="included",
        review_state="clear",
    )
    decisions = {"payment method": row}

    assert _condition_value(
        ActivationCondition(
            decision_identity="payment method", operator="contains", value="online"
        ),
        decisions,
    ) is True
    assert _condition_value(
        ActivationCondition(
            decision_identity="payment method", operator="all_of", value=["online", "collection"]
        ),
        decisions,
    ) is True
    assert _condition_value(
        ActivationCondition(decision_identity="unknown decision", operator="known"),
        decisions,
    ) is False


def test_gap_targets_are_derived_from_capability_patterns_and_exclusions():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Pay monthly for additional storage",
                "status": "confirmed",
                "evidence": [{"quote": "pay monthly for additional storage"}],
            },
            {
                "title": "Refund handling",
                "status": "missing",
                "kind": "decision",
            },
        ],
        "capabilities": [
            {
                "key": "recurring_billing",
                "label": "Recurring billing",
                "description": "Charge for storage every billing cycle.",
                "registry_key": "recurring_billing",
                "supporting_requirement_titles": ["Pay monthly for additional storage"],
                "evidence": [{"quote": "pay monthly for additional storage"}],
            }
        ],
    })

    targets = candidate_gap_targets(candidate)

    assert targets
    capability_targets = [target for target in targets if target["capability_key"]]
    assert all(target["capability_key"] == "recurring_billing" for target in capability_targets)
    assert all(target["reason"].startswith("The Recurring billing capability") for target in capability_targets)
    assert any(target["missing_decision_identity"] for target in targets)


def test_project_specific_capabilities_can_target_their_own_missing_decisions():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Track water readings",
                "status": "confirmed",
                "evidence": [{"quote": "track water readings"}],
            }
        ],
        "capabilities": [
            {
                "key": "aquarium_compatibility",
                "label": "Fish compatibility guidance",
                "description": "Help aquarium owners assess species compatibility.",
                "supporting_requirement_titles": ["Track water readings"],
                "unresolved_decisions": [
                    "compatibility information source",
                    "unsafe combination warning behavior",
                ],
                "evidence": [{"quote": "track water readings"}],
            }
        ],
    })

    targets = candidate_gap_targets(candidate)

    capability_targets = [target for target in targets if target["capability_key"]]
    assert len(capability_targets) == 2
    assert all(target["dimension"] == "project_specific_decision" for target in capability_targets)
    assert {target["missing_decision_identity"] for target in capability_targets} == {
        "compatibility information source",
        "unsafe combination warning behavior",
    }


def test_gap_targets_include_reviewed_registry_pattern_when_candidate_omits_capability():
    source = "Customers can pay online."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Online payments",
                "status": "confirmed",
                "description": "Customers can pay online.",
                "evidence": [{"quote": "pay online"}],
            }
        ]
    })

    targets = candidate_gap_targets(candidate, source)

    assert targets
    capability_targets = [item for item in targets if item["capability_key"]]
    assert {item["capability_key"] for item in capability_targets} == {"online_payments"}
    assert all(item["supporting_requirement_titles"] == ["Online payments"] for item in capability_targets)


def test_gap_targets_do_not_derive_registry_pattern_from_unverified_or_excluded_claims():
    source = "I do not want online payments."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Online payments",
                "status": "confirmed",
                "disposition": "excluded",
                "evidence": [{"quote": "online payment integration"}],
            },
            {
                "title": "Pay online",
                "status": "confirmed",
                "evidence": [{"quote": "This quote is not in the source."}],
            },
            {
                "title": "Online payments",
                "status": "confirmed",
                "evidence": [{"quote": "This quote is not in the source either."}],
            },
        ]
    })

    assert candidate_gap_targets(candidate, source) == []


def test_unmapped_high_impact_coverage_gaps_are_investigated_without_becoming_requirements():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Edit images",
                "status": "confirmed",
                "evidence": [{"quote": "edit images"}],
            }
        ],
        "capabilities": [
            {
                "key": "image_editing",
                "registry_key": "image_editing",
                "label": "Image editing",
                "description": "Users edit images.",
                "supporting_requirement_titles": ["Edit images"],
                "evidence": [{"quote": "edit images"}],
            }
        ],
    })

    targets = candidate_gap_targets(candidate, "Users should edit images.")

    assert {item["dimension"] for item in targets} == {"contextual_breadth", "requirement_depth"}
    assert "business rules and constraints" in targets[0]["requirement_investigation"]["dimensions"]
    assert all(item["missing_decision_identity"] is None for item in targets)
    assert all(
        "do not create a feature or question" in item["reason"]
        for item in targets if item["capability_key"]
    )


def test_workflow_details_remove_covered_dimensions_from_gap_investigation():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Edit images",
                "status": "confirmed",
                "evidence": [{"quote": "edit images"}],
            }
        ],
        "workflows": [
            {
                "key": "edit_image",
                "actor": "User",
                "goal": "Edit an image",
                "steps": ["Select an image", "Edit the image", "Save the result"],
                "related_requirement_titles": ["Edit images"],
                "failure_scenarios": ["The image format is unsupported."],
                "acceptance_criteria": ["The edited image can be saved."],
                "evidence": [{"quote": "edit images"}],
            }
        ],
        "capabilities": [
            {
                "key": "image_editing",
                "registry_key": "image_editing",
                "label": "Image editing",
                "description": "Users edit images.",
                "supporting_requirement_titles": ["Edit images"],
                "evidence": [{"quote": "edit images"}],
            }
        ],
    })

    targets = candidate_gap_targets(candidate, "Users should edit images.")

    assert {item["dimension"] for item in targets} == {"contextual_breadth", "requirement_depth"}
    assert "dependencies on other requirements or decisions" in targets[0]["requirement_investigation"]["dimensions"]


def test_gap_investigation_skips_semantic_capability_without_source_backed_support():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Edit images",
                "status": "confirmed",
                "evidence": [{"quote": "Users should edit images."}],
            }
        ],
        "capabilities": [
            {
                "key": "image_editing",
                "registry_key": "image_editing",
                "label": "Image editing",
                "description": "Users edit images.",
                "supporting_requirement_titles": ["Edit images"],
                "evidence": [{"quote": "The user should have an easy experience."}],
            }
        ],
    })

    assert candidate_gap_targets(
        candidate,
        "The user should have an easy experience.",
    ) == []


def test_negated_source_quote_does_not_seed_registered_or_semantic_capability_targets():
    source = "I do not want image editing in this version."
    requirement_only = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Image editing",
                "status": "confirmed",
                "disposition": "included",
                "evidence": [{"quote": "image editing"}],
            }
        ]
    })
    explicit_capability = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Project scope",
                "status": "confirmed",
                "evidence": [{"quote": "I do not want image editing in this version."}],
            }
        ],
        "capabilities": [
            {
                "key": "image_editing",
                "registry_key": "image_editing",
                "label": "Image editing",
                "description": "Users edit images.",
                "supporting_requirement_titles": ["Project scope"],
                "evidence": [{"quote": "I do not want image editing in this version."}],
            }
        ],
    })

    assert candidate_gap_targets(requirement_only, source) == []
    assert candidate_gap_targets(explicit_capability, source) == []


def test_supplemental_merge_does_not_overwrite_first_pass_or_duplicate_candidates():
    initial = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Inventory updates", "status": "confirmed", "description": "Manual corrections."}
        ]
    })
    supplemental = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Inventory updates", "status": "unclear", "description": "Different wording."},
            {
                "title": "Correction approval",
                "status": "missing",
                "kind": "decision",
                "description": "Determine who can approve stock corrections.",
            },
        ]
    })

    merged = merge_supplemental_candidate(initial, supplemental)

    assert len(merged.requirements) == 2
    assert merged.requirements[0].description == "Manual corrections."
    assert merged.requirements[1].title == "Correction approval"


def test_supplemental_merge_replaces_generic_question_for_same_decision():
    initial = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Order confirmation method",
            "status": "unclear",
            "kind": "decision",
        }],
        "questions": [{
            "text": "How should orders be confirmed?",
            "internal_intent": "Confirm whether bakery staff need to review each order",
            "related_titles": ["Order confirmation method", "Pickup date selection"],
        }]
    })
    supplemental = AnalysisCandidate.model_validate({
        "questions": [{
            "text": "Should a custom cake request reserve the pickup date immediately, or only after the bakery accepts the order?",
            "internal_intent": "Clarify order confirmation workflow",
            "related_titles": ["Order confirmation method"],
            "priority": "high",
            "why_it_matters": "This determines whether a requested date is held before staff accept the order.",
        }]
    })

    merged = merge_supplemental_candidate(initial, supplemental)

    assert len(merged.questions) == 1
    assert "reserve the pickup date" in merged.questions[0].text
    assert merged.questions[0].related_titles == [
        "Order confirmation method", "Pickup date selection"
    ]


def test_supplemental_merge_does_not_replace_contextual_question_with_longer_generic_text():
    initial = AnalysisCandidate.model_validate({
        "requirements": [{"title": "Room booking conflict", "status": "missing", "kind": "decision"}],
        "questions": [{
            "text": "When two bands request the same rehearsal room, who decides which band gets it?",
            "related_titles": ["Room booking conflict"],
        }],
    })
    supplemental = AnalysisCandidate.model_validate({
        "questions": [{
            "text": "What should be included in the process for handling all booking conflicts across the business?",
            "related_titles": ["Room booking conflict"],
        }],
    })

    merged = merge_supplemental_candidate(initial, supplemental)

    assert merged.questions[0].text == initial.questions[0].text


def test_supplemental_merge_repairs_goal_evidence_without_duplicating_goal():
    initial = AnalysisCandidate.model_validate({
        "goals": [{
            "key": "custom_order_requests",
            "description": "Enable customers to request custom cake orders.",
            "goal_type": "user",
            "evidence": [],
        }]
    })
    supplemental = AnalysisCandidate.model_validate({
        "goals": [{
            "key": "request_custom_cakes",
            "description": "Enable customers to request custom cake orders.",
            "goal_type": "user",
            "evidence": [{"quote": "request custom orders"}],
        }]
    })

    merged = merge_supplemental_candidate(
        initial, supplemental, "Customers can request custom orders."
    )

    assert len(merged.goals) == 1
    assert merged.goals[0].key == "custom_order_requests"
    assert merged.goals[0].evidence[0].quote == "request custom orders"


def test_supplemental_merge_enriches_existing_workflow_without_changing_its_key():
    initial = AnalysisCandidate.model_validate({
        "workflows": [{
            "key": "custom_order_request",
            "actor": "Customer",
            "goal": "Request a custom cake",
            "steps": ["Submit a custom cake request"],
            "related_requirement_titles": ["Custom order requests"],
            "evidence": [{"quote": "request custom orders"}],
        }]
    })
    supplemental = AnalysisCandidate.model_validate({
        "workflows": [{
            "key": "custom_order_request",
            "actor": "Customer",
            "goal": "Request a custom cake",
            "required_information": ["Cake size", "Flavor", "Pickup date"],
            "steps": ["Choose a pickup date", "Submit a custom cake request"],
            "business_rules": ["Pickup date availability needs to be checked"],
            "state_transitions": ["Request remains pending until bakery confirmation"],
            "related_requirement_titles": ["Custom order requests", "Pickup date selection"],
            "evidence": [{"quote": "Customers should choose a pickup date"}],
        }]
    })

    merged = merge_supplemental_candidate(
        initial,
        supplemental,
        "Customers can request custom orders. Customers should choose a pickup date.",
    )

    assert len(merged.workflows) == 1
    workflow = merged.workflows[0]
    assert workflow.key == "custom_order_request"
    assert workflow.required_information == ["Cake size", "Flavor", "Pickup date"]
    assert workflow.related_requirement_titles == ["Custom order requests", "Pickup date selection"]
    assert {item.quote for item in workflow.evidence} == {
        "request custom orders", "Customers should choose a pickup date"
    }


def test_quality_question_uses_only_source_supported_activities():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Browse Cakes", "status": "confirmed", "evidence": [{"quote": "browse cakes"}]},
            {"title": "Request Custom Orders", "status": "confirmed", "evidence": [{"quote": "request custom orders"}]},
            {"title": "Pickup Date Selection", "status": "confirmed", "evidence": [{"quote": "choose a pickup date"}]},
            {"title": "Simple Design Preference", "status": "unclear", "kind": "decision"},
        ],
        "questions": [{
            "text": "What should feel especially simple for people to do in the app?",
            "internal_intent": "Identify which user task should feel especially simple.",
            "related_titles": ["Simple Design Preference"],
        }],
    })

    contextualized = contextualize_quality_questions(
        candidate,
        "People can browse cakes, request custom orders, and choose a pickup date. Keep the design simple.",
    )

    question = contextualized.questions[0]
    assert "browse cakes" in question.text.casefold()
    assert "request custom orders" in question.text.casefold()
    assert "choose pickup date" in question.text.casefold()
    assert question.text.index("Browse Cakes") < question.text.index("Request Custom Orders")
    assert question.text.index("Request Custom Orders") < question.text.index("Choose pickup date")
    assert question.question_type == "single_choice"
    assert question.priority == "medium"
    assert len(question.options) == 4
    assert question.options[-1]["value"] == "undecided"


def test_quality_question_uses_actions_from_combined_requirement_evidence():
    source = (
        "People can browse cakes and request custom orders. Customers choose a pickup date. "
        "Keep the design simple and easy to use."
    )
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Website for browsing and custom orders", "status": "confirmed",
             "evidence": [{"quote": "People can browse cakes and request custom orders."}]},
            {"title": "Pickup date selection", "status": "confirmed",
             "evidence": [{"quote": "Customers choose a pickup date."}]},
            {"title": "Design preferences", "status": "unclear", "kind": "decision",
             "evidence": [{"quote": "Keep the design simple and easy to use."}]},
        ],
        "questions": [{
            "text": "What should feel especially simple for people to do in the app?",
            "internal_intent": "Identify a priority customer task.",
            "related_titles": ["Design preferences"],
        }],
    })

    revised = contextualize_quality_questions(candidate, source)

    question = revised.questions[0]
    assert "browse cakes" in question.text.casefold()
    assert "request custom orders" in question.text.casefold()
    assert "choose pickup date" in question.text.casefold()
    assert question.priority == "medium"


def test_source_backed_responsibility_facts_keep_client_and_manager_roles_distinct():
    source = "I’ll provide cake photos, but my manager will update them."
    candidate = AnalysisCandidate.model_validate({"requirements": []})

    revised = add_source_backed_responsibility_facts(candidate, source)

    facts = {item.title: item for item in revised.requirements}
    assert "Client provides cake photos" in facts
    assert "Manager updates cake photos" in facts
    assert facts["Client provides cake photos"].evidence[0].quote == source
    assert facts["Manager updates cake photos"].evidence[0].quote == source


def test_source_backed_responsibility_expands_material_lists_and_reframes_answered_supply_question():
    source = "I will provide all the photographs, written content and logo."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Content responsibility",
            "description": "Who supplies and maintains website text and images.",
            "kind": "decision",
            "status": "missing",
            "evidence": [],
        }],
        "questions": [{
            "text": "Will you provide the website text and photos, or would you like help preparing them?",
            "related_titles": ["Content responsibility"],
        }],
    })

    revised = add_source_backed_responsibility_facts(candidate, source)

    facts = {item.title for item in revised.requirements}
    assert "Client provides all the photographs" in facts
    assert "Client provides written content" in facts
    assert "Client provides logo" in facts
    maintenance = next(item for item in revised.requirements if item.title == "Content maintenance after delivery")
    assert maintenance.status.value == "missing"
    assert revised.questions[0].related_titles == ["Content maintenance after delivery"]
    assert "maintain or update" in revised.questions[0].text.casefold()


def test_generated_quality_question_batch_is_contextualized_after_registry_slots():
    candidate = AnalysisCandidate.model_validate({"requirements": []})
    requirements = [
        {"id": "browse", "title": "Browse Cakes", "status": "confirmed", "disposition": "included", "evidence": [{"quote": "browse cakes"}]},
        {"id": "order", "title": "Request Custom Orders", "status": "confirmed", "disposition": "included", "evidence": [{"quote": "request custom orders"}]},
        {"id": "pickup", "title": "Pickup Date Selection", "status": "confirmed", "disposition": "included", "evidence": [{"quote": "choose a pickup date"}]},
        {"id": "simple", "title": "Design preferences", "status": "unclear", "disposition": "uncertain", "evidence": [{"quote": "Keep the design simple"}]},
    ]
    questions = [{
        "id": "simple-question",
        "text": "What should feel especially simple for people to do in the app?",
        "why_it_matters": "A simple design helps users.",
        "priority": "high",
        "related_requirement_ids": ["simple"],
        "related_identity_keys": ["design preference"],
        "internal_intent": "Identify which task should feel especially simple.",
        "question_type": "short_text",
        "options": [],
        "help_text": "",
    }]

    contextualized = contextualize_question_batch(
        candidate,
        questions,
        requirements,
        "People can browse cakes, request custom orders, and choose a pickup date. Keep the design simple.",
    )

    assert "Browse Cakes" in contextualized[0]["text"]
    assert contextualized[0]["related_requirement_ids"] == ["simple"]
    assert contextualized[0]["question_type"] == "single_choice"
    assert contextualized[0]["options"][-1] == {
        "label": "I’m not sure yet", "value": "undecided"
    }


def test_supplemental_capability_collision_merges_support_without_duplicate_key():
    initial = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Track water readings",
            "status": "confirmed",
            "evidence": [{"quote": "track water readings"}],
        }],
        "capabilities": [{
            "key": "water_monitoring",
            "label": "Water monitoring",
            "description": "Track readings for each aquarium.",
            "supporting_requirement_titles": ["Track water readings"],
            "evidence": [{"quote": "track water readings"}],
            "origin": "explicit",
        }],
    })
    supplemental = AnalysisCandidate.model_validate({
        "capabilities": [{
            "key": "water_monitoring",
            "label": "Aquarium parameter monitoring",
            "description": "Monitor values and compare them with owner-set ranges.",
            "supporting_requirement_titles": ["Compare readings with set ranges"],
            "related_user_activities": ["Review out-of-range readings"],
            "unresolved_decisions": ["How should out-of-range readings be shown?"],
            "evidence": [{"quote": "show whether readings are moving outside the ranges they set"}],
            "origin": "inferred",
        }],
    })

    merged = merge_supplemental_candidate(initial, supplemental)

    assert len(merged.capabilities) == 1
    capability = merged.capabilities[0]
    assert capability.description == "Track readings for each aquarium."
    assert capability.origin == "explicit"
    assert capability.supporting_requirement_titles == [
        "Track water readings", "Compare readings with set ranges"
    ]
    assert capability.unresolved_decisions == ["How should out-of-range readings be shown?"]
    assert {item.quote for item in capability.evidence} == {
        "track water readings",
        "show whether readings are moving outside the ranges they set",
    }


def test_targeted_gap_pass_adds_only_new_candidates_and_preserves_first_pass(monkeypatch):
    from app.main import _run_targeted_gap_investigation

    initial = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Online payment",
                "status": "confirmed",
                "description": "Customers pay online.",
                "evidence": [{"quote": "pay online"}],
            }
        ],
        "capabilities": [
            {
                "key": "online_payments",
                "registry_key": "online_payments",
                "label": "Online payments",
                "description": "Customers pay online.",
                "supporting_requirement_titles": ["Online payment"],
                "evidence": [{"quote": "pay online"}],
            }
        ],
    })
    supplemental = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Online payment",
                "status": "unclear",
                "description": "Incorrectly rewritten candidate.",
                "evidence": [{"quote": "pay online"}],
            },
            {
                "title": "Payment failure handling",
                "status": "missing",
                "kind": "decision",
                "description": "Determine what customers see if payment fails.",
            },
        ]
    })

    async def fake_investigation(*_args):
        return supplemental, "test-model", 10, 5, 9, 1

    monkeypatch.setattr("app.main.investigate_gaps_with_gemini", fake_investigation)
    merged, metadata, input_tokens, output_tokens, latency = asyncio.run(
        _run_targeted_gap_investigation("Customers can pay online.", initial, {})
    )

    assert metadata["status"] == "completed"
    assert metadata["provider_requests"] == 1
    assert metadata["supplemental_count"] == 1
    assert merged.requirements[0].description == "Customers pay online."
    assert merged.requirements[1].title == "Payment failure handling"
    assert (input_tokens, output_tokens, latency) == (10, 5, 9)


def test_targeted_gap_failure_preserves_first_pass_and_reports_incomplete(monkeypatch):
    from app.ai.provider import ProviderFailure
    from app.main import _run_targeted_gap_investigation

    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Online payment",
                "status": "confirmed",
                "evidence": [{"quote": "pay online"}],
            }
        ],
        "capabilities": [
            {
                "key": "online_payments",
                "registry_key": "online_payments",
                "label": "Online payments",
                "description": "Customers pay online.",
                "supporting_requirement_titles": ["Online payment"],
                "evidence": [{"quote": "pay online"}],
            }
        ],
    })

    async def failed_investigation(*_args):
        raise ProviderFailure("temporary", attempts=2)

    monkeypatch.setattr("app.main.investigate_gaps_with_gemini", failed_investigation)
    result, metadata, *_ = asyncio.run(
        _run_targeted_gap_investigation("Customers can pay online.", candidate, {})
    )

    assert result == candidate
    assert metadata["status"] == "failed"
    assert metadata["error_type"] == "ProviderFailure"
    assert metadata["provider_requests"] == 2


def test_inapplicable_or_conditional_parent_does_not_reuse_stale_canonical_value():
    decision = Requirement(
        project_id="p", identity_key="payment method", title="Payment method", description="",
        category="payments", status="confirmed", applicability="conditional", importance="high",
        decision_owner="client", evidence=[], canonical_value="online", origin="client",
        disposition="included", review_state="clear",
    )
    condition = ActivationCondition(
        decision_identity="payment method", operator="equals", value="online"
    )
    decisions = {"payment method": decision}
    assert _condition_value(condition, decisions) is None
    decision.applicability = "not_applicable"
    assert _condition_value(condition, decisions) is False


def test_explicitly_excluded_requirement_never_supports_a_lexical_capability(monkeypatch):
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Excluded capability")
        db.add(project)
        db.flush()
        row = Requirement(
            project_id=project.id, identity_key="online payment", title="Online payment",
            description="", category="payments", status="confirmed", applicability="conditional",
            importance="medium", decision_owner="client",
            evidence=[{"quote": "online payments"}], origin="client",
            disposition="excluded", review_state="clear",
        )
        db.add(row)
        db.flush()
        monkeypatch.setattr(
            "app.services.discovery.CAPABILITY_REGISTRY",
            SimpleNamespace(capabilities=[SimpleNamespace(
                key="online_payment", label="Online payment", aliases=["online payment"],
                activation_mode="all", activation_conditions=[],
                generated_requirement_slots=[SimpleNamespace(
                    identity="provider choice", title="Provider choice", description="",
                    category="payments", importance="medium", decision_owner="client",
                )],
            )]),
        )
        result = expand_capability_requirements(db, project.id)
        assert "online_payment" not in result.active_capabilities
        assert db.scalar(select(Requirement).where(
            Requirement.project_id == project.id,
            Requirement.identity_key == "provider choice",
        )) is None
    engine.dispose()


def test_shared_derived_slot_uses_all_current_supporters_independent_of_registry_order(monkeypatch):
    def module(key, decision_identity):
        return SimpleNamespace(
            key=key,
            label=key.replace("_", " "),
            aliases=[],
            activation_mode="all",
            activation_conditions=[ActivationCondition(
                decision_identity=decision_identity, operator="equals", value="yes"
            )],
            generated_requirement_slots=[SimpleNamespace(
                identity="shared delivery preference", title="Delivery preference",
                description="How the item is delivered.", category="delivery",
                importance="medium", decision_owner="client",
            )],
        )

    first = module("courier_delivery", "courier option")
    second = module("store_collection", "collection option")
    engine = _database()
    results = []
    for order in ((first, second), (second, first)):
        monkeypatch.setattr(
            "app.services.discovery.CAPABILITY_REGISTRY",
            SimpleNamespace(capabilities=list(order)),
        )
        with Session(engine) as db:
            project = Project(name="Composed delivery test")
            db.add(project)
            db.flush()
            for identity, value in (("courier option", "yes"), ("collection option", "no")):
                db.add(Requirement(
                    project_id=project.id, identity_key=identity, title=identity.title(),
                    description="", category="delivery", status="confirmed", importance="medium",
                    decision_owner="client", evidence=[], canonical_value=value, origin="client",
                    disposition="included", review_state="clear",
                ))
            db.flush()
            expand_capability_requirements(db, project.id)
            slot = db.scalar(select(Requirement).where(
                Requirement.project_id == project.id,
                Requirement.identity_key == "shared delivery preference",
            ))
            results.append((slot.applicability, slot.active_parent_capability_keys, slot.parent_capability_keys))
            parent_by_identity = {
                row.identity_key: row
                for row in db.scalars(select(Requirement).where(Requirement.project_id == project.id)).all()
            }
            parent_by_identity["collection option"].canonical_value = "yes"
            expand_capability_requirements(db, project.id)
            assert slot.active_parent_capability_keys == ["courier_delivery", "store_collection"]
            slot.status = "confirmed"
            slot.canonical_value = "weekly_schedule"
            parent_by_identity["courier option"].canonical_value = "no"
            expand_capability_requirements(db, project.id)
            assert slot.applicability == "applicable"
            assert slot.active_parent_capability_keys == ["store_collection"]
            assert slot.status == "confirmed" and slot.canonical_value == "weekly_schedule"
            parent_by_identity["collection option"].canonical_value = "no"
            expand_capability_requirements(db, project.id)
            assert slot.applicability == "not_applicable"
            assert slot.active_parent_capability_keys == []
            assert slot.parent_capability_keys == ["courier_delivery", "store_collection"]
            parent_by_identity["courier option"].canonical_value = "yes"
            expand_capability_requirements(db, project.id)
            assert slot.applicability == "applicable"
            assert slot.status == "confirmed" and slot.canonical_value == "weekly_schedule"
            db.commit()

    assert results[0] == results[1]
    assert results[0] == (
        "applicable", ["courier_delivery"], ["courier_delivery"]
    )
    engine.dispose()


def test_partial_activation_conditions_preserve_any_vs_all_semantics(monkeypatch):
    condition = ActivationCondition(
        decision_identity="known setting", operator="equals", value="yes"
    )
    missing_condition = ActivationCondition(
        decision_identity="future setting", operator="equals", value="yes"
    )
    shared_slot = SimpleNamespace(
        identity="conditional follow-up", title="Conditional follow-up",
        description="A follow-up decision.", category="general", importance="medium",
        decision_owner="client",
    )

    def capability(mode):
        return SimpleNamespace(
            key=f"mode_{mode}", label=f"Mode {mode}", aliases=[], activation_mode=mode,
            activation_conditions=[condition, missing_condition],
            generated_requirement_slots=[shared_slot],
        )

    engine = _database()
    with Session(engine) as db:
        project = Project(name="Partial activation conditions")
        db.add(project)
        db.flush()
        decision = Requirement(
            project_id=project.id, identity_key="known setting", title="Known setting",
            description="", category="general", status="confirmed", importance="medium",
            decision_owner="client", evidence=[], canonical_value="yes", origin="client",
            disposition="included", review_state="clear",
        )
        db.add(decision)
        db.flush()
        monkeypatch.setattr(
            "app.services.discovery.CAPABILITY_REGISTRY",
            SimpleNamespace(capabilities=[capability("any"), capability("all")]),
        )

        result = expand_capability_requirements(db, project.id)
        derived = db.scalar(select(Requirement).where(
            Requirement.project_id == project.id,
            Requirement.identity_key == "conditional follow up",
        ))
        assert result.active_capabilities == ("mode_any",)
        assert derived.applicability == "applicable"
    engine.dispose()


def test_explicit_capability_evidence_activates_only_its_own_reviewed_followups():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Description to image test")
        db.add(project)
        db.flush()
        quote = "describe a sticker and have the app create it"
        requirement = Requirement(
            project_id=project.id,
            identity_key="sticker generation",
            title="Sticker generation",
            description="Create stickers from a written description.",
            category="creative",
            status="confirmed",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": quote}],
            origin="ai",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()

        result = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "image_generation" in (row.parent_capability_keys or [])
        ]

        assert "image_generation" in result.active_capabilities
        assert {row.identity_key for row in children} == {
            "generated image style",
            "review generated image",
        }
        assert all(row.applicability == "applicable" for row in children)
        assert all(row.parent_requirement_ids == [requirement.id] for row in children)
    engine.dispose()


def test_manual_sticker_editing_activates_plain_language_followups_only_when_selected():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Manual sticker workflow test")
        db.add(project)
        db.flush()
        decision = Requirement(
            project_id=project.id,
            identity_key="image editing approach",
            title="Image editing approach",
            description="How people create stickers.",
            category="creative",
            status="missing",
            importance="high",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
        db.add(decision)
        db.flush()

        conditional = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "manual_image_editing" in (row.parent_capability_keys or [])
        ]
        assert "manual_image_editing" not in conditional.active_capabilities
        assert {row.identity_key for row in children} == {
            "sticker editing tool",
            "sticker saving behavior",
        }
        assert all(row.applicability == "conditional" for row in children)

        decision.status = "confirmed"
        decision.canonical_value = "manual_editing"
        decision.description = "People upload and manually edit images."
        applicable = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "manual_image_editing" in (row.parent_capability_keys or [])
        ]
        assert "manual_image_editing" in applicable.active_capabilities
        assert all(row.applicability == "applicable" for row in children)

        question_rows = [
            {
                "id": row.id,
                "title": row.title,
                "description": row.description,
                "category": row.category,
                "identity_key": row.identity_key,
                "status": row.status,
                "applicability": row.applicability,
                "importance": row.importance,
                "disposition": row.disposition,
            }
            for row in children
        ]
        questions = build_questions(
            AnalysisCandidate(),
            question_rows,
            question_templates=[
                item.model_dump(mode="json")
                for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
        )
        assert {question["text"] for question in questions} == {
            "What should people be able to change when they edit a sticker?",
            "After someone finishes a sticker, where should they be able to find it?",
        }
        assert next(q for q in questions if q["question_type"] == "multiple_choice")["options"]

        stable_ids = {row.identity_key: row.id for row in children}
        decision.canonical_value = "generated_from_description"
        expand_capability_requirements(db, project.id)
        inactive = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if row.identity_key in stable_ids
        ]
        assert {row.identity_key: row.id for row in inactive} == stable_ids
        assert all(row.applicability == "not_applicable" for row in inactive)
    engine.dispose()


def test_explicitly_excluded_capability_does_not_activate_generation_component_rules():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="No generation test")
        db.add(project)
        db.flush()
        db.add(Requirement(
            project_id=project.id,
            identity_key="sticker generation",
            title="Sticker generation",
            description="Do not generate stickers from a written description.",
            category="creative",
            status="confirmed",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": "do not generate stickers from a written description"}],
            origin="ai",
            disposition="excluded",
            review_state="clear",
        ))
        db.flush()

        result = expand_capability_requirements(db, project.id)
        derived = db.scalars(
            select(Requirement).where(Requirement.project_id == project.id)
        ).all()

        assert "image_generation" not in result.active_capabilities
        assert len(derived) == 1
    engine.dispose()


def test_conditional_decisions_can_be_asked_without_inflating_readiness():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Conditional readiness test")
        db.add(project)
        db.flush()
        _decision(db, project, None, status="missing")
        expand_capability_requirements(db, project.id)
        children = _children(db, project)
        question_rows = [
            {
                "id": row.id,
                "title": row.title,
                "description": row.description,
                "category": row.category,
                "identity_key": row.identity_key,
                "status": row.status,
                "applicability": row.applicability,
                "importance": row.importance,
                "disposition": row.disposition,
            }
            for row in children
        ]
        questions = build_questions(
            AnalysisCandidate(),
            question_rows,
            question_templates=[
                item.model_dump(mode="json")
                for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
        )
        readiness = project_readiness(db, project)

        conditional_ids = {row.id for row in children if row.applicability == "conditional"}
        assert questions
        assert all(set(question["related_requirement_ids"]) <= conditional_ids for question in questions)
        assert all("confirm whether this applies" in question["help_text"] for question in questions)
        assert readiness["requirement_completeness"] == 0.0
        assert readiness["architecture_readiness"] is None
        assert readiness["development_ready"] is False
    engine.dispose()


def test_unfamiliar_capability_gets_depth_targets_without_registry_definition():
    candidate = AnalysisCandidate.model_validate({
        'requirements': [{'title': 'Analyze sediment layers', 'status': 'confirmed', 'evidence': [{'quote': 'analyze sediment layers'}]}],
        'capabilities': [{'key': 'sediment_analysis', 'label': 'Sediment analysis', 'description': 'Interpret measured sediment layers.', 'supporting_requirement_titles': ['Analyze sediment layers'], 'evidence': [{'quote': 'analyze sediment layers'}]}],
    })
    targets = candidate_gap_targets(candidate, 'Scientists analyze sediment layers.')
    assert [item['dimension'] for item in targets] == ['contextual_breadth', 'requirement_depth']
    investigation = targets[0]['requirement_investigation']
    assert 'information the actor must provide' in investigation['dimensions']
    assert 'dependencies on other requirements or decisions' in investigation['dimensions']
    assert 'specific client question' in investigation['output_instruction']


def test_sparse_supported_extraction_gets_breadth_check_without_inventing_requirements():
    candidate = AnalysisCandidate.model_validate({'requirements': [{
        'title': 'Public exhibition information', 'status': 'confirmed',
        'evidence': [{'quote': 'publish exhibition information'}],
    }]})
    targets = candidate_gap_targets(candidate, 'The museum wants to publish exhibition information.')
    assert [item['dimension'] for item in targets] == ['contextual_breadth', 'requirement_depth']
    assert targets[1]['requirement_investigation']['focus_requirement'] == 'Public exhibition information'
    assert len(candidate.requirements) == 1


def test_unverified_first_pass_has_explicit_bounded_evidence_recovery_target():
    candidate = AnalysisCandidate.model_validate({'requirements': [{
        'title': 'Bakery website', 'status': 'confirmed', 'evidence': [],
    }]})
    targets = candidate_gap_targets(candidate, 'A bakery needs a website to show its cakes.')
    assert [t['dimension'] for t in targets] == ['source_validation']


def test_requirement_investigation_target_flags_source_stated_material_responsibilities():
    source = "I will provide cake photos, but the manager will update them. I already have a logo and mascot."
    targets = candidate_gap_targets(AnalysisCandidate(), source)

    assert len(targets) == 1
    investigation = targets[0]["requirement_investigation"]
    assert investigation["responsibility_source_excerpts"] == [
        "I will provide cake photos, but the manager will update them."
    ]
    assert "supplies the initial material" in investigation["responsibility_check"]
    assert investigation["existing_resource_source_excerpts"] == ["I already have a logo and mascot."]
    assert "does not establish" in investigation["resource_check"]


def test_composite_evidence_does_not_make_a_separate_confirmed_requirement_unsupported():
    source = "Customers should choose a pickup date, though I’m not sure whether orders should be confirmed automatically."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Pickup date selection",
                "status": "confirmed",
                "evidence": [{"quote": source}],
            },
            {
                "title": "Order confirmation mechanism",
                "status": "unclear",
                "kind": "decision",
                "evidence": [{"quote": source}],
            },
        ]
    })

    targets = candidate_gap_targets(candidate, source)

    assert all(target["dimension"] != "source_validation" for target in targets)
    assert any(
        "Pickup date selection"
        in target.get("requirement_investigation", {}).get("examine_each", [])
        for target in targets
    )


def test_co_stated_time_selection_and_confirmation_adds_reviewable_dependency_question():
    source = (
        "Customers should choose a pickup date, though I’m not sure whether orders "
        "should be confirmed automatically."
    )
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Pickup date selection",
                "status": "confirmed",
                "evidence": [{"quote": "Customers should choose a pickup date"}],
            },
            {
                "title": "Order confirmation method",
                "status": "unclear",
                "kind": "decision",
                "evidence": [{"quote": "orders should be confirmed automatically"}],
            },
        ],
        "questions": [{
            "text": "Should orders be confirmed automatically?",
            "internal_intent": "Clarify order confirmation method.",
            "related_titles": ["Order confirmation method"],
        }],
    })

    revised = add_time_selection_confirmation_dependency(candidate, source)

    assert len(revised.requirements) == 3
    assert revised.requirements[-1].title.casefold() == "pickup date reservation timing"
    assert "selected pickup date" in revised.questions[-1].text
    assert "held when the order request is submitted" in revised.questions[-1].text
    assert revised.questions[-1].related_titles == [
        "Pickup date selection", "Order confirmation method", "Pickup Date reservation timing"
    ]
    repeated = add_time_selection_confirmation_dependency(revised, source)
    assert len(repeated.questions) == len(revised.questions)


def test_time_selection_dependency_is_not_added_when_source_decisions_are_separate():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Choose an appointment time", "status": "confirmed", "evidence": [{"quote": "choose an appointment time"}]},
            {"title": "Order confirmation", "status": "unclear", "kind": "decision", "evidence": [{"quote": "orders may need confirmation"}]},
        ]
    })
    source = "Customers choose an appointment time. Separately, orders may need confirmation."

    revised = add_time_selection_confirmation_dependency(candidate, source)

    assert len(revised.requirements) == 2


def test_material_decision_questions_are_evidence_linked_and_repeatable():
    cases = [
        (
            "Customers can book a table for dinner.",
            "Table bookings",
            "booking allow for",
        ),
        (
            "Managers review and approve stock adjustments.",
            "Stock adjustment approval",
            "rejects it",
        ),
        (
            "The research workspace lets colleagues mention one another in notes.",
            "Colleague mentions in research notes",
            "notify them",
        ),
        (
            "Two temperature probes can disagree in the incubator.",
            "Temperature probe disagreement",
            "count as a disagreement",
        ),
    ]
    for source, title, expected_question in cases:
        candidate = AnalysisCandidate.model_validate({
            "requirements": [{
                "title": title,
                "status": "confirmed",
                "evidence": [{"quote": source}],
            }],
        })

        revised = add_material_decision_questions(candidate, source)
        repeated = add_material_decision_questions(revised, source)

        assert any(expected_question in question.text for question in revised.questions)
        assert len(repeated.questions) == len(revised.questions)
        decision = next(item for item in revised.requirements if item.status == "missing")
        assert decision.evidence == []
        assert decision.kind == "decision"
        assert title in revised.questions[-1].related_titles


def test_material_decision_question_is_suppressed_when_source_answers_it():
    source = "Customers book a table and enter the party size and preferred time."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Table bookings",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }],
    })

    revised = add_material_decision_questions(candidate, source)

    assert not any("party size" in question.text.casefold() for question in revised.questions)


def test_material_decision_fallback_deduplicates_equivalent_model_question():
    source = "Managers review and approve stock adjustments."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Stock adjustment approval",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }],
        "questions": [{
            "text": "What happens if a manager rejects the requested adjustment?",
            "internal_intent": "Clarify rejected approval behavior.",
        }],
    })

    revised = add_material_decision_questions(candidate, source)

    assert len(revised.questions) == 1
    assert len(revised.requirements) == 1


def test_requirement_investigation_adds_request_inputs_and_date_availability_decisions():
    source = "Customers request custom orders and choose a pickup date."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Custom order requests",
                "status": "confirmed",
                "evidence": [{"quote": "request custom orders"}],
            },
            {
                "title": "Pickup date selection",
                "status": "confirmed",
                "evidence": [{"quote": "choose a pickup date"}],
            },
        ]
    })

    revised = add_requirement_input_and_availability_questions(candidate, source)

    assert len(revised.requirements) == 4
    assert any("information requirements" in item.title.casefold() for item in revised.requirements)
    assert any("availability rules" in item.title.casefold() for item in revised.requirements)
    assert any("information should customers provide" in item.text for item in revised.questions)
    assert any("which pickup date options are available" in item.text.casefold() for item in revised.questions)


def test_requirement_investigation_does_not_duplicate_existing_order_detail_question():
    source = "Customers can request custom orders."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Browse cakes and request custom orders",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }, {
            "title": "Custom cake specifications",
            "status": "missing",
            "kind": "decision",
        }],
        "questions": [{
            "text": "What specific details or fields should customers provide when submitting a custom cake request?",
            "related_titles": ["Custom cake specifications"],
        }],
    })

    revised = add_requirement_input_and_availability_questions(candidate, source)

    assert len(revised.questions) == 1
    assert len(revised.requirements) == 2


def test_existing_resource_availability_produces_optional_use_question_not_a_requirement():
    source = "I already have a logo and fox mascot."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Existing logo and fox mascot",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }]
    })

    revised = add_requirement_input_and_availability_questions(candidate, source)

    assert revised.requirements[0].status == "confirmed"
    assert revised.requirements[1].status == "missing"
    assert revised.requirements[1].title.casefold() == "logo and fox mascot intended use"
    assert revised.questions[0].text == (
        "Where, if anywhere, would you like the existing logo and fox mascot to be used?"
    )


def test_existing_resource_question_is_reworded_and_linked_to_decision():
    source = "I already have a logo and fox mascot."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Existing logo and fox mascot",
                "status": "confirmed",
                "evidence": [{"quote": source}],
            },
            {
                "title": "Brand asset placement",
                "status": "missing",
                "kind": "decision",
            },
        ],
        "questions": [{
            "text": "What should be included in existing logo and fox mascot available?",
            "internal_intent": "Clarify brand use.",
            "related_titles": ["Brand asset placement"],
        }],
    })

    revised = add_requirement_input_and_availability_questions(candidate, source)

    assert len(revised.questions) == 1
    assert revised.questions[0].text == (
        "Where, if anywhere, would you like the existing logo and fox mascot to be used?"
    )
    assert "Existing logo and fox mascot" in revised.questions[0].related_titles
    assert "Brand asset placement" in revised.questions[0].related_titles


def test_confirmed_asset_use_inference_is_reconciled_as_asset_availability_fact():
    source = "I already have a logo and fox mascot."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Use existing brand assets",
            "description": "Incorporate the logo and fox mascot into the design.",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }]
    })

    accepted, review = verify_requirements(candidate, "source-1", source)

    fact = next(item for item in accepted if item["title"] == "Existing logo and fox mascot available")
    assert fact["status"] == "confirmed"
    assert "incorporate" not in fact["description"].casefold()
    assert any("does not ask for them to be used" in item["reason"] for item in review)


def test_unclear_asset_availability_is_confirmed_as_fact_and_usage_stays_unresolved():
    source = "I already have a logo and fox mascot."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Existing logo and fox mascot available",
            "description": "Existing logo and mascot availability.",
            "status": "unclear",
            "evidence": [{"quote": source}],
        }]
    })

    accepted, _ = verify_requirements(candidate, "source-1", source)

    fact = next(item for item in accepted if item["title"] == "Existing logo and fox mascot available")
    decision = next(item for item in accepted if item["title"].casefold().endswith("intended use"))
    assert fact["status"] == "confirmed"
    assert fact["kind"] == "requirement"
    assert decision["status"] == "missing"
    assert decision["evidence"] == []
    generated = build_questions(candidate, accepted)
    assert any(
        question["text"] == "Where, if anywhere, would you like the existing logo and fox mascot to be used?"
        for question in generated
    )


def test_asset_question_keeps_unresolved_link_when_old_interpretation_maps_to_fact():
    candidate = AnalysisCandidate.model_validate({
        "questions": [{
            "text": "Where, if anywhere, would you like the existing logo to be used?",
            "related_titles": ["Use existing logo", "Logo intended use"],
        }],
    })
    requirements = [
        {"id": "fact", "title": "Existing logo available", "identity_key": "existing logo available",
         "status": "confirmed", "disposition": "included", "decision_owner": "client", "importance": "medium"},
        {"id": "decision", "title": "Logo intended use", "identity_key": "logo intended use",
         "status": "missing", "disposition": "included", "decision_owner": "client", "importance": "medium"},
    ]

    questions = build_questions(
        candidate, requirements,
        {"use existing logo": "fact"},
    )

    assert len(questions) == 1
    assert questions[0]["related_requirement_ids"] == ["decision"]


def test_explicit_resource_usage_request_does_not_create_a_duplicate_usage_question():
    source = "I have a logo and want to use it on the homepage."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Use the logo on the homepage",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }]
    })

    revised = add_requirement_input_and_availability_questions(candidate, source)

    assert len(revised.requirements) == 1
    assert revised.questions == []


def test_unrequested_manager_access_mechanism_is_developer_owned_and_not_asked():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Manager photo update access method",
                "status": "missing",
                "kind": "decision",
                "decision_owner": "client",
            },
            {
                "title": "Manager content maintenance",
                "status": "confirmed",
                "evidence": [{"quote": "My manager will update cake photos"}],
            },
        ],
        "questions": [{
            "text": "How should your manager access the website to update cake photos?",
            "internal_intent": "Determine manager authentication or access mechanism.",
            "related_titles": ["Manager photo update access method"],
        }],
        "capabilities": [{
            "key": "content_management",
            "label": "Content management",
            "description": "Allow the manager to update cake photos.",
            "supporting_requirement_titles": ["Manager content maintenance"],
            "unresolved_decisions": ["Manager photo update access method"],
            "evidence": [{"quote": "My manager will update cake photos"}],
        }],
    })
    source = "My manager will update cake photos."

    assigned = assign_implementation_decision_owners(candidate, source)
    targets = candidate_gap_targets(assigned, source)

    access = next(item for item in assigned.requirements if item.title == "Manager photo update access method")
    assert access.decision_owner == "developer"
    assert all("access the website" not in item.text for item in assigned.questions)
    assert all(
        item.get("missing_decision_identity") != "Manager photo update access method"
        for item in targets
    )


def test_supplemental_quote_can_repair_absent_evidence_without_overwriting_description():
    initial = AnalysisCandidate.model_validate({'requirements': [{
        'title': 'Show cakes', 'description': 'The bakery showcases its cakes.', 'status': 'confirmed',
    }]})
    extra = AnalysisCandidate.model_validate({'requirements': [{
        'title': 'Show cakes', 'description': 'A replacement description.', 'status': 'confirmed',
        'evidence': [{'quote': 'show its cakes'}],
    }]})
    merged = merge_supplemental_candidate(initial, extra)
    assert len(merged.requirements) == 1
    assert merged.requirements[0].description == initial.requirements[0].description
    assert merged.requirements[0].evidence[0].quote == 'show its cakes'


def test_failed_supplemental_merge_preserves_first_pass_and_usage(monkeypatch):
    import asyncio

    from app.main import _run_targeted_gap_investigation

    candidate = AnalysisCandidate.model_validate({'requirements': [{
        'title': 'Publish exhibition information', 'status': 'confirmed',
        'evidence': [{'quote': 'publish exhibition information'}],
    }]})

    async def supplemental(*_args):
        return AnalysisCandidate(), 'test-model', 10, 5, 20, 1

    def invalid_merge(*_args):
        raise ValueError('Consolidated candidate exceeds the schema limits.')

    monkeypatch.setattr('app.main.investigate_gaps_with_gemini', supplemental)
    monkeypatch.setattr('app.main.merge_supplemental_candidate', invalid_merge)
    result, metadata, inputs, outputs, latency = asyncio.run(_run_targeted_gap_investigation(
        'The museum wants to publish exhibition information.', candidate, {},
    ))
    assert result is candidate
    assert metadata['status'] == 'failed'
    assert metadata['provider_requests'] == 1
    assert (inputs, outputs, latency) == (10, 5, 20)


def test_existing_unresolved_record_does_not_suppress_depth_investigation():
    candidate = AnalysisCandidate.model_validate({
        'requirements': [
            {'title': 'Shared research notes', 'status': 'confirmed', 'evidence': [{'quote': 'share research notes'}]},
            {'title': 'Invitation responsibility', 'kind': 'decision', 'status': 'missing'},
        ],
        'capabilities': [{
            'key': 'research_collaboration', 'label': 'Research collaboration',
            'description': 'Researchers share their work.',
            'supporting_requirement_titles': ['Shared research notes'],
            'unresolved_decisions': ['Invitation responsibility'],
            'evidence': [{'quote': 'share research notes'}],
        }],
    })
    targets = candidate_gap_targets(candidate, 'Researchers share research notes.')
    assert any(t['missing_decision_identity'] == 'Invitation responsibility' for t in targets)

def test_multi_target_question_is_narrowed_to_the_decision_named_in_its_wording():
    titles = ["Treatment consent", "Archive release permission"]
    rows = [
        {"id": title, "title": title, "identity_key": title.casefold(),
         "status": "missing", "importance": "high", "decision_owner": "client",
         "disposition": "uncertain"}
        for title in titles
    ]
    candidate = AnalysisCandidate.model_validate({"questions": [{
        "text": "Who may release a restoration record?", "related_titles": titles,
    }]})
    questions = build_questions(candidate, rows)
    assert [q["related_requirement_ids"] for q in questions] == [["Archive release permission"]]


def test_legacy_museum_loan_question_rejects_two_targets_before_writing():
    import pytest

    from app.services.public_questionnaire import apply_questionnaire_response

    question = SimpleNamespace(related_requirement_ids=["loan-duration", "insurance-owner"])
    with pytest.raises(ValueError, match="one decision target"):
        apply_questionnaire_response(
            None, None, None, None, {"loan": question},
            [SimpleNamespace(question_id="loan")], "submission", "Museum registrar",
        )


def test_freelance_transcriber_keeps_speaker_consent_separate_from_release_consent():
    titles = ["Speaker consent", "Release consent"]
    candidate = AnalysisCandidate.model_validate({"questions": [
        {"text": wording, "related_titles": [title]}
        for title, wording in [(titles[0], "Who grants consent?"),
                               (titles[0], "Whose permission is required?"),
                               (titles[1], "Who grants consent?")]
    ]})
    rows = [{"id": title, "title": title, "identity_key": title.lower(),
             "status": "missing", "disposition": "uncertain", "importance": "high"}
            for title in titles]
    questions = build_questions(candidate, rows)
    assert sorted(q["related_requirement_ids"] for q in questions) == sorted([t] for t in titles)


def test_supplemental_review_withdraws_unsupported_claim_and_unifies_missing_decisions():
    source = "Our group owns a card index."
    initial = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Digitize the index", "status": "confirmed", "evidence": [{"quote": source}]},
            *[{"title": title, "status": "missing", "kind": "decision"}
              for title in ("Approve requests", "Permission to authorize")],
        ],
        "questions": [{"text": "Who can authorize a request?", "related_titles": ["Permission to authorize"]}],
    })
    review = AnalysisCandidate.model_validate({
        "unsupported_claim_titles": ["Digitize the index"],
        "decision_aliases": [{"duplicate_title": "Permission to authorize", "keep_title": "Approve requests"}],
        "requirements": [{"title": "Existing card index", "status": "confirmed", "evidence": [{"quote": source}]}],
    })
    result = merge_supplemental_candidate(initial, review, source)
    assert {item.title for item in result.requirements} == {"Existing card index", "Approve requests"}
    assert result.questions[0].related_titles == ["Approve requests"]


def test_supplemental_decision_suffix_dedup_preserves_distinct_choices():
    from app.services.discovery import merge_supplemental_candidate

    initial = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Booking confirmation behavior", "status": "missing", "kind": "decision"},
            {"title": "Order payment method", "status": "missing", "kind": "decision"},
            {"title": "Order payment timing", "status": "missing", "kind": "decision"},
        ],
        "questions": [{
            "text": "Should a booking be confirmed immediately or reviewed first?",
            "related_titles": ["Booking confirmation behavior"],
            "internal_intent": "Determine booking confirmation behavior.",
        }],
    })
    supplemental = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Booking confirmation process", "status": "missing", "kind": "decision"},
        ],
        "questions": [{
            "text": "Should room bookings be confirmed automatically upon selection, or do they require approval from the receptionist?",
            "related_titles": ["Booking confirmation process"],
            "internal_intent": "Determine the booking confirmation process.",
        }],
    })

    result = merge_supplemental_candidate(
        initial,
        supplemental,
        "Musicians book rehearsal rooms, and a receptionist currently approves each booking.",
    )

    titles = [item.title for item in result.requirements]
    assert titles.count("Booking confirmation behavior") == 1
    assert "Booking confirmation process" not in titles
    assert {"Order payment method", "Order payment timing"} <= set(titles)
    assert len(result.questions) == 1
    assert result.questions[0].related_titles == ["Booking confirmation behavior"]
    assert "room bookings" in result.questions[0].text.casefold()
    assert "receptionist" in result.questions[0].text.casefold()


def test_supplemental_booking_alias_reuses_existing_decision_without_losing_context():
    initial = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Appointment booking capacity",
            "description": "Determine whether a room can be booked by only one band at a time or if shared or concurrent bookings are allowed.",
            "category": "scheduling",
            "status": "missing",
            "kind": "decision",
        }],
    })
    supplemental = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Room booking capacity",
            "description": "Determine whether each room can be booked by only one band at a time or if concurrent bookings are supported.",
            "category": "facility_management",
            "status": "missing",
            "kind": "decision",
        }],
        "questions": [{
            "text": "Can multiple bands book the same rehearsal room at once?",
            "related_titles": ["Room booking capacity"],
        }],
    })

    result = merge_supplemental_candidate(initial, supplemental)

    assert [item.title for item in result.requirements] == ["Appointment booking capacity"]
    assert result.questions[0].related_titles == ["Appointment booking capacity"]
    assert "rehearsal room" in result.questions[0].text


def test_supplemental_equivalent_decision_does_not_reopen_confirmed_choice():
    initial = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Booking confirmation behavior",
            "status": "confirmed",
            "kind": "decision",
            "canonical_value": "automatic",
        }],
    })
    supplemental = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Booking confirmation process",
            "status": "missing",
            "kind": "decision",
        }],
        "questions": [{
            "text": "Should room bookings be confirmed automatically or approved by staff?",
            "related_titles": ["Booking confirmation process"],
        }],
    })

    result = merge_supplemental_candidate(initial, supplemental)

    assert len(result.requirements) == 1
    assert result.requirements[0].title == "Booking confirmation behavior"
    assert result.requirements[0].status.value == "confirmed"
    assert result.requirements[0].canonical_value == "automatic"


def test_registry_expansion_reuses_equivalent_open_decision_instead_of_adding_slot():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Room booking decision identity")
        db.add(project)
        db.flush()
        db.add(Requirement(
            project_id=project.id,
            identity_key="room booking",
            title="Room booking",
            description="Musicians book a rehearsal room.",
            category="scheduling",
            status="confirmed",
            kind="requirement",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": "Musicians should be able to book a room."}],
            origin="client",
            disposition="included",
            review_state="clear",
        ))
        existing = Requirement(
            project_id=project.id,
            identity_key="booking confirmation proces",
            title="Booking confirmation process",
            description="Determine whether bookings are confirmed automatically or reviewed.",
            category="scheduling",
            status="missing",
            kind="decision",
            importance="high",
            decision_owner="client",
            evidence=[],
            origin="ai_suggested",
            disposition="uncertain",
            review_state="clear",
        )
        db.add(existing)
        db.flush()

        expand_capability_requirements(db, project.id)

        confirmation_decisions = db.scalars(
            select(Requirement).where(
                Requirement.project_id == project.id,
                Requirement.kind == "decision",
                Requirement.title.like("%confirmation%"),
            )
        ).all()
        assert [row.id for row in confirmation_decisions] == [existing.id]
        assert existing.title == "Booking confirmation process"
    engine.dispose()


def test_breadth_plan_visits_shared_unfamiliar_proposals_once_and_keeps_unclear_roots():
    from app.services.discovery import breadth_exploration_plan
    source = "Track resonance measurements. Make calibration easy. Do not include accounts."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Resonance measurements", "status": "confirmed", "evidence": [{"quote": "Track resonance measurements."}]},
            {"title": "Calibration", "status": "unclear", "evidence": [{"quote": "Make calibration easy."}]},
            {"title": "Accounts", "status": "confirmed", "disposition": "excluded", "evidence": [{"quote": "Do not include accounts."}]},
            {"title": "Measurement format", "kind": "decision", "status": "confirmed", "evidence": [{"quote": "Track resonance measurements."}]},
        ],
        "capabilities": [{"key": "resonance", "label": "Resonance capture", "description": "Capture instrument readings.",
            "supporting_requirement_titles": ["Resonance measurements", "Calibration"],
            "unresolved_decisions": ["Calibration limits", "Measurement format", "Accounts"]}],
    })
    before = candidate.model_dump()
    plan = breadth_exploration_plan(candidate, source)
    assert [n["label"] for n in plan["layers"][0]][:2] == ["Resonance measurements", "Calibration"]
    assert len(plan["layers"][1]) == 1
    assert len(plan["layers"][1][0]["parent_ids"]) == 2
    assert [n["label"] for n in plan["layers"][2]] == ["Calibration limits"]
    assert candidate.model_dump() == before
    assert "breadth_first_exploration" in next(t for t in candidate_gap_targets(candidate, source)
                                             if t["target_id"] == "project_context:breadth")


def test_breadth_plan_bounds_independent_roots_before_proposals():
    from app.services.discovery import breadth_exploration_plan
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{"title": f"Activity {i}", "status": "unclear", "evidence": [{"quote": "Requested work"}]} for i in range(55)],
    })
    plan = breadth_exploration_plan(candidate, "Requested work")
    assert plan["visited_count"] == 48
    assert plan["truncated"]
    assert len(plan["layers"][0]) == 48
    assert plan["layers"][1:] == [[], []]


def test_breadth_plan_explores_all_proposals_before_shared_decisions_and_skips_owned_branches():
    from app.services.discovery import breadth_exploration_plan
    source = "Track measurements."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Measurements", "status": "confirmed", "evidence": [{"quote": source}]},
            {"title": "Storage choice", "kind": "decision", "status": "missing", "decision_owner": "developer"},
            {"title": "Reviewed format", "kind": "decision", "status": "confirmed", "evidence": [{"quote": source}]},
        ],
        "capabilities": [
            {"key": f"capture_{i}", "label": f"Capture {i}", "description": "Capture measurements.",
             "supporting_requirement_titles": ["Measurements"],
             "unresolved_decisions": ["Review responsibility", "Storage choice", "Reviewed format"]}
            for i in range(3)
        ],
    })
    plan = breadth_exploration_plan(candidate, source)
    assert len(plan["layers"][1]) == 3
    assert len(plan["layers"][2]) == 1
    assert len(plan["layers"][2][0]["parent_ids"]) == 3
    candidate.capabilities.extend([
        item.model_copy(update={"key": f"extra_{i}"}) for i, item in enumerate(candidate.capabilities * 20)
    ])
    bounded = breadth_exploration_plan(candidate, source)
    assert bounded["visited_count"] == 48
    assert bounded["layers"][2] == []


def test_ambiguous_multi_decision_question_is_not_guessed_from_word_overlap():
    initial = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Specific editing tools scope", "kind": "decision", "status": "missing"},
        ]
    })
    supplemental = AnalysisCandidate.model_validate({
        "requirements": [{"title": "Video export format and quality", "kind": "decision", "status": "missing"}],
        "questions": [{
            "text": "What video file formats and export resolutions must the application support?",
            "related_titles": ["Video export format and quality", "Specific editing tools scope"],
        }],
    })
    merged = merge_supplemental_candidate(initial, supplemental)
    assert merged.questions == []
    assert {item.title for item in merged.requirements} == {
        "Specific editing tools scope", "Video export format and quality"
    }


def test_supplemental_investigation_assessments_survive_candidate_merge():
    initial = AnalysisCandidate()
    supplemental = AnalysisCandidate.model_validate({
        "investigation_assessments": [{
            "activity": "Order review",
            "concern": "Price acceptance",
            "status": "unresolved",
            "unknown": "Whether the customer must accept the quote.",
            "impact": "Determines whether work may begin.",
            "decision_title": "Customer price acceptance",
            "question": "Must customers accept the quoted price before work begins?",
        }],
    })
    merged = merge_supplemental_candidate(initial, supplemental)
    assert len(merged.investigation_assessments) == 1
    assert merged.investigation_assessments[0].status == "unresolved"


def test_investigation_reports_remain_reviewable_and_validate_decision_links():
    from app.services.discovery import investigation_report
    targets = [{"supporting_requirement_titles": ["Review quotation"],
                "requirement_investigation": {
                    "focus_requirement": "Review quotation",
                    "investigation_lenses": ["state_transitions_and_handoffs"],
                }}]
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{"title": "Price acceptance", "kind": "decision", "status": "missing"}],
        "investigation_assessments": [{"activity": "Review quotation", "concern": "state_transitions_and_handoffs",
            "status": "unresolved", "unknown": "Whether the customer accepts first", "impact": "Controls production start",
            "decision_title": "Price acceptance"},
            {"activity": "Review quotation", "concern": "payment_gateway", "status": "answered"}]})
    report = investigation_report(candidate, targets)
    assert report["assessments"][0]["review_state"] == "required"
    assert len(report["validation_issues"]) == 1
    assert investigation_report(AnalysisCandidate(), targets)["status"] == "unassessed"
    assert investigation_report(AnalysisCandidate(), targets)["unassessed_activity_count"] == 1
    assert report["unassessed_concern_count"] == 0


def test_complete_unresolved_assessment_is_materialized_as_missing_decision_and_question():
    from app.services.discovery import investigation_report, materialize_unresolved_assessments

    targets = [{"supporting_requirement_titles": ["Shared spare parts"],
                "requirement_investigation": {
                    "focus_requirement": "Shared spare parts",
                    "investigation_lenses": ["state_transitions_and_handoffs"],
                }}]
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{"title": "Shared spare parts", "status": "confirmed",
                          "evidence": [{"quote": "Technicians share parts from their vans."}]}],
        "investigation_assessments": [{
            "activity": "Shared spare parts",
            "concern": "state_transitions_and_handoffs",
            "status": "unresolved",
            "unknown": "Whether a part is reserved while a quotation awaits approval.",
            "impact": "Another technician could use the part before the repair is approved.",
            "decision_title": "Spare part reservation timing",
            "question": "Should a spare part be reserved while the customer is deciding whether to approve the repair?",
        }],
    })

    result, promoted = materialize_unresolved_assessments(candidate, targets)

    decision = next(item for item in result.requirements
                    if item.title == "Spare part reservation timing")
    assert decision.kind == "decision"
    assert decision.status == "missing"
    assert decision.evidence == []
    assert result.questions[0].related_titles == [decision.title]
    assert "reserved" in result.questions[0].text
    assert promoted == 2
    report = investigation_report(result, targets)
    assert report["assessments"][0]["status"] == "unresolved"


def test_unlinked_or_incomplete_unresolved_assessment_cannot_create_project_state():
    from app.services.discovery import materialize_unresolved_assessments

    targets = [{"supporting_requirement_titles": ["Repair visit"],
                "requirement_investigation": {
                    "focus_requirement": "Repair visit",
                    "investigation_lenses": ["exceptions_and_recovery"],
                }}]
    candidate = AnalysisCandidate.model_validate({
        "investigation_assessments": [
            {"activity": "Unrelated topic", "concern": "exceptions_and_recovery",
             "status": "unresolved", "unknown": "Unknown", "impact": "Changes scope",
             "decision_title": "Unrelated decision", "question": "Should this be included?"},
            {"activity": "Repair visit", "concern": "exceptions_and_recovery",
             "status": "unresolved", "unknown": "Unknown", "impact": "Changes scope",
             "decision_title": "Incomplete decision"},
        ]
    })

    result, promoted = materialize_unresolved_assessments(candidate, targets)

    assert promoted == 0
    assert result.requirements == []
    assert result.questions == []


def test_targeted_assessment_recovers_unsupported_unclear_decision():
    from app.engines import build_questions, verify_requirements
    from app.services.discovery import materialize_unresolved_assessments

    source = "Technicians share parts from their vans."
    targets = [{"supporting_requirement_titles": ["Shared spare parts"],
                "requirement_investigation": {
                    "focus_requirement": "Shared spare parts",
                    "investigation_lenses": ["state_transitions_and_handoffs"],
                }}]
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Shared spare parts", "status": "confirmed", "evidence": [{"quote": source}]},
            {"title": "Spare part reservation timing", "status": "unclear", "kind": "decision"},
        ],
        "investigation_assessments": [{
            "activity": "Shared spare parts", "concern": "state_transitions_and_handoffs",
            "status": "unresolved", "unknown": "When parts are reserved.",
            "impact": "Parts may be double booked.", "decision_title": "Spare part reservation timing",
            "question": "When should a spare part be reserved?",
        }],
    })
    recovered, _ = materialize_unresolved_assessments(candidate, targets)
    accepted, _ = verify_requirements(recovered, "source", source)
    for row in accepted:
        row["id"] = row["identity_key"]
    questions = build_questions(recovered, accepted)
    assert any(row["title"] == "Spare part reservation timing" and row["status"] == "missing"
               and not row["evidence"] for row in accepted)
    assert [q["text"] for q in questions] == ["When should a spare part be reserved?"]


def test_explicit_assessment_maps_question_to_one_decision_without_word_guessing():
    initial = AnalysisCandidate.model_validate({"requirements": [
        {"title": "Release scope", "kind": "decision", "status": "missing"},
        {"title": "Revision acceptance", "kind": "decision", "status": "missing"}]})
    supplemental = AnalysisCandidate.model_validate({
        "questions": [{"text": "Who must accept a revised request before work resumes?",
                       "related_titles": ["Release scope", "Revision acceptance"]}],
        "investigation_assessments": [{"activity": "Review request", "concern": "Changed approval",
            "status": "unresolved", "unknown": "Who approves the revision", "impact": "Controls resumption",
            "decision_title": "Revision acceptance", "question": "Who must accept a revised request before work resumes?"}]})
    result = merge_supplemental_candidate(initial, supplemental)
    assert result.questions[0].related_titles == ["Revision acceptance"]


def test_discovery_targets_retain_twenty_source_activities_for_depth_investigation():
    source = " ".join(f"Customers can perform activity number {index}." for index in range(20))
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": f"Activity number {index}", "status": "confirmed",
             "evidence": [{"quote": f"activity number {index}"}]}
            for index in range(20)
        ]
    })

    targets = candidate_gap_targets(candidate, source)
    depth_targets = [target for target in targets if target["dimension"] == "requirement_depth"]

    assert len(depth_targets) == 20
    lenses = depth_targets[0]["requirement_investigation"]["investigation_lenses"]
    assert "actors_and_responsibilities" in lenses
    assert "exceptions_and_recovery" in lenses


def test_breadth_plan_adds_design_lens_only_when_project_context_supports_it():
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Logo availability", "status": "confirmed",
             "evidence": [{"quote": "I already have a fox mascot and logo."}]},
            {"title": "Order request", "status": "confirmed",
             "evidence": [{"quote": "Customers can submit custom orders."}]},
        ]
    })

    plan = breadth_exploration_plan(candidate, "I already have a fox mascot and logo. Customers can submit custom orders.")
    nodes = {node["label"]: node for layer in plan["layers"] for node in layer}

    assert "design_assets_and_content" in nodes["Logo availability"]["investigation_lenses"]
    assert "design_assets_and_content" not in nodes["Order request"]["investigation_lenses"]


def test_gap_target_gives_supplemental_pass_activity_relationship_and_lifecycle_map():
    source = (
        "Customers request a plant for pickup. Staff update availability in person. "
        "The nursery confirms requests."
    )
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": "Customer plant requests",
                "status": "confirmed",
                "evidence": [{"quote": "Customers request a plant for pickup."}],
            },
            {
                "title": "In-person availability updates",
                "status": "confirmed",
                "evidence": [{"quote": "Staff update availability in person."}],
            },
            {
                "title": "Request confirmation",
                "status": "confirmed",
                "evidence": [{"quote": "The nursery confirms requests."}],
            },
        ],
        "workflows": [{
            "key": "plant_pickup_request",
            "actor": "Customer",
            "goal": "Request a plant for pickup",
            "steps": ["Choose a plant", "Request pickup"],
            "related_requirement_titles": ["Customer plant requests"],
            "evidence": [{"quote": "Customers request a plant for pickup."}],
        }],
    })

    breadth = next(
        target for target in candidate_gap_targets(candidate, source)
        if target["target_id"] == "project_context:breadth"
    )
    review = breadth["relationship_and_lifecycle_review"]
    activities = {item["activity"]: item for item in review["activities"]}

    assert set(activities) == {
        "Customer plant requests", "In-person availability updates", "Request confirmation"
    }
    assert len(review["interaction_pairs"]) == 3
    assert any(
        set(pair["activities"]) == {"Customer plant requests", "In-person availability updates"}
        for pair in review["interaction_pairs"]
    )
    assert "Request a plant for pickup" in activities["Customer plant requests"]["related_proposals"]
    assert [item["activity"] for item in review["scenario_simulation"]["main_activity_order"]] == [
        "Customer plant requests", "In-person availability updates", "Request confirmation"
    ]
    assert {item["activity"] for item in breadth["assessment_target_catalog"]} == set(activities)
    assert all(item["concerns"] for item in breadth["assessment_target_catalog"])
    assert "replay every change" in review["scenario_simulation"]["instruction"]
    assert "independently answerable consequence" in review["scenario_simulation"]["instruction"]
    assert any("state change" in item for item in review["compare_activities_for"])
    assert any("dependency" in item for item in review["compare_activities_for"])
    assert any("invalidation" in item for item in review["compare_activities_for"])
    assert any("concurrency" in item for item in review["compare_activities_for"])
    assert any("ownership" in item for item in review["compare_activities_for"])
    assert "handoff and expected outcome" in review["trace_each_relevant_activity_through"]
    assert "who decides or acts next" in review["consequence_chain"][2]
    assert "Do not infer a feature" in review["coverage_rule"]


def test_large_project_relationship_map_covers_each_activity_within_pair_budget():
    source = " ".join(f"Teams perform activity {index}." for index in range(12))
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {
                "title": f"Activity {index}",
                "status": "confirmed",
                "evidence": [{"quote": f"activity {index}"}],
            }
            for index in range(12)
        ]
    })

    breadth = next(
        target for target in candidate_gap_targets(candidate, source)
        if target["target_id"] == "project_context:breadth"
    )
    review = breadth["relationship_and_lifecycle_review"]
    pairs = review["interaction_pairs"]

    assert len(pairs) == 24
    assert review["potential_interaction_pair_count"] == 66
    assert review["interaction_pairs_truncated"] is True
    represented = {activity for pair in pairs for activity in pair["activities"]}
    assert {f"Activity {index}" for index in range(12)} <= represented



def test_source_statement_audit_keeps_unrepresented_clauses_in_compound_sentence():
    source = (
        "The designer reviews each upload, customers may change quantity after approving the quote, "
        "or a printing material may become unavailable."
    )
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Designer file review",
            "status": "confirmed",
            "evidence": [{"quote": "The designer reviews each upload"}],
        }]
    })

    breadth = next(
        target for target in candidate_gap_targets(candidate, source)
        if target["target_id"] == "project_context:breadth"
    )
    statements = breadth["source_statement_coverage"]["statements"]
    compound = next(
        item for item in statements if "customers may change quantity" in item["source_statement"]
    )

    assert compound["source_statement"] == source
    assert compound["evidence_linked_requirements"] == [{
        "requirement_title": "Designer file review",
        "requirement_status": "confirmed",
        "matched_quotes": ["The designer reviews each upload"],
    }]
    assert "may cover only part" in breadth["source_statement_coverage"]["instruction"]
    assert compound["statement_id"] == "source_statement:1"

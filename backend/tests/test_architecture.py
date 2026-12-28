import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.ai.provider import analysis_response_schema
from app.database import Base
from app.engines import requirement_identity
from app.models import (
    ArchitectureComponent,
    ClarificationQuestion,
    Project,
    ProjectCapability,
    ProjectRelationship,
    ProjectWorkflow,
    QuestionnaireDraft,
    Requirement,
)
from app.schemas import AnalysisCandidate
from app.services.architecture import (
    project_graph,
    resolve_project_architecture,
    verify_architecture_candidates,
)
from app.services.capabilities import verify_capability_candidates
from app.services.readiness import project_readiness


def test_project_graph_propagates_hard_blockers_downstream_with_paths():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Dependency propagation")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="storage decision",
            title="Storage decision",
            description="Where shared work should be saved.",
            category="data",
            status="missing",
            importance="high",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()
        components = [
            ArchitectureComponent(
                project_id=project.id,
                component_key=f"component_{letter}",
                label=f"Component {letter.upper()}",
                description="Test component.",
            )
            for letter in "abc"
        ]
        db.add(requirement)
        db.add_all(components)
        db.flush()
        draft = QuestionnaireDraft(project_id=project.id, project_revision=1, revision=1)
        db.add(draft)
        db.flush()
        db.add(ClarificationQuestion(
            draft_id=draft.id,
            stable_key="storage-recovery",
            internal_intent="Resolve storage recovery behavior.",
            text="Should saved work return when someone changes devices?",
            why_it_matters="This determines whether records need to be available across devices.",
            question_type="single_choice",
            options=[],
            help_text="",
            priority="high",
            related_requirement_ids=[requirement.id],
            position=0,
            active=True,
        ))
        db.add(ProjectRelationship(
            project_id=project.id,
            source_type="requirement",
            source_id=requirement.id,
            target_type="component",
            target_id=components[0].id,
            relationship_type="blocks",
            blocking=True,
            explanation="Resolve the storage decision before finalizing Component A.",
        ))
        db.add_all([
            ProjectRelationship(
                project_id=project.id,
                source_type="component",
                source_id=components[index].id,
                target_type="component",
                target_id=components[index + 1].id,
                relationship_type="depends_on",
                blocking=False,
                explanation="The downstream component requires its prerequisite.",
            )
            for index in range(2)
        ])
        db.flush()

        graph = project_graph(db, project.id)
        blockers_by_component = {item["component_id"]: item for item in graph["blockers"]}
        assert set(blockers_by_component) == {component.id for component in components}
        assert blockers_by_component[components[2].id]["dependency_path"] == [
            component.id for component in components
        ]
        assert "Component C" in blockers_by_component[components[2].id]["explanation"]
        assert blockers_by_component[components[2].id]["questions"] == [{
            "id": db.scalar(select(ClarificationQuestion.id)),
            "text": "Should saved work return when someone changes devices?",
        }]
        node_status = {node["id"]: node["status"] for node in graph["nodes"]}
        assert all(node_status[component.id] == "blocked" for component in components)
        assert all(
            node["readiness_status"] == "blocked" and node["review_status"] == "proposed"
            for node in graph["nodes"] if node["type"] == "component"
        )
    engine.dispose()


def test_semantic_capability_proposal_is_evidence_linked_and_persisted_as_reviewable():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Shared workspace product")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="teams create shared workspaces",
            title="Teams create shared workspaces",
            description="Small teams can create shared workspaces.",
            category="collaboration",
            status="confirmed",
            kind="requirement",
            evidence=[{
                "source_id": "source-1",
                "quote": "Small teams can create shared workspaces",
                "verified": True,
            }],
            origin="ai",
            disposition="included",
        )
        db.add(requirement)
        db.flush()
        candidate = AnalysisCandidate.model_validate({
            "requirements": [{
                "title": "Teams create shared workspaces",
                "description": "Small teams can create shared workspaces.",
                "category": "collaboration",
                "status": "confirmed",
                "evidence": [{"quote": "Small teams can create shared workspaces"}],
            }],
            "capabilities": [{
                "key": "shared_workspace_management",
                "label": "Shared workspace management",
                "description": "Create and manage shared spaces for small teams.",
                "supporting_requirement_titles": ["Teams create shared workspaces"],
                "evidence": [{"quote": "Small teams can create shared workspaces"}],
                "origin": "explicit",
            }]
        })
        verified, review = verify_capability_candidates(
            candidate,
            "source-1",
            "Small teams can create shared workspaces.",
            {requirement_identity("Teams create shared workspaces"): requirement.id},
        )

        assert review == []
        assert verified[0]["key"] == "project_shared_workspace_management"
        assert verified[0]["requirement_ids"] == [requirement.id]
        assert verified[0]["review_state"] == "required"

        resolve_project_architecture(
            db,
            project,
            domain_keys=["general"],
            semantic_capabilities=verified,
        )
        db.flush()
        persisted = db.scalar(
            select(ProjectCapability).where(
                ProjectCapability.project_id == project.id,
                ProjectCapability.capability_key == "project_shared_workspace_management",
            )
        )
        graph = project_graph(db, project.id)

        assert persisted is not None
        assert persisted.active is True
        assert persisted.provenance == "ai_explicit"
        assert persisted.review_state == "required"
        node = next(item for item in graph["nodes"] if item["id"] == persisted.id)
        assert node["label"] == "Shared workspace management"
        assert node["review_status"] == "required"
        proposal = next(item for item in graph["nodes"]
                        if item["type"] == "component" and item["label"] == "Shared workspace management")
        assert proposal["review_status"] == "proposed"
        assert proposal["applicability"] == "conditional"
        assert persisted.review_state == "required"  # Showing a proposal does not approve it.
        assert any(
            edge["source"] == requirement.id and edge["target"] == persisted.id
            for edge in graph["edges"]
        )
    engine.dispose()


def test_semantic_capability_cannot_activate_from_an_explicitly_excluded_requirement():
    source = "We do not want online payments in the first version."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Online payments",
            "status": "confirmed",
            "disposition": "included",
            "evidence": [{"quote": "do not want online payments"}],
        }],
        "capabilities": [{
            "key": "online_payments",
            "label": "Online payments",
            "description": "Accept payments over the internet.",
            "registry_key": "online_payments",
            "supporting_requirement_titles": ["Online payments"],
            "evidence": [{"quote": "do not want online payments"}],
            "origin": "explicit",
        }],
    })

    verified, review = verify_capability_candidates(
        candidate,
        "source-1",
        source,
        {requirement_identity("Online payments"): "requirement-1"},
    )

    assert verified == []
    assert review
    assert "not persisted" in review[-1]["reason"]


def test_registered_capability_requires_source_support_for_its_meaning():
    source = "Customers should choose a pickup date."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Pickup date selection",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }],
        "capabilities": [{
            "key": "appointment_booking",
            "registry_key": "appointment_booking",
            "label": "Appointment booking",
            "description": "Let people reserve an available appointment time.",
            "supporting_requirement_titles": ["Pickup date selection"],
            "evidence": [{"quote": source}],
            "origin": "inferred",
        }],
    })

    verified, review = verify_capability_candidates(
        candidate,
        "source-1",
        source,
        {requirement_identity("Pickup date selection"): "requirement-1"},
    )

    assert len(verified) == 1
    assert verified[0]["key"] == "project_appointment_booking"
    assert verified[0]["label"] == "Pickup date selection"
    assert "appointment" not in verified[0]["description"].casefold()
    assert any("project-specific capability" in item["reason"] for item in review)


def test_existing_resource_does_not_support_a_required_usage_capability():
    source = "I already have a logo and fox mascot."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Existing brand materials",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }],
        "capabilities": [{
            "key": "brand_asset_usage",
            "label": "Brand asset use",
            "description": "Incorporate the logo and mascot into the design.",
            "supporting_requirement_titles": ["Existing brand materials"],
            "evidence": [{"quote": source}],
            "origin": "inferred",
        }],
    })

    verified, review = verify_capability_candidates(
        candidate,
        "source-1",
        source,
        {requirement_identity("Existing brand materials"): "requirement-1"},
    )

    assert verified == []
    assert any("does not request that it be used" in item["reason"] for item in review)


def test_component_blocker_uses_stable_requirement_identity_after_title_edit():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Edited decision title")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="supported mobile platform",
            title="Which phones should the first release support?",
            description="The client has not selected a platform.",
            category="platforms",
            status="missing",
            importance="high",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.add(Requirement(
            project_id=project.id, identity_key="mobile app", title="Mobile app",
            description="Build a mobile app.", category="interface", status="confirmed",
            kind="requirement", evidence=[{"quote": "Build a mobile app"}],
            origin="client_stated", disposition="included",
        ))
        db.flush()

        resolve_project_architecture(db, project, domain_keys=["mobile_application"])
        graph = project_graph(db, project.id)

        mobile = next(node for node in graph["nodes"] if node["label"] == "Mobile application")
        assert any(
            blocker["component_id"] == mobile["id"]
            and blocker["requirement_id"] == requirement.id
            for blocker in graph["blockers"]
        )
    engine.dispose()


def test_inactive_or_excluded_decisions_do_not_block_architecture():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Inactive blocker decision")
        db.add(project)
        db.flush()
        db.add(Requirement(
            project_id=project.id,
            identity_key="online payments",
            title="Online payments",
            description="Customers will pay online.",
            category="payments",
            status="confirmed",
            applicability="applicable",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": "pay online"}],
            origin="client_stated",
            disposition="included",
            review_state="clear",
        ))
        db.add_all([
            Requirement(
                project_id=project.id,
                identity_key="payment method",
                title="Payment method",
                description="Historical decision no longer applies.",
                category="payments",
                status="missing",
                applicability="not_applicable",
                importance="high",
                decision_owner="client",
                evidence=[],
                origin="rule_derived",
                disposition="included",
                review_state="clear",
            ),
            Requirement(
                project_id=project.id,
                identity_key="payment method",
                title="Payment method",
                description="An explicitly excluded decision.",
                category="payments",
                status="missing",
                applicability="applicable",
                importance="high",
                decision_owner="client",
                evidence=[],
                origin="rule_derived",
                disposition="excluded",
                review_state="clear",
            ),
        ])
        db.flush()

        resolve_project_architecture(db, project, domain_keys=["e_commerce"])
        graph = project_graph(db, project.id)
        payment_component = next(
            node for node in graph["nodes"] if node["label"] == "Payment processing"
        )
        assert payment_component["status"] == "awaiting_developer_review"
        assert payment_component["review_status"] == "proposed"
        payment_capability = next(
            node for node in graph["nodes"]
            if node["type"] == "capability" and node["label"] == "Online Payments"
        )
        assert payment_capability["status"] == "proposed"
        assert not any(
            blocker["component_id"] == payment_component["id"]
            and blocker["requirement_id"] in {row.id for row in db.scalars(select(Requirement)).all() if row.identity_key == "payment method"}
            for blocker in graph["blockers"]
        )
        component_row = db.get(ArchitectureComponent, payment_component["id"])
        component_row.status = "approved"
        assert not any(
            row.component_key == "api_server"
            for row in db.scalars(select(ArchitectureComponent).where(
                ArchitectureComponent.project_id == project.id
            )).all()
        )
        db.flush()
        ready_graph = project_graph(db, project.id)
        ready_component = next(
            node for node in ready_graph["nodes"] if node["id"] == payment_component["id"]
        )
        assert ready_component["status"] == "ready_to_develop"
        readiness = project_readiness(db, project)
        component_nodes = [node for node in ready_graph["nodes"] if node["type"] == "component"]
        expected_readiness = round(
            100 * sum(node["readiness_status"] == "ready_to_develop" for node in component_nodes)
            / len(component_nodes), 1
        )
        assert readiness["architecture_readiness"] == expected_readiness
        assert readiness["architecture_component_states"]["ready_to_develop"] == 1
        assert readiness["development_ready"] is False
    engine.dispose()


def test_conflicting_required_decision_blocks_custom_component():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Conflicting component decision")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="offline storage limit",
            title="Offline storage limit",
            description="The client gave incompatible answers about storage limits.",
            category="storage",
            status="confirmed",
            applicability="applicable",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": "save maps offline"}],
            origin="client_stated",
            disposition="conflicting",
            review_state="needs_review",
        )
        component = ArchitectureComponent(
            project_id=project.id,
            component_key="custom_offline_map_renderer",
            label="Offline map renderer",
            description="Displays saved map areas without internet access.",
            status="approved",
            provenance="ai",
            requirement_ids=[],
        )
        db.add_all([requirement, component])
        db.flush()
        db.add(ProjectRelationship(
            project_id=project.id,
            source_type="requirement",
            source_id=requirement.id,
            target_type="component",
            target_id=component.id,
            relationship_type="requires",
            blocking=False,
            explanation="Resolve storage limits before finalizing offline map behavior.",
            provenance="ai",
        ))
        db.flush()

        graph = project_graph(db, project.id)
        node = next(node for node in graph["nodes"] if node["id"] == component.id)
        assert node["readiness_status"] == "blocked"
        assert graph["blockers"][0]["requirement_id"] == requirement.id
    engine.dispose()


def test_custom_component_candidates_require_exact_evidence_and_project_requirements():
    candidate = AnalysisCandidate.model_validate({
        "architecture_components": [{
            "key": "offline_map_renderer",
            "label": "Offline map renderer",
            "description": "Displays downloaded map areas without an internet connection.",
            "category": "processing",
            "supporting_requirement_titles": ["Offline maps"],
            "required_decision_titles": ["Map download limits"],
            "dependencies": [{
                "component_key": "mobile_application",
                "relationship_type": "integrates_with",
                "explanation": "The map renderer is part of the mobile app experience.",
            }],
            "evidence": [{"quote": "download maps before travelling"}],
        }, {
            "key": "unsupported_exporter",
            "label": "Export service",
            "description": "Exports the requested project data to portable files.",
            "supporting_requirement_titles": ["Unknown title"],
            "evidence": [{"quote": "the client source says this"}],
        }],
    })
    mapping = {
        requirement_identity("Offline maps"): "requirement-offline-maps",
        requirement_identity("Map download limits"): "requirement-download-limits",
    }

    accepted, review = verify_architecture_candidates(
        candidate,
        "source-1",
        "The client wants to download maps before travelling.",
        mapping,
    )

    assert len(accepted) == 1
    assert accepted[0]["requirement_ids"] == ["requirement-offline-maps"]
    assert accepted[0]["required_decision_ids"] == ["requirement-download-limits"]
    assert accepted[0]["evidence"][0]["source_id"] == "source-1"
    assert any(item["title"] == "Export service" for item in review)


def test_unresolved_custom_dependencies_and_decisions_persist_as_component_issues():
    candidate = AnalysisCandidate.model_validate({
        "architecture_components": [{
            "key": "specialized_export",
            "label": "Specialized export processor",
            "description": "Produces the custom export format requested by the client.",
            "supporting_requirement_titles": ["Export files"],
            "required_decision_titles": ["Export retention policy"],
            "dependencies": [{
                "component_key": "unknown_archive_service",
                "relationship_type": "depends_on",
                "explanation": "The exporter needs the requested archive service.",
            }],
            "evidence": [{"quote": "export the files for our archives"}],
        }],
    })
    accepted, _ = verify_architecture_candidates(
        candidate,
        "source-1",
        "Please export the files for our archives.",
        {requirement_identity("Export files"): "requirement-export"},
    )
    issues = {issue["kind"] for issue in accepted[0]["review_issues"]}
    assert issues == {"unknown_decision", "unresolved_dependency"}
    assert all(issue["status"] == "open" for issue in accepted[0]["review_issues"])


def test_source_backed_staff_content_updates_propose_reviewable_management_component():
    source = "I’ll provide cake photos, but my manager will update them."
    candidate = AnalysisCandidate.model_validate({
        "requirements": [{
            "title": "Manager updates cake photos",
            "description": "The manager updates cake photos.",
            "status": "confirmed",
            "evidence": [{"quote": source}],
        }],
    })

    accepted, _ = verify_architecture_candidates(
        candidate,
        "source-1",
        source,
        {requirement_identity("Manager updates cake photos"): "requirement-manager-photos"},
    )

    component = next(item for item in accepted if item["key"] == "project_content_management")
    assert component["label"] == "Content management"
    assert component["requirement_ids"] == ["requirement-manager-photos"]
    assert component["evidence"][0]["quote"] == source


def test_semantic_capability_does_not_duplicate_matching_component_proposal():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Staff content maintenance")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="manager updates cake photos",
            title="Manager updates cake photos",
            description="The manager updates cake photos.",
            category="responsibility",
            status="confirmed",
            importance="medium",
            decision_owner="client",
            evidence=[],
            origin="ai",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()

        resolve_project_architecture(
            db,
            project,
            domain_keys=["general"],
            include_registry_components=False,
            component_candidates=[{
                "key": "content_management_interface",
                "label": "Manager Content Update Interface",
                "description": "An interface that lets the manager update cake photos.",
                "category": "application_service",
                "requirement_ids": [requirement.id],
                "required_decision_ids": [],
                "evidence": [{"source_id": "source-1", "quote": "The manager updates cake photos."}],
                "dependencies": [],
                "review_issues": [],
            }],
            semantic_capabilities=[{
                "key": "project_content_management",
                "label": "Content management",
                "description": "Manage and update content for the website.",
                "requirement_ids": [requirement.id],
                "decision_proposals": [],
                "evidence": [],
                "provenance": "ai_explicit",
                "review_state": "required",
            }],
        )
        db.flush()

        content_components = db.scalars(
            select(ArchitectureComponent).where(
                ArchitectureComponent.project_id == project.id,
                ArchitectureComponent.provenance == "ai",
            )
        ).all()
        assert len(content_components) == 1
        assert content_components[0].label == "Manager Content Update Interface"
    engine.dispose()


def test_unassessed_hard_prerequisite_blocks_downstream_and_readiness_counts_it():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Unassessed dependency")
        db.add(project)
        db.flush()
        prerequisite = ArchitectureComponent(
            project_id=project.id, component_key="prerequisite", label="Prerequisite",
            description="A required subsystem.", status="approved", active=True,
            active_requirement_ids=[], requirement_ids=[],
        )
        downstream = ArchitectureComponent(
            project_id=project.id, component_key="downstream", label="Downstream",
            description="A subsystem that depends on the prerequisite.", status="approved", active=True,
            active_requirement_ids=[], requirement_ids=[],
        )
        db.add_all([prerequisite, downstream])
        db.flush()
        db.add(ProjectRelationship(
            project_id=project.id, source_type="component", source_id=prerequisite.id,
            target_type="component", target_id=downstream.id, relationship_type="depends_on",
            blocking=False, explanation="Requires the prerequisite.", provenance="registry",
        ))
        db.add_all([
            ProjectWorkflow(
                project_id=project.id, identity_key="journey one", actor="User", goal="Complete task",
                steps=["Complete task"], review_state="accepted",
            ),
            ProjectWorkflow(
                project_id=project.id, identity_key="journey two", actor="User", goal="Recover task",
                steps=["Recover task"], review_state="required",
            ),
        ])
        db.flush()

        graph = project_graph(db, project.id)
        blocker = next(item for item in graph["blockers"] if item["component_id"] == downstream.id)
        assert blocker["root_component_id"] == prerequisite.id
        assert "unassessed" in blocker["explanation"]
        readiness = project_readiness(db, project)
        assert readiness["architecture_readiness"] == 0.0
        scores = readiness["scores"]
        assert next(item for item in scores["modules"] if item["id"] == downstream.id)["score"] == 0
        assert readiness["workflow_coverage"] == 50.0
        assert readiness["workflow_count"] == 2
    engine.dispose()


def test_recalculation_detects_a_hard_cycle_in_persisted_components():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Persisted dependency cycle")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id, identity_key="special processing", title="Special processing",
            description="A specialized processing capability.", category="processing",
            status="confirmed", importance="high", decision_owner="client",
            evidence=[{"quote": "One requires Two before development. Two requires One before development.", "verified": True}], origin="client_stated",
            disposition="included", review_state="clear",
        )
        db.add(requirement)
        db.flush()
        components = [
            ArchitectureComponent(
                project_id=project.id, component_key=f"custom_{key}", label=key.title(),
                description="A reviewed custom processing component.", status="proposed",
                provenance="ai", active=True, applicability="applicable", requirement_ids=[requirement.id],
                active_requirement_ids=[requirement.id],
            ) for key in ("one", "two")
        ]
        db.add_all(components)
        db.flush()
        for source, target in ((components[0], components[1]), (components[1], components[0])):
            db.add(ProjectRelationship(
                project_id=project.id, source_type="component", source_id=source.id,
                target_type="component", target_id=target.id, relationship_type="depends_on",
                blocking=False, explanation="Persisted hard dependency.", provenance="ai",
            ))
        db.flush()

        changed, _ = resolve_project_architecture(db, project)
        graph = project_graph(db, project.id)
        cycle_edges = [edge for edge in graph["edges"] if edge["type"] == "depends_on"]
        refreshed = [db.get(ArchitectureComponent, row.id) for row in components]

        assert changed
        assert not cycle_edges
        assert all(any(issue["kind"] == "dependency_cycle" for issue in row.review_issues) for row in refreshed)
    engine.dispose()


def test_custom_hard_dependency_cycle_is_reviewed_and_not_persisted():
    candidate = AnalysisCandidate.model_validate({
        "architecture_components": [{
            "key": "offline_maps",
            "label": "Offline maps",
            "description": "Stores and displays maps on a device.",
            "supporting_requirement_titles": ["Offline maps"],
            "evidence": [{"quote": "download maps before travelling"}],
            "dependencies": [{
                "component_key": "map_renderer",
                "relationship_type": "depends_on",
                "explanation": "Map rendering requires the stored map files.",
            }],
        }, {
            "key": "map_renderer",
            "label": "Map renderer",
            "description": "Displays maps stored for offline use.",
            "supporting_requirement_titles": ["Offline maps"],
            "evidence": [{"quote": "download maps before travelling"}],
            "dependencies": [{
                "component_key": "offline_maps",
                "relationship_type": "depends_on",
                "explanation": "Offline maps require rendering on the device.",
            }],
        }],
    })

    accepted, review = verify_architecture_candidates(
        candidate,
        "source-1",
        "The client wants to download maps before travelling.",
        {requirement_identity("Offline maps"): "requirement-offline-maps"},
    )

    assert len(accepted) == 2
    assert all(not item["dependencies"] for item in accepted)
    assert any("Cyclic hard dependencies" in item["reason"] for item in review)


def test_custom_architecture_proposals_and_typed_dependencies_survive_recalculation():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Custom architecture proposal")
        db.add(project)
        db.flush()
        supported = Requirement(
            project_id=project.id,
            identity_key="offline maps",
            title="Offline maps",
            description="Users can download maps before travelling.",
            category="offline",
            status="confirmed",
            applicability="applicable",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": "Trip planner requires Offline map renderer before development. Offline map renderer requires Map download limits before development.", "verified": True}],
            origin="ai",
            disposition="included",
            review_state="clear",
        )
        decision = Requirement(
            project_id=project.id,
            identity_key="map download limits",
            title="Map download limits",
            description="How much map data a user may keep offline.",
            category="offline",
            status="missing",
            applicability="applicable",
            importance="medium",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
        db.add_all([supported, decision])
        db.flush()
        candidates = [
            {
                "key": "offline_map_renderer",
                "label": "Offline map renderer",
                "description": "Displays map areas saved for use without internet access.",
                "category": "processing",
                "requirement_ids": [supported.id],
                "required_decision_ids": [decision.id],
                "evidence": [{"source_id": "s1", "quote": "Offline map renderer requires Map download limits before development.", "start_offset": 0, "end_offset": 67, "verified": True}],
                "dependencies": [],
            },
            {
                "key": "trip_planner",
                "label": "Trip planner",
                "description": "Lets people prepare a route for an upcoming trip.",
                "category": "application_service",
                "requirement_ids": [supported.id],
                "required_decision_ids": [],
                "evidence": [{"source_id": "s1", "quote": "Trip planner requires Offline map renderer before development.", "start_offset": 0, "end_offset": 60, "verified": True}],
                "dependencies": [{
                    "component_key": "offline_map_renderer",
                    "relationship_type": "depends_on",
                    "explanation": "Trip planning uses the offline map renderer.",
                }],
            },
        ]

        resolve_project_architecture(db, project, domain_keys=["general"], component_candidates=candidates)
        db.flush()
        for component in db.scalars(select(ArchitectureComponent)).all():
            component.applicability = "applicable"
            component.status = "approved"
        db.flush()
        resolve_project_architecture(db, project, domain_keys=["general"], component_candidates=candidates)
        graph = project_graph(db, project.id)
        custom = {node["label"]: node for node in graph["nodes"] if node["type"] == "component"}
        assert custom["Offline map renderer"]["status"] == "blocked"
        assert custom["Trip planner"]["status"] == "blocked"
        assert any(
            item["requirement_id"] == decision.id
            and item["component_id"] == custom["Trip planner"]["id"]
            and len(item["dependency_path"]) == 2
            for item in graph["blockers"]
        )
        assert any(
            node["review_status"] == "approved" and node["provenance"] == "ai"
            for node in custom.values()
        )

        resolve_project_architecture(db, project, domain_keys=["general"])
        refreshed = project_graph(db, project.id)
        assert {node["label"] for node in refreshed["nodes"] if node["type"] == "component"} == {
            "Offline map renderer", "Trip planner"
        }
        assert len(refreshed["blockers"]) == len(graph["blockers"])
    engine.dispose()


def test_custom_component_loses_inactive_support_and_manual_edges_survive_refresh():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Reviewed custom architecture")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="calibrated marine data",
            title="Align marine recording data",
            description="Match recordings with their sonar timestamps.",
            category="data_processing",
            status="confirmed",
            applicability="applicable",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": "align recordings with sonar timestamps"}],
            origin="client_stated",
            disposition="included",
            review_state="clear",
        )
        component = ArchitectureComponent(
            project_id=project.id,
            component_key="custom_marine_processing",
            label="Marine processing",
            description="Aligns acoustic data sources.",
            category="processing",
            evidence=[{"source_id": "source-1", "quote": "align recordings with sonar timestamps", "verified": True}],
            status="approved",
            provenance="ai",
            manually_reviewed=True,
            active=True,
            requirement_ids=[],
        )
        db.add_all([requirement, component])
        db.flush()
        component.requirement_ids = [requirement.id]
        downstream = ArchitectureComponent(
            project_id=project.id,
            component_key="custom_spectrograms",
            label="Spectrogram review",
            description="Supports review of aligned acoustic data.",
            category="processing",
            provenance="ai",
            status="proposed",
            active=True,
            requirement_ids=[requirement.id],
        )
        db.add(downstream)
        db.flush()
        old_edge = ProjectRelationship(
            project_id=project.id,
            source_type="component",
            source_id=component.id,
            target_type="component",
            target_id=downstream.id,
            relationship_type="depends_on",
            blocking=False,
            explanation="Spectrogram review uses calibrated marine data.",
            provenance="ai",
        )
        db.add(old_edge)
        db.flush()

        refresh = [{
            "key": "marine_processing",
            "label": "Renamed marine processing",
            "description": "A refreshed model suggestion.",
            "category": "processing",
            "requirement_ids": [requirement.id],
            "required_decision_ids": [],
            "evidence": [],
            "dependencies": [],
        }]
        resolve_project_architecture(db, project, domain_keys=["general"], component_candidates=refresh)
        assert db.get(ArchitectureComponent, component.id).label == "Marine processing"
        assert db.get(ProjectRelationship, old_edge.id) is not None

        requirement.disposition = "excluded"
        resolve_project_architecture(db, project, domain_keys=["general"])
        assert not db.get(ArchitectureComponent, component.id).active
        assert not any(node["id"] == component.id for node in project_graph(db, project.id)["nodes"])

        requirement.disposition = "included"
        resolve_project_architecture(db, project, domain_keys=["general"], component_candidates=refresh)
        assert db.get(ArchitectureComponent, component.id).active
        assert db.get(ArchitectureComponent, component.id).status == "proposed"
    engine.dispose()


def test_analysis_schema_rejects_duplicate_custom_component_keys():
    component = {
        "key": "field_capture_service",
        "label": "Field capture service",
        "description": "Records field observations while a ranger is working offline.",
        "supporting_requirement_titles": ["Record field observations"],
        "evidence": [{"quote": "record observations"}],
    }
    with pytest.raises(ValueError, match="Architecture component keys must be unique"):
        AnalysisCandidate.model_validate({
            "architecture_components": [component, component],
        })


def test_gemini_schema_requires_explicit_architecture_discovery_result():
    assert "architecture_components" in analysis_response_schema()["required"]


def test_seed_bank_proposal_cannot_mix_permitted_catalogue_and_excluded_sales():
    candidate = AnalysisCandidate.model_validate({"architecture_components": [{
        "key": "seed_store", "label": "Seed storefront",
        "description": "Show seed entries and sell samples.",
        "supporting_requirement_titles": ["Seed catalogue", "Sample sales"],
        "evidence": [{"quote": "Catalogue seeds. No sample sales."}],
    }]})
    accepted, review = verify_architecture_candidates(
        candidate, "source", "Catalogue seeds. No sample sales.",
        {"seed catalogue": "catalogue", requirement_identity("Sample sales"): "sales"},
        excluded_ids=frozenset({"sales"}),
    )
    assert not accepted
    assert "explicitly excluded" in review[0]["reason"]

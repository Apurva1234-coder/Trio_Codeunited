from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import ArchitectureComponent, Project, ProjectRelationship, Requirement
from app.services.architecture import project_graph, resolve_project_architecture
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
        node_status = {node["id"]: node["status"] for node in graph["nodes"]}
        assert all(node_status[component.id] == "blocked" for component in components)
        assert all(
            node["readiness_status"] == "blocked" and node["review_status"] == "proposed"
            for node in graph["nodes"] if node["type"] == "component"
        )
    engine.dispose()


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
            for blocker in graph["blockers"]
        )
        component_row = db.get(ArchitectureComponent, payment_component["id"])
        component_row.status = "approved"
        db.flush()
        ready_graph = project_graph(db, project.id)
        ready_component = next(
            node for node in ready_graph["nodes"] if node["id"] == payment_component["id"]
        )
        assert ready_component["status"] == "ready_to_develop"
        readiness = project_readiness(db, project)
        assert readiness["architecture_readiness"] == 50.0
        assert readiness["architecture_component_states"] == {
            "awaiting_developer_review": 1,
            "ready_to_develop": 1,
            "unassessed": 1,
        }
        assert readiness["development_ready"] is False
    engine.dispose()

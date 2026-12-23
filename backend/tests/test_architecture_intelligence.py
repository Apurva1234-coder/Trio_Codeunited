import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import ArchitectureComponent, Project, ProjectRelationship, Requirement
from app.registries.service import augment_analysis_candidate
from app.schemas import AnalysisCandidate
from app.services.architecture import project_graph, resolve_project_architecture
from app.services.semantic_entities import entity_role, valid_component_label


def add_requirement(db, project, title, description, *, status="confirmed", kind="requirement"):
    row = Requirement(
        project_id=project.id, identity_key=title.casefold(), title=title,
        description=description, category="general", status=status, kind=kind,
        applicability="applicable", disposition="uncertain" if status == "unclear" else "included",
        evidence=[] if status == "missing" else [{"quote": description, "verified": True}],
        origin="client_stated", review_state="clear", importance="high", decision_owner="client",
    )
    db.add(row)
    db.flush()
    return row


@pytest.mark.parametrize(("domains", "claims", "expected", "absent"), [
    (["e_commerce", "website"], [
        ("Browse products", "Customers can browse products on the online store."),
        ("Online payments", "Customers can pay online."),
        ("Client provides product photos", "The client will provide product photos."),
    ], {"web_frontend", "product_catalogue", "product_media", "checkout",
        "payment_integration", "order_management", "database"}, {"api_server", "inventory", "fulfillment"}),
    (["e_commerce"], [
        ("Product catalogue", "Customers browse products."),
        ("Inventory management", "Staff manage stock."),
        ("Order management", "Staff manage orders."),
        ("Shipping", "Staff arrange shipping."),
    ], {"product_catalogue", "inventory", "order_management", "store_administration", "fulfillment"},
       {"payment_integration", "api_server"}),
    (["mobile_application"], [("Image editing", "Users can edit images.")],
     {"mobile_application"}, {"payment_integration", "web_frontend"}),
    (["website"], [("Website interface", "Visitors read the informational website.")],
     {"web_frontend"}, {"payment_integration", "database", "api_server"}),
    (["saas"], [("User accounts", "Teams need user accounts and sign in."),
                ("Image generation", "Users generate images from a description.")],
     {"authentication"}, {"product_catalogue", "payment_integration"}),
    (["website", "mobile_application"], [
        ("Website interface", "Visitors use the website."),
        ("Appointment booking", "Visitors can book appointments."),
    ], {"web_frontend"}, {"payment_integration", "api_server"}),
    (["internal_tool"], [("Approval workflows", "Staff use approval workflows.")],
     set(), {"payment_integration", "product_catalogue", "api_server"}),
])
def test_domain_specific_component_discovery(domains, claims, expected, absent):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Scenario")
        db.add(project)
        db.flush()
        for title, description in claims:
            add_requirement(db, project, title, description)
        resolve_project_architecture(db, project, domain_keys=domains)
        db.flush()
        components = db.scalars(select(ArchitectureComponent).where(
            ArchitectureComponent.project_id == project.id, ArchitectureComponent.active.is_(True)
        )).all()
        keys = {row.component_key for row in components}
        assert expected <= keys
        assert not absent.intersection(keys)
        before = {row.component_key: row.id for row in components}
        resolve_project_architecture(db, project, domain_keys=domains)
        db.flush()
        assert before == {row.component_key: row.id for row in db.scalars(
            select(ArchitectureComponent).where(
                ArchitectureComponent.project_id == project.id, ArchitectureComponent.active.is_(True)
            )
        )}
        if "product_media" in keys:
            media = next(row for row in components if row.component_key == "product_media")
            assert media.applicability == "conditional"
            graph = project_graph(db, project.id)
            assert any(edge["type"] == "reads_from" for edge in graph["edges"])
    engine.dispose()


def test_responsibilities_constraints_and_generic_labels_do_not_create_modules():
    assert entity_role({"title": "Client provides product photos", "status": "confirmed"}) == "client_responsibility"
    assert entity_role({"title": "Launch deadline", "status": "confirmed"}) == "project_constraint"
    assert entity_role({"title": "Page count", "status": "unclear"}) == "unresolved_decision"
    assert not valid_component_label("Application service")
    assert not valid_component_label("Product photo provision")


def test_explicit_page_uncertainty_is_preserved_and_asked():
    source = "I need a website. I am not sure how many pages we need yet."
    result = augment_analysis_candidate(
        AnalysisCandidate.model_validate({"project_type": "website"}), source
    )
    pages = next(item for item in result.candidate.requirements if item.title == "Pages and content")
    assert pages.status.value == "unclear"
    assert pages.evidence[0].quote in source
    assert any("Pages and content" in question.related_titles for question in result.candidate.questions)


def test_client_scope_change_preserves_approval_and_only_hard_links_propagate():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Store")
        db.add(project)
        db.flush()
        add_requirement(db, project, "Browse products", "Customers browse products.")
        payment = add_requirement(db, project, "Online payments", "Customers pay online.")
        resolve_project_architecture(db, project, domain_keys=["e_commerce"])
        db.flush()
        components = {row.component_key: row for row in db.scalars(select(ArchitectureComponent))}
        catalogue = components["product_catalogue"]
        catalogue.status = "approved"
        catalogue.manually_reviewed = True
        payment.status = "unclear"
        add_requirement(db, project, "Shipping", "Staff arrange shipping.")
        resolve_project_architecture(db, project, domain_keys=["e_commerce"])
        db.flush()
        assert catalogue.status == "approved"
        assert db.get(ArchitectureComponent, catalogue.id).active
        fulfillment = db.scalar(select(ArchitectureComponent).where(
            ArchitectureComponent.component_key == "fulfillment", ArchitectureComponent.active.is_(True)
        ))
        assert fulfillment
        graph = project_graph(db, project.id)
        assert not any(edge["type"] == "depends_on" and edge["source"] == components["payment_integration"].id
                       for edge in graph["edges"])
        db.add(ProjectRelationship(
            project_id=project.id, source_type="component", source_id=catalogue.id,
            target_type="component", target_id=fulfillment.id,
            relationship_type="communicates_with", explanation="Information can be exchanged.",
        ))
        db.flush()
        assert not any(item["root_component_id"] == catalogue.id for item in project_graph(db, project.id)["blockers"])
    engine.dispose()


def test_requires_propagates_blockers_but_data_flow_does_not():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Dependencies")
        db.add(project)
        db.flush()
        components = [
            ArchitectureComponent(
                project_id=project.id, component_key=key, label=key,
                description="Logical component", status="proposed", active=True,
                applicability="applicable",
                review_issues=[{"key": "decision", "status": "open", "blocks_development": True,
                                "reason": "A required decision is unresolved."}] if key == "root" else [],
            )
            for key in ("root", "dependent", "reader")
        ]
        db.add_all(components)
        db.flush()
        root, dependent, reader = components
        for target, kind in ((dependent, "requires"), (reader, "reads_from")):
            db.add(ProjectRelationship(
                project_id=project.id, source_type="component", source_id=root.id,
                target_type="component", target_id=target.id, relationship_type=kind,
                explanation="Relationship under review.",
            ))
        db.flush()
        graph = project_graph(db, project.id)
        assert any(item["component_id"] == dependent.id for item in graph["blockers"])
        assert not any(item["component_id"] == reader.id for item in graph["blockers"])
    engine.dispose()

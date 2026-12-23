from types import SimpleNamespace as Record

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from test_architecture_intelligence import add_requirement

from app.database import Base
from app.models import ArchitectureComponent, Project, ProjectRelationship
from app.registries.schemas import ComponentDefinition
from app.services.architecture import project_graph, resolve_project_architecture
from app.services.dependency_intelligence import (
    cyclic_hard_edges,
    dependency_edges,
    dependency_view,
    hard_adjacency,
)


def requirement(key, quote="Verified statement.", status="confirmed"):
    return Record(id=key, status=status, kind="requirement", applicability="applicable",
                  disposition="included", evidence=[{"quote": quote, "verified": True}])


def component(key, req, applicability="applicable"):
    return Record(id=key, label=key, active=True, status="proposed",
                  applicability=applicability, active_requirement_ids=[req])


def definition(key, subject, operation, conditional=False):
    return ComponentDefinition(key=key, label=key, description="A logical responsibility.",
                               dependency_ports=[{"subject": subject, "operation": operation,
                                                      "conditional": conditional}])


@pytest.mark.parametrize("subject", [
    "purchase_record", "published_article", "device_session", "workspace_access",
    "model_output", "appointment_slot", "approval_record", "cross_domain_event",
])
@pytest.mark.parametrize(("operation", "provider", "expected", "kind"), [
    ("read", "provide_data", "reads_from", "data"),
    ("write", "provide_data", "writes_to", "data"),
    ("call", "provide_service", "communicates_with", "runtime"),
    ("integrate", "provide_external", "integrates_with", "external"),
    ("require", "provide_service", "conditional_on", "conditional"),
])
def test_contract_matching_is_domain_independent(subject, operation, provider, expected, kind):
    definitions = {"consumer": definition("consumer", subject, operation),
                   "provider": definition("provider", subject, provider)}
    components = {"consumer": component("consumer", "a"), "provider": component("provider", "b")}
    workflow = Record(id="w", review_state="clear", uncertainty_reason=None,
                      related_requirement_ids=["a", "b"], evidence=[])
    edges = dependency_edges(definitions, components, [requirement("a"), requirement("b")], [], [workflow])
    assert len(edges) == 1
    edge = edges[0]
    assert edge["relationship_type"] == expected
    assert edge["dependency_details"]["kind"] == kind
    assert edge["dependency_details"]["workflow_ids"] == ["w"]
    assert edge["dependency_details"]["requirement_ids"] == ["a", "b"]
    assert (edge["source_id"], edge["target_id"]) == (
        ("provider", "consumer") if operation == "require" else ("consumer", "provider")
    )


def test_scope_evidence_and_explicit_prerequisites():
    definitions = {"consumer": definition("consumer", "service", "require"),
                   "provider": definition("provider", "service", "provide_service")}
    components = {"consumer": component("consumer", "a"), "provider": component("provider", "b")}
    reqs = [requirement("a", "consumer requires provider before development."), requirement("b")]
    assert dependency_edges(definitions, components, reqs, [], [])[0]["relationship_type"] == "depends_on"
    components["consumer"].applicability = "conditional"
    assert dependency_edges(definitions, components, reqs, [], [])[0]["relationship_type"] == "conditional_on"
    reqs[0].status = "unclear"
    assert dependency_edges(definitions, components, reqs, [], []) == []
    reqs[0].status = "confirmed"
    reqs[0].evidence[0]["verified"] = False
    assert dependency_edges(definitions, components, reqs, [], []) == []
    reqs[0].evidence[0]["verified"] = True
    reqs[0].evidence[0]["quote"] = "consumer may require provider before development."
    components["consumer"].applicability = "applicable"
    edge = dependency_edges({}, components, reqs, [], [])[0]
    assert edge["relationship_type"] == "conditional_on"
    assert not hard_adjacency([edge], {"consumer", "provider"})
    reqs[0].origin = "inferred"
    assert dependency_edges(definitions, components, reqs, [], []) == []
    reqs[0].origin = "client_stated"
    components["provider"].status = "rejected"
    assert dependency_edges(definitions, components, reqs, [], []) == []


def test_explicit_novel_workflow_links_and_runtime_order_are_not_hard_dependencies():
    components = {"consumer": component("consumer", "a"), "provider": component("provider", "b")}
    reqs = [requirement("a"), requirement("b")]
    workflow = Record(id="w", review_state="clear", uncertainty_reason=None,
                      related_requirement_ids=["a", "b"],
                      evidence=[{"quote": "consumer reads from provider.", "verified": True}])
    edges = dependency_edges({}, components, reqs, [], [workflow])
    assert [(e["source_id"], e["target_id"], e["relationship_type"]) for e in edges] == [
        ("consumer", "provider", "reads_from")
    ]
    assert edges[0]["dependency_details"]["workflow_ids"] == ["w"]
    workflow.evidence[0]["quote"] = "consumer does not read from provider."
    assert dependency_edges({}, components, reqs, [], [workflow]) == []
    workflow.evidence[0]["quote"] = "consumer reads from provider."
    workflow.review_state = "rejected"
    assert dependency_edges({}, components, reqs, [], [workflow]) == []
    reqs[0].evidence[0]["quote"] = "consumer requires provider before processing."
    assert dependency_edges({}, components, reqs, [], []) == []


def test_duplicate_contracts_merge_and_unrelated_components_remain_independent():
    definitions = {"consumer": definition("consumer", "service", "call"),
                   "provider": definition("provider", "service", "provide_service")}
    definitions["consumer"].dependency_ports.extend(definitions["consumer"].dependency_ports[:])
    components = {"consumer": component("consumer", "a"), "provider": component("provider", "b")}
    edges = dependency_edges(definitions, components, [requirement("a"), requirement("b")], [], [])
    assert len(edges) == 1
    view = dependency_view(["consumer", "provider", "independent"], edges)
    assert view == {"connected_groups": [["consumer", "provider"]],
                    "independent_component_ids": ["independent"]}
    assert not hard_adjacency(edges, {"consumer", "provider"})


def test_cycles_do_not_remove_edges_between_distinct_cycles():
    def edge(a, b, kind="depends_on"):
        return {"source_type": "component", "target_type": "component", "source_id": a,
                    "target_id": b, "relationship_type": kind}
    edges = [edge("a", "b"), edge("b", "a"), edge("b", "c"), edge("c", "d"),
             edge("d", "c"), edge("d", "a", "reads_from")]
    assert cyclic_hard_edges(edges) == {("a", "b"), ("b", "a"), ("c", "d"), ("d", "c")}


def test_related_decision_without_a_blocking_edge_does_not_block_readiness():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Independent work")
        db.add(project)
        db.flush()
        support = add_requirement(db, project, "Read reports", "Users read reports.")
        decision = add_requirement(db, project, "Report format", "Format is undecided.",
                                   status="missing", kind="decision")
        row = ArchitectureComponent(
            project_id=project.id, component_key="reader", label="Reader",
            description="Reads reports.", status="approved", applicability="applicable",
            active=True, active_requirement_ids=[support.id, decision.id],
        )
        db.add(row)
        db.flush()
        node = next(n for n in project_graph(db, project.id)["nodes"] if n["id"] == row.id)
        assert node["readiness_status"] == "ready_to_develop"
    engine.dispose()


def test_reconciliation_retires_and_restores_edges_without_losing_history():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Scope changes")
        db.add(project)
        db.flush()
        add_requirement(db, project, "Browse products", "Customers browse products.")
        payment = add_requirement(db, project, "Online payments", "Customers pay online.")
        resolve_project_architecture(db, project, domain_keys=["e_commerce"])
        db.flush()
        edge = next(e for e in db.scalars(select(ProjectRelationship))
                    if e.relationship_type == "integrates_with")
        edge_id = edge.id
        payment.disposition = "excluded"
        resolve_project_architecture(db, project, domain_keys=["e_commerce"])
        db.flush()
        assert not db.get(ProjectRelationship, edge_id).active
        assert db.get(ProjectRelationship, edge_id).revision_history
        assert not any(e["id"] == edge_id for e in project_graph(db, project.id)["edges"])
        payment.disposition = "included"
        resolve_project_architecture(db, project, domain_keys=["e_commerce"])
        db.flush()
        assert db.get(ProjectRelationship, edge_id).active
    engine.dispose()


@pytest.mark.parametrize(("domains", "claims"), [
    (["e_commerce"], [("Browse products", "Customers browse products."),
                       ("Online payments", "Customers pay online.")]),
    (["website"], [("Website interface", "Visitors read the informational website.")]),
    (["mobile_application"], [("Image editing", "Users edit images.")]),
    (["saas"], [("User accounts", "Teams need user accounts and sign in."),
                ("Recurring billing", "Teams pay recurring subscription charges.")]),
    (["general"], [("Image generation", "Users generate images from a description.")]),
    (["general"], [("Appointment booking", "Visitors can book appointments.")]),
    (["internal_tool"], [("Approval workflows", "Staff use approval workflows.")]),
    (["website", "mobile_application", "e_commerce"],
     [("Browse products", "Customers browse products."),
      ("Online payments", "Customers pay online."),
      ("Inventory management", "Staff manage stock.")]),
])
def test_brief_reconciliation_uses_only_current_verified_support(domains, claims):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Brief")
        db.add(project)
        db.flush()
        rows = [add_requirement(db, project, title, description) for title, description in claims]
        resolve_project_architecture(db, project, domain_keys=domains)
        db.flush()
        before = project_graph(db, project.id)
        components = {n["id"] for n in before["nodes"] if n["type"] == "component"}
        for edge in before["edges"]:
            if edge["source_type"] == edge["target_type"] == "component":
                assert edge["source"] in components and edge["target"] in components
                assert edge["source"] != edge["target"]
                assert edge["dependency_details"]["requirement_ids"]
        rows[0].status = "unclear"
        rows[0].disposition = "uncertain"
        resolve_project_architecture(db, project, domain_keys=domains)
        db.flush()
        for edge in project_graph(db, project.id)["edges"]:
            if edge["source_type"] == edge["target_type"] == "component":
                assert rows[0].id not in edge["dependency_details"].get("requirement_ids", [])
    engine.dispose()

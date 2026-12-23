"""Regression tests for evidence-bounded architecture and scope changes."""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    AnalysisRun,
    ArchitectureComponent,
    Project,
    ProjectCapability,
    Requirement,
    Source,
)
from app.registries.service import augment_analysis_candidate, evidence_backed_domain_key
from app.schemas import AnalysisCandidate
from app.services.architecture import project_graph, resolve_project_architecture
from app.services.domain_reconciliation import RETIRED_REASON, revalidate_domain_scope


@pytest.mark.parametrize(("source", "expected"), [
    ("The website must be mobile-friendly and responsive.", "general"),
    ("We need a responsive website, without a mobile app.", "general"),
    ("Build a mobile app for customers.", "mobile_application"),
    ("Build a website and a native mobile app.", "mobile_application"),
    ("A website that works on phones.", "general"),
])
def test_mobile_format_requires_positive_app_evidence(source, expected):
    assert evidence_backed_domain_key("mobile app", source) == expected


def test_responsive_and_native_domains_need_independent_evidence():
    source = "Build a responsive website and a native mobile app."
    candidate = AnalysisCandidate.model_validate({
        "project_type": "website",
        "domain_candidates": [{"domain_id": "mobile_application",
                               "supporting_evidence": [{"quote": "native mobile app"}]}],
    })
    assert {"website", "mobile_application"} <= set(augment_analysis_candidate(candidate, source).domain_keys)
    candidate.domain_candidates[0].supporting_evidence[0].quote = "responsive website"
    assert "mobile_application" not in augment_analysis_candidate(candidate, source).domain_keys


def test_material_capabilities_and_rejected_scope_reconcile():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Regression")
        db.add(project)
        db.flush()
        claims = [
            ("Website interface", "Customers use a responsive website."),
            ("Browse products", "Customers can browse products."),
            ("Product customization", "Customers can customize designs."),
            ("Place orders online", "Customers can place orders online."),
            ("Session booking", "Customers can book workshops."),
            ("Order status notifications", "Customers receive order status notifications."),
            ("Admin dashboard", "Administrators use an admin dashboard."),
            ("Inventory management", "Administrators manage inventory."),
        ]
        for title, quote in claims:
            db.add(Requirement(project_id=project.id, identity_key=title.casefold(),
                               title=title, description=quote, category="general",
                               status="confirmed", kind="requirement", applicability="applicable",
                               disposition="included", review_state="clear", origin="client_stated",
                               evidence=[{"quote": quote, "verified": True}], importance="medium",
                               decision_owner="client"))
        db.flush()
        resolve_project_architecture(db, project, domain_keys=["website"])
        db.flush()
        graph = project_graph(db, project.id)
        components = {n["component_key"]: n for n in graph["nodes"] if n["type"] == "component"}
        assert {"web_frontend", "product_catalogue", "product_configuration", "checkout",
                "order_management", "session_management", "notification_service",
                "store_administration", "inventory"} <= components.keys()
        assert "mobile_application" not in components
        assert "payment_integration" not in components
        assert all(n["source_requirement_ids"] for n in components.values())
        cap = db.scalar(select(ProjectCapability).where(
            ProjectCapability.project_id == project.id,
            ProjectCapability.capability_key == "product_customization"))
        cap.review_state = "rejected"
        db.flush()
        resolve_project_architecture(db, project, domain_keys=["website"])
        db.flush()
        assert not db.get(ProjectCapability, cap.id).active
        assert "product_configuration" not in {
            row.component_key for row in db.scalars(select(ArchitectureComponent).where(
                ArchitectureComponent.project_id == project.id, ArchitectureComponent.active.is_(True)))
        }
        ids = {n["id"] for n in project_graph(db, project.id)["nodes"]}
        assert all(e["source"] in ids and e["target"] in ids for e in project_graph(db, project.id)["edges"])
    engine.dispose()


def test_refresh_retires_only_unanswered_unsupported_domain_decisions():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Scope review")
        db.add(project)
        db.flush()
        db.add(Source(project_id=project.id, original_text="A responsive website.",
                      content_hash="test"))
        decisions = [
            Requirement(project_id=project.id, title="Supported mobile platforms",
                        status="missing", kind="decision", origin="ai", review_state="clear",
                        applicability="applicable", manual_fields=[], evidence=[]),
            Requirement(project_id=project.id, title="Budget", status="missing", kind="decision",
                        origin="ai", review_state="clear", applicability="applicable",
                        manual_fields=[], evidence=[]),
        ]
        db.add_all(decisions)
        db.flush()
        domains, changed = revalidate_domain_scope(
            db, project.id, ["website", "mobile_application"], retire=True
        )
        assert domains == ["website"]
        assert changed == [decisions[0].id]
        assert decisions[0].applicability == "not_applicable"
        assert decisions[0].activation_reason == RETIRED_REASON
        assert decisions[1].applicability == "applicable"
        assert revalidate_domain_scope(db, project.id, domains + ["mobile_application"], retire=True)[1] == []
        decisions[0].manual_fields = ["status"]
        assert "mobile_application" in revalidate_domain_scope(
            db, project.id, ["website", "mobile_application"]
        )[0]
    engine.dispose()


def test_refresh_endpoint_reconciles_legacy_domain_without_deleting_history(monkeypatch):
    from app import main

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Legacy scope")
        db.add(project)
        db.flush()
        db.add(Source(project_id=project.id, original_text="A responsive website.", content_hash="test"))
        db.add(AnalysisRun(project_id=project.id, model_id="fixture",
                           result={"domain_keys": ["website", "mobile_application"]}))
        decision = Requirement(project_id=project.id, title="Supported mobile platforms",
                               status="missing", kind="decision", origin="ai", review_state="clear",
                               applicability="applicable", manual_fields=[], evidence=[])
        db.add(decision)
        db.commit()
        monkeypatch.setattr(main, "require_project_membership", lambda *_args, **_kwargs: None)
        graph = main.refresh_project_architecture(project.id, user=None, db=db)
        assert db.get(Requirement, decision.id).applicability == "not_applicable"
        assert "mobile_application" not in {
            node.get("component_key") for node in graph["nodes"] if node["type"] == "component"
        }
        assert not graph["blockers"]
        assert db.scalar(select(AnalysisRun).where(AnalysisRun.project_id == project.id)).result[
            "domain_keys"
        ] == ["website", "mobile_application"]
    engine.dispose()

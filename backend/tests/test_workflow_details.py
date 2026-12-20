from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Project
from app.schemas import AnalysisCandidate, WorkflowCandidate
from app.services.workflows import (
    propose_evidence_linked_user_workflow,
    reconcile_project_workflows,
    verify_workflow_candidates,
    workflow_read,
)


def test_supplemental_workflow_fallback_uses_only_source_backed_user_activities():
    source = (
        "Customers can browse equipment and request a reservation. "
        "Users choose a pickup time."
    )
    candidate = AnalysisCandidate.model_validate({
        "goals": [{
            "key": "reserve_equipment",
            "description": "Allow customers to browse equipment and request a reservation.",
            "status": "confirmed",
            "evidence": [{"quote": "Customers can browse equipment and request a reservation."}],
        }],
        "requirements": [
            {"title": "Browse equipment", "status": "confirmed", "evidence": [{"quote": "browse equipment"}]},
            {"title": "Request a reservation", "status": "confirmed", "evidence": [{"quote": "request a reservation"}]},
            {"title": "Choose pickup time", "status": "confirmed", "evidence": [{"quote": "choose a pickup time"}]},
        ],
    })

    proposed = propose_evidence_linked_user_workflow(candidate, source)

    assert len(proposed.workflows) == 1
    workflow = proposed.workflows[0]
    assert workflow.actor == "People / customers"
    assert workflow.steps == ["Browse equipment", "Request a reservation", "Choose a pickup time"]
    assert workflow.related_requirement_titles == [
        "Browse equipment", "Request a reservation", "Choose pickup time"
    ]
    assert all(evidence.quote in source for evidence in workflow.evidence)
    assert not workflow.failure_scenarios


def test_supplemental_workflow_fallback_uses_actions_in_combined_requirement_evidence():
    source = (
        "I need a website where people can browse cakes and request custom orders. "
        "Customers should choose a pickup date."
    )
    candidate = AnalysisCandidate.model_validate({
        "requirements": [
            {"title": "Website for browsing and custom orders", "status": "confirmed",
             "evidence": [{"quote": "I need a website where people can browse cakes and request custom orders."}]},
            {"title": "Pickup date selection", "status": "confirmed",
             "evidence": [{"quote": "Customers should choose a pickup date."}]},
        ],
    })

    proposed = propose_evidence_linked_user_workflow(candidate, source)

    assert len(proposed.workflows) == 1
    assert proposed.workflows[0].steps == [
        "Browse cakes", "Request custom orders", "Choose a pickup date"
    ]


def test_workflow_analysis_details_persist_and_manual_fields_survive_reanalysis():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    source = "A manager reviews stock corrections before the inventory is updated."
    first_candidate = AnalysisCandidate(
        workflows=[
            WorkflowCandidate(
                key="review_stock_change",
                actor="Manager",
                goal="Review a stock correction",
                trigger="An employee submits a correction.",
                preconditions=["The item exists in inventory."],
                required_information=["Item and corrected quantity."],
                steps=["Review the correction", "Approve it", "Update inventory"],
                expected_outcome="Approved inventory reflects the corrected quantity.",
                business_rules=["A manager must approve the correction."],
                state_transitions=["Submitted -> approved -> applied"],
                recovery_paths=["A rejected correction leaves stock unchanged."],
                acceptance_criteria=["Only approved corrections update stock."],
                related_requirement_titles=["Stock correction approval"],
                evidence=[
                    {"quote": "A manager reviews stock corrections before the inventory is updated."}
                ],
            )
        ]
    )

    with Session(engine) as db:
        project = Project(name="Inventory approvals")
        db.add(project)
        db.flush()
        verified, review = verify_workflow_candidates(
            first_candidate,
            "source-1",
            source,
            {"stock correction approval": "requirement-1"},
            {},
        )
        assert not review
        rows, _ = reconcile_project_workflows(db, project, verified)
        row = rows[0]
        assert row.business_rules == ["A manager must approve the correction."]
        assert row.acceptance_criteria == ["Only approved corrections update stock."]

        row.manual_fields = ["business_rules"]
        second_candidate = first_candidate.model_copy(
            update={
                "workflows": [
                    first_candidate.workflows[0].model_copy(
                        update={
                            "business_rules": ["AI must not replace this edited rule."],
                            "state_transitions": ["Submitted -> rejected"],
                        }
                    )
                ]
            }
        )
        verified, _ = verify_workflow_candidates(
            second_candidate,
            "source-1",
            source,
            {"stock correction approval": "requirement-1"},
            {},
        )
        rows, _ = reconcile_project_workflows(db, project, verified)
        persisted = workflow_read(rows[0])

        assert persisted["business_rules"] == ["A manager must approve the correction."]
        assert persisted["state_transitions"] == ["Submitted -> rejected"]
        assert persisted["required_information"] == ["Item and corrected quantity."]
    engine.dispose()

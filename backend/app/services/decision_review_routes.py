"""Authenticated workspace review for existing requirement conflicts."""
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.authentication import get_current_user, require_project_membership
from app.database import get_db
from app.models import Project, Requirement, RequirementConflict, User
from app.services.architecture import resolve_project_architecture
from app.services.change_impact import change_impact
from app.services.conflict_groups import group_conflicts, group_value, open_group
from app.services.discovery import expand_capability_requirements
from app.services.project_state import record_project_change
from app.services.reconciliation import _add_evidence, mark_manual_fields

router = APIRouter(prefix="/api/v1/projects", tags=["decision review"])


class ReviewAction(BaseModel):
    revision: int = Field(ge=0)
    action: Literal["previous", "incoming", "revised", "request_client", "defer"]
    text: str = Field(default="", max_length=2000)


@router.get("/{project_id}/decision-conflicts")
def list_conflicts(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    rows = db.execute(select(RequirementConflict, Requirement).join(Requirement).where(
        Requirement.project_id == project_id).order_by(RequirementConflict.created_at.desc())).all()
    groups = group_conflicts(rows)
    return {"revision": project.state_revision, "conflicts": [
        {"id": c.id, "requirement_id": r.id, "title": r.title, "owner": r.decision_owner,
         "status": c.resolution_status, "summary": c.summary, "source_id": c.source_id,
         "details": c.review_details or {},
         "impact": change_impact(db, project_id, [item.id for _, item in group])
                   if c.resolution_status == "open" else None}
        for group in groups for c, r in [group[0]]]}


@router.post("/{project_id}/decision-conflicts/{conflict_id}/review")
def review_conflict(project_id: str, conflict_id: str, body: ReviewAction,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if not project or project.state_revision != body.revision:
        raise HTTPException(409, "The project changed. Reload the conflict review.")
    pair = db.execute(select(RequirementConflict, Requirement).join(Requirement).where(
        RequirementConflict.id == conflict_id, Requirement.project_id == project_id).with_for_update()).first()
    if not pair or pair[0].resolution_status != "open":
        raise HTTPException(409, "This conflict is no longer open.")
    conflict, row = pair
    group = open_group(db, project_id, conflict, row)
    group_ids = {c.id for c, _ in group}
    affected_ids = {r.id for _, r in group}
    details = dict(conflict.review_details or {})
    if body.action not in {"request_client", "defer"} and row.decision_owner != "developer":
        raise HTTPException(403, "Client-owned decisions must be resolved through the client questionnaire.")
    if body.action == "revised" and not body.text.strip():
        raise HTTPException(422, "Enter the revised requirement.")
    if body.action in {"previous", "incoming", "revised"}:
        if not details.get("previous_text"):
            raise HTTPException(422, "This older conflict needs manual requirement review.")
        others = db.scalars(select(RequirementConflict).where(
            RequirementConflict.requirement_id.in_(affected_ids),
            RequirementConflict.resolution_status == "open", RequirementConflict.id.not_in(group_ids))).all()
        if others:
            raise HTTPException(409, "Resolve the other conflicts for this decision first.")
        for item, requirement in group:
            item_details = item.review_details or {}
            requirement.description = (details["previous_text"] if body.action == "previous" else details["incoming_text"]
                                       if body.action == "incoming" else body.text.strip())
            requirement.canonical_value = (group_value(group, "previous_value") if body.action == "previous" else
                                           group_value(group, "incoming_value") if body.action == "incoming" else None)
            requirement.status, requirement.disposition, requirement.review_state = "confirmed", "included", "clear"
            requirement.uncertainty_reason = None
            mark_manual_fields(requirement, {"status", "description", "disposition", "canonical_value"})
            if body.action == "incoming":
                _add_evidence(db, requirement, item_details.get("incoming_evidence", []))
            item.resolution_status = "resolved"
        db.flush()
        expand_capability_requirements(db, project_id, affected_requirement_ids=affected_ids)
        resolve_project_architecture(db, project)
    for item, _ in group:
        item_details = dict(item.review_details or {})
        item_details["workspace_action"] = {"action": body.action, "actor_id": user.id,
                                            "origin": "developer", "at": datetime.now(UTC).isoformat()}
        item.review_details = item_details
    record_project_change(db, project, origin="developer",
        operation_type="requirement_updated" if conflict.resolution_status == "resolved" else "conflict_review_requested",
        affected_ids=sorted(affected_ids | group_ids), summary="Reviewed a requirement conflict.")
    if conflict.resolution_status == "resolved":
        # Reuse the existing question generation and ranking used by requirement
        # edits. Readiness is calculated from the updated graph on request.
        from app.main import _active_questionnaire, _canonical_data, _questions_for_open_requirements
        from app.engines import build_questions
        from app.schemas import AnalysisCandidate
        from app.registries import QUESTION_TEMPLATE_REGISTRY
        from app.services.architecture import project_graph
        from app.services.questionnaire import (
            CLIENT_QUESTION_BATCH_SIZE, blocker_counts_by_requirement,
            reconcile_questionnaire_draft, select_question_batch,
        )

        draft, stored = _active_questionnaire(db, project_id)
        if draft:
            requirements = db.scalars(select(Requirement).where(
                Requirement.project_id == project_id
            ).order_by(Requirement.created_at, Requirement.id)).all()
            current = _questions_for_open_requirements(stored, requirements)
            generated = build_questions(
                AnalysisCandidate(), _canonical_data(requirements),
                blocker_counts=blocker_counts_by_requirement(project_graph(db, project_id)["blockers"]),
                question_templates=[item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates],
                limit=128,
            )
            selected = select_question_batch(generated, current, limit=CLIENT_QUESTION_BATCH_SIZE)
            if selected or len(current) != len(stored):
                draft, changed, ids = reconcile_questionnaire_draft(db, project, selected)
                if changed:
                    record_project_change(db, project, origin="system",
                        operation_type="questionnaire_draft_reconciled", affected_ids=ids,
                        summary="Updated questions after conflict resolution.")
                    draft.project_revision = project.state_revision
    db.commit()
    return {"revision": project.state_revision, "status": conflict.resolution_status}

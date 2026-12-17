"""Evidence validation and stable persistence for interpreted user workflows."""

from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import Project, ProjectWorkflow
from app.schemas import AnalysisCandidate


def verify_workflow_candidates(
    candidate: AnalysisCandidate,
    source_id: str,
    source_text: str,
    candidate_to_requirement: dict[str, str],
    goal_ids: dict[str, str],
) -> tuple[list[dict], list[dict[str, str]]]:
    accepted: list[dict] = []
    review: list[dict[str, str]] = []
    for workflow in candidate.workflows:
        evidence = []
        for citation in workflow.evidence:
            quote = citation.quote.strip()
            start = source_text.find(quote) if quote else -1
            if start >= 0:
                evidence.append({
                    "source_id": source_id,
                    "quote": quote,
                    "start_offset": start,
                    "end_offset": start + len(quote),
                    "verified": True,
                })
        if not evidence:
            review.append({
                "title": workflow.goal,
                "reason": "The workflow has no exact source quotation; it was not added to canonical project state.",
            })
            continue
        related_ids = sorted({
            candidate_to_requirement[requirement_identity(title)]
            for title in workflow.related_requirement_titles
            if requirement_identity(title) in candidate_to_requirement
        })
        related_goal_ids = sorted({
            goal_ids[key] for key in workflow.related_goal_keys if key in goal_ids
        })
        unknown_goal_keys = [key for key in workflow.related_goal_keys if key not in goal_ids]
        if unknown_goal_keys:
            review.append({
                "title": workflow.goal,
                "reason": "Some proposed goal links could not be verified and were omitted: "
                + ", ".join(unknown_goal_keys),
            })
        unknown_titles = [
            title for title in workflow.related_requirement_titles
            if requirement_identity(title) not in candidate_to_requirement
        ]
        if unknown_titles:
            review.append({
                "title": workflow.goal,
                "reason": "Some proposed requirement links could not be verified and were omitted: "
                + ", ".join(unknown_titles),
            })
        identity = requirement_identity(f"{workflow.actor} {workflow.goal}")
        if not identity:
            review.append({"title": workflow.goal, "reason": "The workflow has no stable identity."})
            continue
        review_state = "required"
        reason = workflow.uncertainty_reason
        if not related_ids:
            reason = reason or "Review the workflow and link it to the relevant project requirements."
            review.append({"title": workflow.goal, "reason": reason})
        accepted.append({
            "identity_key": identity,
            "actor": workflow.actor.strip(),
            "goal": workflow.goal.strip(),
            "trigger": workflow.trigger.strip(),
            "preconditions": [item.strip() for item in workflow.preconditions if item.strip()],
            "steps": [item.strip() for item in workflow.steps if item.strip()],
            "expected_outcome": workflow.expected_outcome.strip(),
            "alternatives": [item.strip() for item in workflow.alternatives if item.strip()],
            "failure_scenarios": [item.strip() for item in workflow.failure_scenarios if item.strip()],
            "related_goal_ids": related_goal_ids,
            "related_requirement_ids": related_ids,
            "evidence": evidence,
            "uncertainty_reason": reason,
            "review_state": review_state,
        })
    return accepted, review


def reconcile_project_workflows(
    db: Session, project: Project, candidates: list[dict]
) -> tuple[list[ProjectWorkflow], tuple[str, ...]]:
    rows = db.scalars(
        select(ProjectWorkflow)
        .where(ProjectWorkflow.project_id == project.id)
        .order_by(ProjectWorkflow.created_at, ProjectWorkflow.id)
        .with_for_update()
    ).all()
    by_identity = {row.identity_key: row for row in rows}
    changed: set[str] = set()
    mutable_fields = (
        "actor", "goal", "trigger", "preconditions", "steps", "expected_outcome",
        "alternatives", "failure_scenarios", "related_goal_ids", "related_requirement_ids",
        "uncertainty_reason", "review_state",
    )
    for candidate in candidates:
        row = by_identity.get(candidate["identity_key"])
        if row is None:
            row = ProjectWorkflow(
                id=str(uuid5(NAMESPACE_URL, f"briefready:{project.id}:workflow:{candidate['identity_key']}")),
                project_id=project.id,
                **candidate,
                origin="ai",
                manual_fields=[],
            )
            db.add(row)
            db.flush()
            rows.append(row)
            by_identity[row.identity_key] = row
            changed.add(row.id)
            continue

        before = tuple(getattr(row, field) for field in mutable_fields) + (
            tuple((item.get("source_id"), item.get("quote")) for item in row.evidence or []),
        )
        manual = set(row.manual_fields or [])
        for field in mutable_fields:
            if field not in manual:
                setattr(row, field, candidate[field])
        evidence = list(row.evidence or [])
        known = {(item.get("source_id"), item.get("quote")) for item in evidence}
        evidence.extend(
            item for item in candidate["evidence"]
            if (item.get("source_id"), item.get("quote")) not in known
        )
        row.evidence = evidence
        row.origin = "manual" if manual else "ai"
        after = tuple(getattr(row, field) for field in mutable_fields) + (
            tuple((item.get("source_id"), item.get("quote")) for item in row.evidence or []),
        )
        if before != after:
            changed.add(row.id)

    rows.sort(key=lambda row: (row.actor.casefold(), row.goal.casefold(), row.id))
    return rows, tuple(sorted(changed))


def workflow_read(row: ProjectWorkflow) -> dict:
    return {
        "id": row.id,
        "identity_key": row.identity_key,
        "actor": row.actor,
        "goal": row.goal,
        "trigger": row.trigger,
        "preconditions": row.preconditions or [],
        "steps": row.steps or [],
        "expected_outcome": row.expected_outcome,
        "alternatives": row.alternatives or [],
        "failure_scenarios": row.failure_scenarios or [],
        "related_goal_ids": row.related_goal_ids or [],
        "related_requirement_ids": row.related_requirement_ids or [],
        "evidence": row.evidence or [],
        "origin": row.origin,
        "review_state": row.review_state,
        "uncertainty_reason": row.uncertainty_reason,
    }

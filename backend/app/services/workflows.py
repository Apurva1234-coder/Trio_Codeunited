"""Evidence validation and stable persistence for interpreted user workflows."""

from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import Project, ProjectWorkflow, Requirement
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
            "required_information": [
                item.strip() for item in workflow.required_information if item.strip()
            ],
            "steps": [item.strip() for item in workflow.steps if item.strip()],
            "expected_outcome": workflow.expected_outcome.strip(),
            "alternatives": [item.strip() for item in workflow.alternatives if item.strip()],
            "failure_scenarios": [item.strip() for item in workflow.failure_scenarios if item.strip()],
            "business_rules": [item.strip() for item in workflow.business_rules if item.strip()],
            "state_transitions": [item.strip() for item in workflow.state_transitions if item.strip()],
            "recovery_paths": [item.strip() for item in workflow.recovery_paths if item.strip()],
            "acceptance_criteria": [item.strip() for item in workflow.acceptance_criteria if item.strip()],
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
        "actor", "goal", "trigger", "preconditions", "required_information", "steps",
        "expected_outcome", "alternatives", "failure_scenarios", "business_rules",
        "state_transitions", "recovery_paths", "acceptance_criteria", "related_goal_ids", "related_requirement_ids",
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


def reconcile_workflow_decisions(db: Session, project: Project) -> tuple[str, ...]:
    """Create reviewable missing decisions from developer-accepted workflow exceptions.

    AI-proposed workflows do not expand requirements until a developer accepts them. Existing
    decisions are retained when a workflow changes; removed exceptions become not applicable.
    If a removed exception later returns, its old answer is marked unresolved for reconfirmation.
    """
    workflows = db.scalars(
        select(ProjectWorkflow).where(ProjectWorkflow.project_id == project.id)
    ).all()
    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == project.id)
        .order_by(Requirement.created_at, Requirement.id)
    ).all()
    by_identity = {row.identity_key: row for row in requirements}
    desired: dict[str, tuple[ProjectWorkflow, str]] = {}
    for workflow in workflows:
        if workflow.review_state != "accepted":
            continue
        for scenario in workflow.failure_scenarios or []:
            scenario = " ".join(str(scenario).split()).strip()
            if not scenario:
                continue
            digest = sha256(f"{workflow.identity_key}:{scenario.casefold()}".encode()).hexdigest()[:24]
            identity = f"workflow_failure_{digest}"
            desired.setdefault(identity, (workflow, scenario))

    changed: set[str] = set()
    tracked = {
        row.identity_key: row
        for row in requirements
        if (row.activation_reason or "").startswith("workflow_failure:")
    }
    for identity, (workflow, scenario) in desired.items():
        row = by_identity.get(identity)
        if row is None:
            row = Requirement(
                project_id=project.id,
                identity_key=identity,
                title=f"Handling when {scenario}",
                description=f"Determine what should happen if {scenario}.",
                category="workflow_exception",
                status="missing",
                applicability="applicable",
                importance="medium",
                decision_owner="joint",
                evidence=[],
                activation_reason=f"workflow_failure:{workflow.id}:{scenario}",
                parent_requirement_ids=sorted(set(workflow.related_requirement_ids or [])),
                parent_capability_keys=[],
                active_parent_capability_keys=[],
                canonical_value=None,
                origin="rule_derived",
                manual_fields=[],
                disposition="included",
                review_state="clear",
            )
            db.add(row)
            db.flush()
            by_identity[identity] = row
            tracked[identity] = row
            changed.add(row.id)
            continue

        was_inactive = row.applicability == "not_applicable"
        updates = {
            "title": f"Handling when {scenario}",
            "description": f"Determine what should happen if {scenario}.",
            "applicability": "applicable",
            "activation_reason": f"workflow_failure:{workflow.id}:{scenario}",
            "parent_requirement_ids": sorted(set(workflow.related_requirement_ids or [])),
        }
        for field, value in updates.items():
            if field not in (row.manual_fields or []) and getattr(row, field) != value:
                setattr(row, field, value)
                changed.add(row.id)
        if was_inactive and "status" not in (row.manual_fields or []):
            row.status = "missing"
            row.canonical_value = None
            row.disposition = "included"
            row.uncertainty_reason = "This workflow exception became relevant again and needs confirmation."
            changed.add(row.id)

    for identity, row in tracked.items():
        if identity not in desired and row.applicability != "not_applicable":
            row.applicability = "not_applicable"
            changed.add(row.id)
    return tuple(sorted(changed))


def workflow_read(row: ProjectWorkflow) -> dict:
    return {
        "id": row.id,
        "identity_key": row.identity_key,
        "actor": row.actor,
        "goal": row.goal,
        "trigger": row.trigger,
        "preconditions": row.preconditions or [],
        "required_information": row.required_information or [],
        "steps": row.steps or [],
        "expected_outcome": row.expected_outcome,
        "alternatives": row.alternatives or [],
        "failure_scenarios": row.failure_scenarios or [],
        "business_rules": row.business_rules or [],
        "state_transitions": row.state_transitions or [],
        "recovery_paths": row.recovery_paths or [],
        "acceptance_criteria": row.acceptance_criteria or [],
        "related_goal_ids": row.related_goal_ids or [],
        "related_requirement_ids": row.related_requirement_ids or [],
        "evidence": row.evidence or [],
        "origin": row.origin,
        "review_state": row.review_state,
        "uncertainty_reason": row.uncertainty_reason,
    }

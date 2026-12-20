"""Evidence validation and stable persistence for business and user goals."""

from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import infer_disposition, requirement_identity
from app.models import Project, ProjectGoal
from app.schemas import AnalysisCandidate


def verify_goal_candidates(
    candidate: AnalysisCandidate, source_id: str, source_text: str
) -> tuple[list[dict], list[dict[str, str]]]:
    accepted: list[dict] = []
    review: list[dict[str, str]] = []
    for goal in candidate.goals:
        identity = requirement_identity(goal.description)
        evidence = []
        for citation in goal.evidence:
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
        if not identity:
            review.append({"title": goal.description, "reason": "The goal has no stable semantic identity."})
            continue
        if not evidence:
            review.append({
                "title": goal.description,
                "reason": "No exact source quotation supports this goal; it was not added to canonical project state.",
            })
            continue
        disposition, note = infer_disposition(goal.description, source_text, "included")
        if disposition in {"excluded", "conflicting"}:
            review.append({
                "title": goal.description,
                "reason": "The source excludes or contradicts this goal; review it before adding a canonical goal.",
            })
            continue
        status = goal.status.value
        if disposition == "uncertain" and status == "confirmed":
            status = "unclear"
        accepted.append({
            "candidate_key": goal.key,
            "identity_key": identity,
            "goal_type": goal.goal_type,
            "description": goal.description.strip(),
            "status": status,
            "evidence": evidence,
            "uncertainty_reason": note or goal.uncertainty_reason,
            "review_state": "required" if status == "unclear" else "clear",
        })
    return accepted, review


def reconcile_project_goals(
    db: Session, project: Project, candidates: list[dict]
) -> tuple[list[ProjectGoal], dict[str, str], tuple[str, ...]]:
    rows = db.scalars(
        select(ProjectGoal)
        .where(ProjectGoal.project_id == project.id)
        .order_by(ProjectGoal.created_at, ProjectGoal.id)
        .with_for_update()
    ).all()
    by_identity = {row.identity_key: row for row in rows}
    candidate_ids: dict[str, str] = {}
    changed: set[str] = set()
    for candidate in candidates:
        row = by_identity.get(candidate["identity_key"])
        if row is None:
            row = ProjectGoal(
                id=str(uuid5(NAMESPACE_URL, f"briefready:{project.id}:goal:{candidate['identity_key']}")),
                project_id=project.id,
                identity_key=candidate["identity_key"],
                goal_type=candidate["goal_type"],
                description=candidate["description"],
                status=candidate["status"],
                evidence=candidate["evidence"],
                uncertainty_reason=candidate["uncertainty_reason"],
                origin="ai",
                manual_fields=[],
                review_state=candidate["review_state"],
            )
            db.add(row)
            db.flush()
            rows.append(row)
            by_identity[row.identity_key] = row
            changed.add(row.id)
        else:
            before = (
                row.goal_type, row.description, row.status, row.uncertainty_reason,
                row.review_state, tuple((item.get("source_id"), item.get("quote")) for item in row.evidence or []),
            )
            manual = set(row.manual_fields or [])
            for field in ("goal_type", "description", "status", "uncertainty_reason", "review_state"):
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
            after = (
                row.goal_type, row.description, row.status, row.uncertainty_reason,
                row.review_state, tuple((item.get("source_id"), item.get("quote")) for item in row.evidence or []),
            )
            if before != after:
                changed.add(row.id)
        candidate_ids[candidate["candidate_key"]] = row.id
    rows.sort(key=lambda row: (row.goal_type, row.description.casefold()))
    return rows, candidate_ids, tuple(sorted(changed))


def goal_read(row: ProjectGoal) -> dict:
    return {
        "id": row.id,
        "identity_key": row.identity_key,
        "goal_type": row.goal_type,
        "description": row.description,
        "status": row.status,
        "evidence": row.evidence or [],
        "uncertainty_reason": row.uncertainty_reason,
        "origin": row.origin,
        "review_state": row.review_state,
    }

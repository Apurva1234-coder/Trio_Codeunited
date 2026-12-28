from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import Project, Requirement, RequirementConflict, RequirementEvidence, Source

AI_FIELDS = {
    "title",
    "description",
    "category",
    "status",
    "kind",
    "canonical_value",
    "importance",
    "decision_owner",
    "parent_goal_id",
    "disposition",
    "uncertainty_reason",
}


def _match_score(left: Requirement, candidate: dict) -> float:
    left_key = left.identity_key or requirement_identity(left.title)
    right_key = candidate["identity_key"]
    if left_key == right_key:
        return 1.0
    left_tokens = set(left_key.split())
    right_tokens = set(right_key.split())
    if left_tokens and right_tokens:
        overlap = len(left_tokens & right_tokens) / max(len(left_tokens), len(right_tokens))
        if overlap >= 0.84 and (
            left.category == candidate["category"]
            or "general" in {left.category, candidate["category"]}
        ):
            return overlap
    if left.category == candidate["category"] or "general" in {
        left.category,
        candidate["category"],
    }:
        return SequenceMatcher(None, left_key, right_key).ratio()
    return 0.0


def _find_match(
    existing: list[Requirement], candidate: dict
) -> tuple[Requirement | None, str | None]:
    exact = [
        row
        for row in existing
        if (row.identity_key or requirement_identity(row.title)) == candidate["identity_key"]
    ]
    if len(exact) == 1:
        return exact[0], None
    if len(exact) > 1:
        return None, "More than one existing requirement has this identity; review before merging."

    scored = sorted(
        ((_match_score(row, candidate), row) for row in existing),
        key=lambda item: item[0],
        reverse=True,
    )
    if not scored or scored[0][0] < 0.90:
        return None, None
    if len(scored) > 1 and scored[1][0] >= 0.90 and scored[0][0] - scored[1][0] < 0.04:
        return (
            None,
            "This request could match multiple existing requirements; review before merging.",
        )
    return scored[0][1], None


def _add_evidence(db: Session, requirement: Requirement, evidence: list[dict]) -> None:
    known = {(link.source_id, link.quote) for link in requirement.evidence_links}
    json_evidence = list(requirement.evidence or [])
    json_known = {(item.get("source_id"), item.get("quote")) for item in json_evidence}
    for item in evidence:
        marker = (item["source_id"], item["quote"])
        if marker not in known:
            # Attach through the relationship so subsequent reconciliation of the
            # same row sees pending evidence even with autoflush disabled.
            requirement.evidence_links.append(
                RequirementEvidence(
                    source_id=item["source_id"],
                    quote=item["quote"],
                    start_offset=item["start_offset"],
                    end_offset=item["end_offset"],
                    verified=True,
                )
            )
            known.add(marker)
        if marker not in json_known:
            json_evidence.append(item)
            json_known.add(marker)
    requirement.evidence = json_evidence


def _record_conflict(
    db: Session,
    requirement: Requirement,
    source: Source,
    previous: str,
    incoming: str,
    summary: str,
) -> None:
    exists = db.scalar(
        select(RequirementConflict.id).where(
            RequirementConflict.requirement_id == requirement.id,
            RequirementConflict.source_id == source.id,
            RequirementConflict.resolution_status == "open",
            RequirementConflict.previous_disposition == previous,
            RequirementConflict.incoming_disposition == incoming,
        )
    )
    if not exists:
        requirement.conflicts.append(
            RequirementConflict(
                source_id=source.id,
                previous_disposition=previous,
                incoming_disposition=incoming,
                summary=summary,
            )
        )
    requirement.review_state = "required"
    if "status" not in (requirement.manual_fields or []):
        requirement.status = "unclear"
        requirement.disposition = "conflicting"
        requirement.uncertainty_reason = summary


def reconcile_requirements(
    db: Session,
    project: Project,
    source: Source,
    candidates: list[dict],
) -> tuple[list[Requirement], dict[str, str], list[dict]]:
    existing = db.scalars(
        select(Requirement)
        .where(Requirement.project_id == project.id)
        .order_by(Requirement.created_at, Requirement.id)
        .with_for_update()
    ).all()
    by_id = {row.id: row for row in existing}
    candidate_to_requirement: dict[str, str] = {}
    review_items: list[dict] = []

    for candidate in candidates:
        row, match_issue = _find_match(existing, candidate)
        if match_issue:
            review_items.append({"title": candidate["title"], "reason": match_issue})
            continue
        if row is None:
            row = Requirement(project_id=project.id, **candidate)
            db.add(row)
            db.flush()
            existing.append(row)
            by_id[row.id] = row
            if candidate["disposition"] == "conflicting":
                _record_conflict(
                    db,
                    row,
                    source,
                    "included",
                    "excluded",
                    candidate.get("uncertainty_reason")
                    or "The source contains conflicting scope decisions.",
                )
        else:
            old_disposition = row.disposition or "included"
            incoming_disposition = candidate["disposition"]
            manual_fields = set(row.manual_fields or [])

            if row.review_state == "required":
                # An open conflict remains authoritative until a person resolves it.
                pass
            elif (
                old_disposition in {"included", "excluded"}
                and incoming_disposition in {"included", "excluded"}
                and old_disposition != incoming_disposition
            ):
                summary = "A newer source states a scope decision that conflicts with previously recorded evidence. Review both sources before changing the project decision."
                _record_conflict(
                    db,
                    row,
                    source,
                    old_disposition,
                    incoming_disposition,
                    summary,
                )
            elif (
                row.kind == "decision"
                and row.canonical_value is not None
                and candidate.get("canonical_value") is not None
                and row.canonical_value != candidate["canonical_value"]
            ):
                _record_conflict(
                    db,
                    row,
                    source,
                    old_disposition,
                    incoming_disposition,
                    "A new source gives a different value for this project decision. Review both sources before replacing the confirmed choice.",
                )
            else:
                for field in AI_FIELDS:
                    if field in manual_fields:
                        continue
                    incoming_value = candidate.get(field)
                    if field == "parent_goal_id" and incoming_value is None:
                        continue
                    if (
                        field == "status"
                        and incoming_value == "missing"
                        and row.status in {"confirmed", "unclear"}
                    ) and not (
                        row.kind == "decision"
                        and row.canonical_value is None
                        and "status" not in manual_fields
                    ):
                        continue
                    if field in {"status", "disposition"} and not candidate.get("evidence"):
                        continue
                    if incoming_value is not None:
                        setattr(row, field, incoming_value)
                row.identity_key = row.identity_key or candidate["identity_key"]
                row.origin = "manual" if manual_fields else "ai"

        _add_evidence(db, row, candidate.get("evidence", []))
        candidate_to_requirement[candidate["identity_key"]] = row.id

    rows = list(by_id.values())
    rows.sort(key=lambda item: (item.status != "confirmed", item.title.casefold()))
    return rows, candidate_to_requirement, review_items


def mark_manual_fields(requirement: Requirement, fields: set[str]) -> None:
    requirement.manual_fields = sorted(set(requirement.manual_fields or []) | fields)
    requirement.origin = "manual"

"""Context-aware discovery coverage derived from canonical project state."""

from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import ProjectCapability, ProjectWorkflow, Requirement
from app.registries.service import CAPABILITY_REGISTRY

DIMENSION_LABELS = {
    "purpose": "Purpose and business value",
    "actor_responsibility": "Actors and responsibilities",
    "trigger": "Workflow trigger",
    "preconditions": "Preconditions",
    "inputs": "Required information and inputs",
    "main_behavior": "Main behavior",
    "alternatives": "Alternative behavior",
    "exceptions": "Exceptions and failures",
    "state_transitions": "State changes",
    "business_rules": "Business rules",
    "data_lifecycle": "Data ownership and lifecycle",
    "permissions": "Access and permissions",
    "integrations": "External integrations",
    "operational_constraints": "Operational constraints",
    "quality_expectations": "Quality expectations",
    "acceptance_criteria": "Acceptance criteria",
    "dependencies": "Dependencies",
    "completion": "Successful completion",
    "recovery": "Recovery and reversal",
}

BASE_PROJECT_DIMENSIONS = (
    "purpose",
    "actor_responsibility",
    "main_behavior",
    "completion",
    "acceptance_criteria",
)

WORKFLOW_FIELDS = {
    "purpose": "goal",
    "actor_responsibility": "actor",
    "trigger": "trigger",
    "preconditions": "preconditions",
    "inputs": "required_information",
    "main_behavior": "steps",
    "alternatives": "alternatives",
    "exceptions": "failure_scenarios",
    "state_transitions": "state_transitions",
    "business_rules": "business_rules",
    "acceptance_criteria": "acceptance_criteria",
    "completion": "expected_outcome",
    "recovery": "recovery_paths",
}

CATEGORY_TERMS = {
    "inputs": ("input", "data", "information", "upload"),
    "business_rules": ("business", "policy", "rule", "pricing", "commercial"),
    "data_lifecycle": ("data", "storage", "privacy", "retention", "recovery", "delete"),
    "permissions": ("access", "permission", "role", "account", "member"),
    "integrations": ("integration", "external", "payment", "notification", "sharing"),
    "operational_constraints": ("constraint", "operation", "performance", "availability"),
    "quality_expectations": ("quality", "security", "privacy", "accessibility", "performance"),
    "acceptance_criteria": ("acceptance", "completion", "success criteria", "done"),
    "dependencies": ("dependency", "integration", "prerequisite"),
    "state_transitions": ("state", "status", "failure", "refund", "cancel", "change"),
    "recovery": ("recovery", "refund", "cancel", "restore", "retry"),
}

IMPORTANCE = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def _has_content(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True


def _decision_state(rows: list[Requirement]) -> str:
    if any(row.review_state == "required" for row in rows):
        return "awaiting_review"
    if any(row.disposition == "conflicting" or row.status == "unclear" for row in rows):
        return "unclear"
    if all(
        row.status == "confirmed"
        and row.review_state == "clear"
        and row.disposition == "included"
        for row in rows
    ):
        return "understood"
    if any(row.status == "confirmed" for row in rows):
        return "partially_understood"
    return "unexplored"


def _dimension_state(
    dimension: str,
    decision_rows: list[Requirement],
    linked_requirements: list[Requirement],
    workflows: list[ProjectWorkflow],
) -> tuple[str, list[str], str]:
    if decision_rows:
        state = _decision_state(decision_rows)
        rationale = (
            f"Assessed from {len(decision_rows)} canonical decision record(s)."
        )
        return state, [row.id for row in decision_rows], rationale

    workflow_field = WORKFLOW_FIELDS.get(dimension)
    values: list[tuple[ProjectWorkflow, object]] = []
    if workflow_field:
        values = [
            (workflow, getattr(workflow, workflow_field, None))
            for workflow in workflows
            if _has_content(getattr(workflow, workflow_field, None))
            and workflow.review_state != "rejected"
        ]
    if values:
        ids = sorted({req_id for workflow, _ in values for req_id in workflow.related_requirement_ids or []})
        state = (
            "awaiting_review"
            if any(workflow.review_state == "required" for workflow, _ in values)
            else "understood"
        )
        return state, ids, f"Supported by reviewed workflow detail for {len(values)} workflow(s)."

    terms = CATEGORY_TERMS.get(dimension, ())
    relevant = [
        row for row in linked_requirements
        if any(term in f"{row.category} {row.title} {row.description}".casefold() for term in terms)
        and row.disposition != "excluded"
    ]
    if relevant:
        state = _decision_state(relevant)
        return (
            "partially_understood" if state == "understood" else state,
            [row.id for row in relevant],
            "Related requirements provide partial context, but no specific decision or workflow detail fully covers this dimension.",
        )

    if linked_requirements:
        return (
            "unexplored",
            [row.id for row in linked_requirements],
            "The capability is supported by project requirements, but this applicable analysis dimension has no recorded behavior or decision yet.",
        )
    return "unexplored", [], "No project evidence currently covers this applicable analysis dimension."


def assess_project_coverage(db: Session, project_id: str) -> dict:
    """Assess applicable dimensions without turning unknowns into requirements or facts."""
    capabilities = db.scalars(
        select(ProjectCapability).where(ProjectCapability.project_id == project_id)
    ).all()
    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == project_id)
    ).all()
    workflows = db.scalars(
        select(ProjectWorkflow).where(ProjectWorkflow.project_id == project_id)
    ).all()

    requirements_by_id = {row.id: row for row in requirements}
    requirements_by_identity: dict[str, list[Requirement]] = {}
    for row in requirements:
        requirements_by_identity.setdefault(requirement_identity(row.identity_key or row.title), []).append(row)
    definitions = {item.key: item for item in CAPABILITY_REGISTRY.capabilities}

    records: list[dict] = []
    gaps: list[dict] = []
    for capability in capabilities:
        definition = definitions.get(capability.capability_key)
        dimensions = definition.analysis_dimensions if definition else list(BASE_PROJECT_DIMENSIONS)
        decision_map = definition.dimension_decisions if definition else {}
        linked = [
            requirements_by_id[item]
            for item in capability.requirement_ids or []
            if item in requirements_by_id
        ]
        relevant_workflows = [
            workflow for workflow in workflows
            if set(workflow.related_requirement_ids or []).intersection(capability.requirement_ids or [])
            and workflow.review_state != "rejected"
        ]
        for dimension in dimensions:
            mapped = [
                row
                for identity in decision_map.get(dimension, [])
                for row in requirements_by_identity.get(requirement_identity(identity), [])
            ]
            if capability.review_state == "required":
                applicability, state = "undecided", "awaiting_review"
                ids = [row.id for row in linked]
                rationale = "This capability proposal needs developer review before its coverage can drive client clarification."
            elif not capability.active or capability.review_state == "rejected":
                applicability, state = "not_applicable", "not_applicable"
                ids = [row.id for row in linked]
                rationale = "The capability is inactive or rejected; its analysis dimensions are not part of current scope."
            else:
                applicability = "applicable"
                state, ids, rationale = _dimension_state(dimension, mapped, linked, relevant_workflows)

            identity = f"{project_id}:{capability.capability_key}:{dimension}"
            gap_id = sha256(identity.encode()).hexdigest()[:24]
            support_ids = sorted(set(ids) | {row.id for row in linked})
            importance = max(
                (IMPORTANCE.get(row.importance, 2) for row in linked), default=1
            )
            impact = "critical" if importance == 4 else "high" if importance >= 3 else "medium"
            record = {
                "id": gap_id,
                "capability_id": capability.id,
                "capability_key": capability.capability_key,
                "capability_label": capability.label or (definition.label if definition else capability.capability_key.replace("_", " ").title()),
                "dimension": dimension,
                "dimension_label": DIMENSION_LABELS[dimension],
                "applicability": applicability,
                "state": state,
                "requirement_ids": support_ids,
                "rationale": rationale,
                "impact": impact,
                "review_state": capability.review_state,
            }
            records.append(record)
            if state in {"partially_understood", "unclear", "unexplored", "awaiting_review"}:
                owner = "developer" if dimension in {
                    "operational_constraints", "quality_expectations", "dependencies",
                    "acceptance_criteria",
                } else "client"
                action = "review_capability" if state == "awaiting_review" else (
                    "ask_client" if mapped and owner == "client" else "developer_review"
                )
                gaps.append({
                    "id": gap_id,
                    "capability_id": capability.id,
                    "capability_key": capability.capability_key,
                    "capability_label": record["capability_label"],
                    "dimension": dimension,
                    "dimension_label": DIMENSION_LABELS[dimension],
                    "state": state,
                    "reason": rationale,
                    "requirement_ids": support_ids,
                    "owner": owner,
                    "recommended_action": action,
                    "impact": impact,
                })

    counts: dict[str, int] = {}
    for record in records:
        counts[record["state"]] = counts.get(record["state"], 0) + 1
    return {
        "records": records,
        "gaps": gaps,
        "summary": {
            "assessed_dimensions": len(records),
            "understood": counts.get("understood", 0),
            "partially_understood": counts.get("partially_understood", 0),
            "unclear": counts.get("unclear", 0),
            "unexplored": counts.get("unexplored", 0),
            "awaiting_review": counts.get("awaiting_review", 0),
            "not_applicable": counts.get("not_applicable", 0),
            "open_gaps": len(gaps),
        },
    }

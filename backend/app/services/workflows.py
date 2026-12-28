"""Evidence validation and stable persistence for interpreted user workflows."""

import re
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import Project, ProjectWorkflow, Requirement
from app.schemas import AnalysisCandidate

_SUPPORTED_ACTIVITY_VERB = re.compile(
    r"\b(browse|view|requests?|submit|choose|choice|select(?:ion)?|book|reserve|create|edit|update|upload|"
    r"review|approve|measure|record|export|monitor|track|analy[sz]e|calculate|compare|"
    r"schedule|receive|send|manage|publish|share|download|search|filter|order|purchase)\b",
    re.IGNORECASE,
)
_EXPLICIT_ACTOR = re.compile(
    r"\b(customers?|people|visitors?|guests?|users?|clients?|patients?|staff|employees?|"
    r"managers?|researchers?|students?|operators?)\b",
    re.IGNORECASE,
)


def propose_evidence_linked_user_workflow(
    candidate: AnalysisCandidate, source_text: str
) -> AnalysisCandidate:
    """Provide a reviewable skeleton when Gemini omits an explicit source-backed flow."""
    if any(
        evidence.quote.strip() and evidence.quote.strip() in source_text
        for workflow in candidate.workflows
        for evidence in workflow.evidence
    ):
        return candidate

    grouped: dict[str, list[tuple[int, object, str, str]]] = {}
    for requirement in candidate.requirements:
        if requirement.status.value != "confirmed" or requirement.disposition != "included":
            continue
        title = requirement.title.strip()
        if not title:
            continue
        valid_quotes = [
            evidence.quote.strip()
            for evidence in requirement.evidence
            if evidence.quote.strip() and evidence.quote.strip() in source_text
        ]
        if not valid_quotes:
            continue
        if not _SUPPORTED_ACTIVITY_VERB.search(title) and not any(
            _SUPPORTED_ACTIVITY_VERB.search(quote) for quote in valid_quotes
        ):
            continue
        start = min(source_text.find(quote) for quote in valid_quotes)
        sentence = next(
            (
                value for value in re.split(r"(?<=[.!?])\s+|\n+", source_text)
                if any(quote in value for quote in valid_quotes)
            ),
            "",
        )
        actor_match = _EXPLICIT_ACTOR.search(sentence)
        if not actor_match:
            continue
        actor_word = actor_match.group(1).casefold()
        actor_group = "end user" if actor_word in {
            "customer", "customers", "people", "person", "persons", "visitor", "visitors",
            "guest", "guests", "user", "users", "client", "clients",
        } else actor_word.rstrip("s")
        grouped.setdefault(actor_group, []).append((start, requirement, valid_quotes[0], actor_word))

    viable = [items for items in grouped.values() if len(items) >= 2]
    if not viable:
        return candidate
    activities = min(viable, key=lambda items: min(item[0] for item in items))
    activities.sort(key=lambda item: item[0])
    source_actor = activities[0][3]
    actor = "People / customers" if source_actor in {"people", "customer", "customers"} else source_actor.title()
    related_titles = list(dict.fromkeys(item[1].title for item in activities))
    goal = next(
        (
            item
            for item in candidate.goals
            if item.status.value == "confirmed"
            and any(
                evidence.quote.strip() and evidence.quote.strip() in source_text
                for evidence in item.evidence
            )
        ),
        None,
    )
    if goal:
        workflow_goal = goal.description.strip()
        related_goal_keys = [goal.key]
    else:
        workflow_goal = "; ".join(related_titles)
        related_goal_keys = []
    steps = []
    evidence_quotes = []
    for _, requirement, quote, _ in activities:
        matches = list(_SUPPORTED_ACTIVITY_VERB.finditer(quote))
        phrases = []
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(quote)
            segment = quote[match.start():end]
            boundary = re.search(r"\b(and|but|though|then|or|while|after|before)\b|[.!?;,\n]", segment, re.IGNORECASE)
            if boundary:
                segment = segment[:boundary.start()]
            phrase = " ".join(segment.split()).strip(" .:-")
            phrase = phrase[:1].upper() + phrase[1:] if phrase else phrase
            if phrase and phrase.casefold() not in {item.casefold() for item in phrases}:
                phrases.append(phrase)
        if not phrases:
            label = requirement.title.strip().rstrip(".")
            label = re.sub(r"\b(?:selection|choice)$", "", label, flags=re.IGNORECASE).strip()
            if (
                re.search(r"\b(pickup date|date|time|slot)\b", requirement.title, re.IGNORECASE)
                and not re.search(r"\b(choose|select|pick)\b", label, re.IGNORECASE)
            ):
                label = f"Choose {label.casefold()}"
            phrases.append(label)
        for phrase in phrases:
            if phrase.casefold() not in {item.casefold() for item in steps}:
                steps.append(phrase)
        if quote not in evidence_quotes:
            evidence_quotes.append(quote)

    workflow_data = candidate.model_dump(mode="json")
    workflow_data["workflows"].append({
        "key": re.sub(r"[^a-z0-9]+", "_", f"{actor} {workflow_goal}".casefold()).strip("_"),
        "actor": actor,
        "goal": workflow_goal,
        "trigger": "",
        "preconditions": [],
        "required_information": [],
        "steps": steps,
        "expected_outcome": workflow_goal,
        "alternatives": [],
        "failure_scenarios": [],
        "business_rules": [],
        "state_transitions": [],
        "recovery_paths": [],
        "acceptance_criteria": [],
        "related_goal_keys": related_goal_keys,
        "related_requirement_titles": related_titles,
        "evidence": [{"quote": quote} for quote in evidence_quotes],
        "uncertainty_reason": "Review the proposed sequence and add only client-confirmed rules or exceptions.",
    })
    return AnalysisCandidate.model_validate(workflow_data)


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


def invalidate_linked_workflows(db: Session, project: Project, requirement_ids: set[str]) -> tuple[str, ...]:
    """Keep accepted workflow text for review when a linked decision changes."""
    changed = []
    for workflow in db.scalars(select(ProjectWorkflow).where(ProjectWorkflow.project_id == project.id)):
        if workflow.review_state == "accepted" and requirement_ids.intersection(workflow.related_requirement_ids or []):
            workflow.review_state = "required"
            workflow.uncertainty_reason = "A linked client decision changed. Review this previously accepted workflow."
            changed.append(workflow.id)
    return tuple(sorted(changed))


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
        if workflow.review_state != "accepted" and not (
            workflow.review_state == "required" and workflow.uncertainty_reason ==
            "A linked client decision changed. Review this previously accepted workflow."
        ):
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

"""Deterministic, bounded expansion of capability-specific decisions."""

import re
import unicodedata
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import requirement_identity
from app.models import Requirement
from app.registries.service import CAPABILITY_REGISTRY

MAX_EXPANSION_PASSES = 8
MAX_GENERATED_REQUIREMENTS = 64


@dataclass(frozen=True)
class ExpansionResult:
    changed_ids: tuple[str, ...]
    active_capabilities: tuple[str, ...]
    truncated: bool = False


def _row_value(row: Requirement | None):
    if row is None:
        return None
    if row.disposition == "excluded":
        return {"__state__": "excluded"}
    if row.status in {"missing", "unclear"} or row.disposition in {"conflicting", "uncertain"}:
        return {"__state__": "unknown"}
    if row.canonical_value is not None:
        return row.canonical_value
    if row.status == "confirmed" and row.disposition not in {"conflicting", "uncertain"}:
        return {"__state__": "known"}
    return None


def _condition_value(condition, decisions: dict[str, Requirement]) -> bool | None:
    row = decisions.get(requirement_identity(condition.decision_identity))
    actual = _row_value(row)
    op = condition.operator
    if op == "known":
        return actual is not None and actual != {"__state__": "unknown"}
    if op == "unknown":
        return actual is None or actual == {"__state__": "unknown"}
    if op == "exists":
        if actual is None or actual == {"__state__": "unknown"}:
            return None
        return bool(actual) if isinstance(actual, (str, list, dict)) else True
    if op == "excluded":
        return actual == {"__state__": "excluded"}
    if op == "included":
        if actual == {"__state__": "excluded"}:
            return False
        return None if actual is None or actual == {"__state__": "unknown"} else True
    if actual is None or actual in ({"__state__": "unknown"}, {"__state__": "excluded"}):
        return None
    expected = condition.value
    if op == "equals":
        return actual == expected
    if op == "not_equals":
        return actual != expected
    actual_values = actual if isinstance(actual, list) else [actual]
    if op == "contains":
        return isinstance(actual, (str, list)) and expected in actual
    if op == "any_of":
        expected_values = expected if isinstance(expected, list) else [expected]
        return any(value in expected_values for value in actual_values)
    if op == "all_of":
        expected_values = expected if isinstance(expected, list) else [expected]
        return all(value in actual_values for value in expected_values)
    return None


def _evaluate(capability, decisions: dict[str, Requirement]) -> bool | None:
    values = [_condition_value(item, decisions) for item in capability.activation_conditions]
    if not values:
        supported, uncertain = _requirements_supporting(capability, decisions)
        if supported:
            return True
        return None if uncertain else False
    if capability.activation_mode == "all":
        if False in values:
            return False
        return True if all(value is True for value in values) else None
    if True in values:
        return True
    return False if all(value is False for value in values) else None


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", without_marks).strip()


def _contains_phrase(text: str, phrase: str) -> bool:
    normalized_text = f" {_normalize(text)} "
    normalized_phrase = _normalize(phrase)
    return bool(normalized_phrase) and f" {normalized_phrase} " in normalized_text


def _requirements_supporting(capability, decisions: dict[str, Requirement]):
    supported = []
    uncertain = []
    aliases = [capability.label, *capability.aliases]
    for row in decisions.values():
        if row.applicability != "applicable" or not row.evidence:
            continue
        text = " ".join(
            [row.title, row.description, row.category]
            + [str(item.get("quote", "")) for item in row.evidence if isinstance(item, dict)]
        )
        if not any(_contains_phrase(text, alias) for alias in aliases):
            continue
        if row.status == "confirmed" and row.disposition not in {"excluded", "conflicting", "uncertain"}:
            supported.append(row)
        elif row.status == "unclear" or row.disposition in {"conflicting", "uncertain"}:
            uncertain.append(row)
    return supported, uncertain


def expand_capability_requirements(
    db: Session,
    project_id: str,
    *,
    max_passes: int = MAX_EXPANSION_PASSES,
    max_generated: int = MAX_GENERATED_REQUIREMENTS,
) -> ExpansionResult:
    """Create stable derived decisions and update only their applicability state.

    Parent decisions remain authoritative. Unknown conditions create conditional rows that are
    retained for traceability but are omitted from client questions and readiness calculations.
    A false condition deactivates a derived slot without deleting its history or evidence.
    """
    rows = db.scalars(
        select(Requirement).where(Requirement.project_id == project_id).order_by(Requirement.id)
    ).all()
    by_identity = {
        requirement_identity(row.identity_key or row.title): row for row in rows
    }
    changed: set[str] = set()
    generated = 0
    active: set[str] = set()
    truncated = False
    for _ in range(max_passes):
        pass_changed = False
        for capability in CAPABILITY_REGISTRY.capabilities:
            # A module is only in scope when its parent decision exists. A missing decision
            # within an existing parent keeps expansion conditional; an unrelated project
            # with no such decision must not inherit every registry module.
            if capability.activation_conditions and any(
                requirement_identity(condition.decision_identity) not in by_identity
                for condition in capability.activation_conditions
            ):
                continue
            result = _evaluate(capability, by_identity)
            if result is True:
                active.add(capability.key)
            if result is False:
                applicability = "not_applicable"
            elif result is None:
                applicability = "conditional"
            else:
                applicability = "applicable"
            if capability.activation_conditions:
                parent_rows = [
                    by_identity.get(requirement_identity(condition.decision_identity))
                    for condition in capability.activation_conditions
                ]
            else:
                supported, uncertain = _requirements_supporting(capability, by_identity)
                parent_rows = supported or uncertain
            parent_ids = sorted({row.id for row in parent_rows if row is not None})
            explanation = (
                f"Activated by the {capability.label} capability rule."
                if result is True
                else f"Conditionally relevant to {capability.label}; its activation decision is unresolved."
                if result is None
                else f"Not applicable because the {capability.label} activation condition was not met."
            )
            for slot in capability.generated_requirement_slots:
                identity = requirement_identity(slot.identity)
                row = by_identity.get(identity)
                if row is None and result is False:
                    continue
                if row is None:
                    if generated >= max_generated:
                        truncated = True
                        continue
                    row = Requirement(
                        id=str(uuid5(NAMESPACE_URL, f"briefready:{project_id}:derived:{identity}")),
                        project_id=project_id,
                        identity_key=identity,
                        title=slot.title,
                        description=slot.description,
                        category=slot.category,
                        status="missing",
                        applicability=applicability,
                        importance=slot.importance,
                        decision_owner=slot.decision_owner,
                        evidence=[],
                        uncertainty_reason=(
                            "This decision becomes relevant only if the related capability is selected."
                            if result is None else "This applicable decision has not been specified yet."
                            if result is True else None
                        ),
                        activation_reason=explanation,
                        parent_requirement_ids=parent_ids,
                        parent_capability_keys=[capability.key],
                        origin="rule_derived",
                        manual_fields=[],
                        disposition="included",
                        review_state="clear",
                    )
                    db.add(row)
                    db.flush()
                    rows.append(row)
                    by_identity[identity] = row
                    generated += 1
                    changed.add(row.id)
                    pass_changed = True
                    continue

                fields = {
                    "applicability": applicability,
                    "activation_reason": explanation,
                    "parent_requirement_ids": parent_ids,
                    "parent_capability_keys": sorted(
                        set(row.parent_capability_keys or []) | {capability.key}
                    ),
                }
                for field, value in fields.items():
                    if getattr(row, field) != value:
                        setattr(row, field, value)
                        changed.add(row.id)
                        pass_changed = True
                if result is not None and not row.manual_fields and row.origin == "rule_derived":
                    expected_reason = (
                        "This decision becomes relevant only if the related capability is selected."
                        if result is None else "This applicable decision has not been specified yet."
                        if row.status == "missing" else None
                    )
                    if row.uncertainty_reason != expected_reason:
                        row.uncertainty_reason = expected_reason
                        changed.add(row.id)
                        pass_changed = True
        if not pass_changed:
            break
    else:
        truncated = True
    return ExpansionResult(tuple(sorted(changed)), tuple(sorted(active)), truncated)

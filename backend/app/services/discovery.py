"""Deterministic, bounded expansion of capability-specific decisions."""

import re
import unicodedata
from dataclasses import dataclass
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import infer_disposition, requirement_identity
from app.models import ProjectCapability, Requirement
from app.registries.service import CAPABILITY_REGISTRY, capability_keys_for_requirement
from app.schemas import AnalysisCandidate

MAX_EXPANSION_PASSES = 8
MAX_GENERATED_REQUIREMENTS = 64
MAX_GAP_INVESTIGATION_TARGETS = 12
HIGH_IMPACT_DIMENSIONS = {
    "exceptions",
    "state_transitions",
    "business_rules",
    "permissions",
    "integrations",
    "dependencies",
    "acceptance_criteria",
    "recovery",
}
WORKFLOW_COVERAGE_FIELDS = {
    "exceptions": "failure_scenarios",
    "state_transitions": "state_transitions",
    "business_rules": "business_rules",
    "acceptance_criteria": "acceptance_criteria",
    "recovery": "recovery_paths",
}


@dataclass(frozen=True)
class ExpansionResult:
    changed_ids: tuple[str, ...]
    active_capabilities: tuple[str, ...]
    truncated: bool = False


@dataclass(frozen=True)
class _GapCapability:
    key: str
    registry_key: str | None
    label: str
    supporting_requirement_titles: list[str]
    unresolved_decisions: list[str]
    source_backed: bool = False


def reconcile_project_capability_decisions(db: Session, project_id: str) -> tuple[str, ...]:
    """Persist missing decisions only after their project-scoped capability is approved."""
    capabilities = db.scalars(
        select(ProjectCapability).where(ProjectCapability.project_id == project_id)
    ).all()
    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == project_id)
    ).all()
    # These generated identities are opaque stable keys; normalizing them as prose would
    # change underscores and make the same proposal look new on every reconciliation.
    by_identity = {row.identity_key: row for row in requirements if row.identity_key}
    desired: dict[str, tuple[list[ProjectCapability], str]] = {}
    for capability in capabilities:
        if not capability.active or capability.review_state != "approved":
            continue
        for decision in capability.decision_proposals or []:
            decision = " ".join(str(decision).split()).strip()
            identity = requirement_identity(decision)
            if not identity:
                continue
            key = sha256(identity.encode()).hexdigest()[:20]
            requirement_identity_key = f"semantic_capability_decision_{key}"
            if requirement_identity_key not in desired:
                desired[requirement_identity_key] = ([], decision)
            desired[requirement_identity_key][0].append(capability)

    changed: set[str] = set()
    tracked = {
        row.identity_key: row
        for row in requirements
        if (row.activation_reason or "").startswith("semantic_capability:")
    }
    for identity, (supporting_capabilities, decision) in desired.items():
        capability = supporting_capabilities[0]
        capability_keys = sorted({item.capability_key for item in supporting_capabilities})
        parent_ids = sorted({
            requirement_id
            for item in supporting_capabilities
            for requirement_id in (item.requirement_ids or [])
        })
        row = by_identity.get(identity)
        if row is None:
            row = Requirement(
                project_id=project_id,
                identity_key=identity,
                title=decision[0].upper() + decision[1:],
                description=(
                    f"Clarify {decision} for the {', '.join(capability_keys)} capability."
                ),
                category="project_specific_decision",
                status="missing",
                kind="decision",
                applicability="applicable",
                importance="high",
                decision_owner="joint",
                evidence=[],
                activation_reason=f"semantic_capability:{capability.id}:{requirement_identity(decision)}",
                parent_requirement_ids=parent_ids,
                parent_capability_keys=capability_keys,
                active_parent_capability_keys=capability_keys,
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
            "applicability": "applicable",
            "parent_requirement_ids": parent_ids,
            "parent_capability_keys": sorted(
                set(row.parent_capability_keys or []) | set(capability_keys)
            ),
            "active_parent_capability_keys": capability_keys,
        }
        for field, value in updates.items():
            if field not in (row.manual_fields or []) and getattr(row, field) != value:
                setattr(row, field, value)
                changed.add(row.id)
        if was_inactive and "status" not in (row.manual_fields or []):
            row.status = "missing"
            row.canonical_value = None
            row.disposition = "included"
            changed.add(row.id)

    for identity, row in tracked.items():
        if identity in desired or row.applicability == "not_applicable":
            continue
        row.applicability = "not_applicable"
        row.active_parent_capability_keys = []
        if "status" not in (row.manual_fields or []) and row.status == "confirmed":
            row.status = "unclear"
            row.canonical_value = None
            row.review_state = "required"
        changed.add(row.id)
    return tuple(sorted(changed))


def candidate_gap_targets(
    candidate: AnalysisCandidate, source_text: str | None = None
) -> list[dict]:
    """Return bounded backend-derived investigation targets, not generated requirements."""
    requirements = {
        requirement_identity(item.title): item for item in candidate.requirements
    }
    definitions = {item.key: item for item in CAPABILITY_REGISTRY.capabilities}
    targets: dict[tuple[str, str], dict] = {}

    # The first semantic pass can miss a registered capability even when it captured
    # a clear, evidence-backed requirement. Reuse the same reviewed alias resolver as
    # architecture discovery, but only derive these supplemental targets from quotes
    # that are exact substrings of the original source. This avoids sending speculative
    # or unsupported registry matches to the targeted model pass.
    capabilities = list(candidate.capabilities)
    if source_text is not None:
        existing_registry_keys = {
            item.registry_key or item.key for item in candidate.capabilities
        }
        derived: dict[str, list[str]] = {}
        for requirement in candidate.requirements:
            verified_quotes = [
                evidence.quote.strip()
                for evidence in requirement.evidence
                if evidence.quote.strip() and evidence.quote.strip() in source_text
            ]
            if not verified_quotes:
                continue
            requirement_data = requirement.model_dump(mode="json")
            inferred_disposition, _ = infer_disposition(
                requirement.title, source_text, requirement.disposition
            )
            requirement_data["disposition"] = inferred_disposition
            requirement_data["evidence"] = [
                {"quote": quote} for quote in verified_quotes
            ]
            for key in capability_keys_for_requirement(requirement_data, evidence_only=True):
                if key not in existing_registry_keys:
                    derived.setdefault(key, []).append(requirement.title)
        for key, supporting_titles in derived.items():
            definition = definitions[key]
            capabilities.append(
                _GapCapability(
                    key=key,
                    registry_key=key,
                    label=definition.label,
                    supporting_requirement_titles=supporting_titles,
                    unresolved_decisions=[],
                    source_backed=True,
                )
            )

    for capability in capabilities:
        registry_key = capability.registry_key or capability.key
        definition = definitions.get(registry_key)
        linked = [
            requirements[requirement_identity(title)]
            for title in capability.supporting_requirement_titles
            if requirement_identity(title) in requirements
        ]
        if source_text is not None:
            capability_disposition, _ = infer_disposition(
                capability.label, source_text, "included"
            )
            source_backed_requirements = [
                item
                for item in linked
                if infer_disposition(item.title, source_text, item.disposition)[0] == "included"
                and item.status == "confirmed"
                and getattr(item, "applicability", "applicable") == "applicable"
                and item.disposition == "included"
                and any(
                    evidence.quote.strip() in source_text
                    for evidence in item.evidence
                    if evidence.quote.strip()
                )
            ]
            capability_quotes = [
                evidence.quote.strip()
                for evidence in getattr(capability, "evidence", [])
                if evidence.quote.strip() and evidence.quote.strip() in source_text
            ]
            source_supported = bool(
                getattr(capability, "source_backed", False)
                or (source_backed_requirements and capability_quotes)
            )
            if capability_disposition != "included" or not source_supported:
                continue
        if not linked:
            continue
        if linked and all(item.disposition == "excluded" for item in linked):
            continue
        patterned_decisions = (
            [
                (dimension, identity)
                for dimension, identities in definition.dimension_decisions.items()
                if dimension in HIGH_IMPACT_DIMENSIONS
                for identity in identities
            ]
            if definition
            else []
        )
        # Coverage dimensions without a canonical decision mapping are diagnostic,
        # not requirements. Still give one bounded second pass a chance to decide
        # whether a high-impact gap is relevant when the source-backed capability
        # and its workflow leave that dimension unexplored.
        uncovered_dimensions = []
        if definition or not capability.unresolved_decisions:
            mapped_dimensions = set(definition.dimension_decisions) if definition else set()
            related_requirement_ids = {
                requirement_identity(item.title) for item in linked
            }
            covered_workflow_dimensions = {
                dimension
                for dimension, field in WORKFLOW_COVERAGE_FIELDS.items()
                if any(
                    related_requirement_ids.intersection(
                        requirement_identity(title)
                        for title in workflow.related_requirement_titles
                    )
                    and getattr(workflow, field)
                    and (
                        source_text is None
                        or any(
                            evidence.quote.strip() in source_text
                            for evidence in workflow.evidence
                            if evidence.quote.strip()
                        )
                    )
                    for workflow in candidate.workflows
                )
            }
            uncovered_dimensions = [
                dimension
                for dimension in (definition.analysis_dimensions if definition else ["business_rules", "acceptance_criteria"])
                if dimension in HIGH_IMPACT_DIMENSIONS
                and dimension not in mapped_dimensions
                and dimension not in covered_workflow_dimensions
            ]
        proposed_decisions = [
            ("project_specific_decision", identity)
            for identity in capability.unresolved_decisions
        ]
        for dimension, identity in (*patterned_decisions, *proposed_decisions):
            existing = requirements.get(requirement_identity(identity))
            if existing and (existing.status == "confirmed" or existing.disposition == "excluded"):
                continue
            key = (capability.key, requirement_identity(identity))
            targets[key] = {
                "target_id": f"{capability.key}:{requirement_identity(identity).replace(' ', '_')}",
                "capability_key": registry_key,
                "capability_label": capability.label,
                "dimension": dimension,
                "missing_decision_identity": identity,
                "reason": (
                    f"The {capability.label} capability is supported by project requirements, "
                    f"but its {identity} decision is absent or still unresolved. "
                    "Investigate the specific remaining uncertainty without repeating answered facts."
                ),
                "supporting_requirement_titles": capability.supporting_requirement_titles,
            }
        for dimension in uncovered_dimensions:
            key = (capability.key, f"coverage:{dimension}")
            targets[key] = {
                "target_id": f"{capability.key}:coverage:{dimension}",
                "capability_key": registry_key,
                "capability_label": capability.label,
                "dimension": dimension,
                "missing_decision_identity": None,
                "reason": (
                    f"The {capability.label} capability has an uncovered "
                    f"{dimension.replace('_', ' ')} area that may be important. Investigate "
                    "only if project context "
                    "shows that this area matters; do not create a feature or question "
                    "merely because the dimension is listed."
                ),
                "supporting_requirement_titles": capability.supporting_requirement_titles,
            }
    # A sparse extraction can omit every useful client decision, leaving the
    # capability-only loop with no way to investigate the omission.
    supported_titles = [
        item.title for item in candidate.requirements
        if item.status == "confirmed" and item.disposition == "included"
        and (source_text is None or any(
            evidence.quote.strip() and evidence.quote.strip() in source_text
            and infer_disposition(evidence.quote, source_text, item.disposition)[0] == "included"
            and infer_disposition(item.title, source_text, item.disposition)[0] == "included"
            for evidence in item.evidence
        ))
    ]
    unsupported_facts = [
        item for item in candidate.requirements
        if item.status == "confirmed" and item.disposition == "included"
        and source_text is not None
        and not item.evidence
    ]
    if unsupported_facts and not supported_titles:
        targets[("project_context", "evidence")] = {
            "target_id": "project_context:evidence",
            "capability_key": None,
            "dimension": "source_validation",
            "missing_decision_identity": None,
            "reason": (
                "None of the proposed facts has a verified source quotation. Re-examine "
                "the original source: return only supported facts with exact quotations "
                "and relevant missing decisions. Do not preserve unsupported claims. "
                "A source mention of an existing tool does not request an integration."
            ),
            "supporting_requirement_titles": [],
        }
    client_uncertainties = [
        item for item in candidate.requirements
        if item.status in {"missing", "unclear"}
        and item.decision_owner in {"client", "joint"}
        and item.disposition != "excluded"
    ]
    if supported_titles and not client_uncertainties and not targets:
        targets[("project_context", "breadth")] = {
            "target_id": "project_context:breadth",
            "capability_key": None,
            "dimension": "contextual_breadth",
            "missing_decision_identity": None,
            "reason": (
                "The extraction contains supported product behavior but no actionable client "
                "uncertainties. Check whether existing processes, responsibilities, assets, "
                "content maintenance, behavior rules, or acceptance expectations leave a "
                "material unanswered choice. Return no additions if none is relevant. "
                "A missing registry match is not a reason to skip an unfamiliar project."
            ),
            "supporting_requirement_titles": supported_titles,
        }
    return sorted(
        targets.values(),
        key=lambda item: (
            item["missing_decision_identity"] is None,
            item["target_id"],
        ),
    )[:MAX_GAP_INVESTIGATION_TARGETS]


def merge_supplemental_candidate(
    initial: AnalysisCandidate, supplemental: AnalysisCandidate
) -> AnalysisCandidate:
    """Add novel candidate identities while preserving all initial analysis values."""
    merged = initial.model_dump(mode="json")
    capability_candidates = list(merged["capabilities"])
    for item in supplemental.capabilities:
        value = item.model_dump(mode="json")
        match_index = next(
            (
                index
                for index, existing in enumerate(capability_candidates)
                if existing["key"] == value["key"]
                or (
                    existing.get("registry_key")
                    and existing.get("registry_key") == value.get("registry_key")
                )
            ),
            None,
        )
        if match_index is None:
            capability_candidates.append(value)
            continue

        existing = capability_candidates[match_index]
        for field in ("supporting_requirement_titles", "related_user_activities", "unresolved_decisions"):
            combined = list(existing.get(field, []))
            identities = {requirement_identity(str(entry)) for entry in combined}
            for entry in value.get(field, []):
                identity = requirement_identity(str(entry))
                if identity and identity not in identities:
                    combined.append(entry)
                    identities.add(identity)
            existing[field] = combined
        evidence = list(existing.get("evidence", []))
        evidence_keys = {(entry.get("quote", ""), entry.get("source_id")) for entry in evidence}
        for entry in value.get("evidence", []):
            key = (entry.get("quote", ""), entry.get("source_id"))
            if key not in evidence_keys:
                evidence.append(entry)
                evidence_keys.add(key)
        existing["evidence"] = evidence
        if not existing.get("registry_key"):
            existing["registry_key"] = value.get("registry_key")
        if not existing.get("description"):
            existing["description"] = value.get("description", "")
        existing["origin"] = (
            "explicit"
            if "explicit" in {existing.get("origin"), value.get("origin")}
            else "inferred"
        )
    merged["capabilities"] = capability_candidates
    for requirement in supplemental.requirements:
        existing = next((item for item in merged["requirements"]
                         if requirement_identity(item["title"]) == requirement_identity(requirement.title)), None)
        if existing is not None and not existing.get("evidence") and requirement.evidence:
            existing["evidence"] = [item.model_dump(mode="json") for item in requirement.evidence]
    identity_fields = {
        "requirements": lambda item: requirement_identity(item["title"]),
        "goals": lambda item: item["key"],
        "workflows": lambda item: item["key"],
        "architecture_components": lambda item: item["key"],
        "deliverables": lambda item: requirement_identity(item["title"]),
        "questions": lambda item: requirement_identity(
            item.get("internal_intent") or item.get("text", "")
        ),
    }
    for field, identity_of in identity_fields.items():
        existing = {identity_of(item) for item in merged[field]}
        additions = []
        for item in getattr(supplemental, field):
            value = item.model_dump(mode="json")
            identity = identity_of(value)
            if not identity or identity in existing:
                continue
            existing.add(identity)
            additions.append(value)
        merged[field].extend(additions)
    return AnalysisCandidate.model_validate(merged)


def _row_value(row: Requirement | None):
    if row is None:
        return None
    if row.disposition == "excluded":
        return {"__state__": "excluded"}
    if row.applicability == "not_applicable":
        return {"__state__": "inactive"}
    if row.applicability == "conditional":
        return {"__state__": "unknown"}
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
        return actual is not None and actual not in (
            {"__state__": "unknown"}, {"__state__": "inactive"}
        )
    if op == "unknown":
        return actual is None or actual == {"__state__": "unknown"}
    if op == "exists":
        if actual is None or actual in ({"__state__": "unknown"}, {"__state__": "inactive"}):
            return None
        return bool(actual) if isinstance(actual, (str, list, dict)) else True
    if op == "excluded":
        return actual == {"__state__": "excluded"}
    if op == "included":
        if actual in ({"__state__": "excluded"}, {"__state__": "inactive"}):
            return False
        return None if actual is None or actual == {"__state__": "unknown"} else True
    if actual in ({"__state__": "inactive"}, {"__state__": "excluded"}):
        return False
    if actual is None or actual == {"__state__": "unknown"}:
        return None
    if actual == {"__state__": "known"}:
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
        if (
            row.applicability == "not_applicable"
            or row.disposition == "excluded"
            or not row.evidence
        ):
            continue
        text = " ".join(
            [row.title, row.description, row.category]
            + [str(item.get("quote", "")) for item in row.evidence if isinstance(item, dict)]
        )
        if not any(_contains_phrase(text, alias) for alias in aliases):
            continue
        if row.applicability == "applicable" and row.status == "confirmed" and row.disposition not in {"excluded", "conflicting", "uncertain"}:
            supported.append(row)
        elif row.applicability == "conditional" or row.status == "unclear" or row.disposition in {"conflicting", "uncertain"}:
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
        active.clear()
        grouped: dict[str, list[tuple[object, object, bool | None, list[Requirement | None]]]] = {}
        for capability in CAPABILITY_REGISTRY.capabilities:
            parent_rows = [
                by_identity.get(requirement_identity(condition.decision_identity))
                for condition in capability.activation_conditions
            ]
            in_scope = not capability.activation_conditions or any(parent_rows)
            if not in_scope:
                # If the module used to support a persisted slot, recalculate it as inactive
                # instead of leaving stale active derivation behind after its parent disappears.
                in_scope = any(
                    requirement_identity(row.identity_key or row.title)
                    == requirement_identity(slot.identity)
                    and capability.key in (row.parent_capability_keys or [])
                    for row in rows
                    for slot in capability.generated_requirement_slots
                )
            if not in_scope:
                continue
            result = _evaluate(capability, by_identity) if any(parent_rows) or not capability.activation_conditions else False
            if result is True:
                active.add(capability.key)
            if not capability.activation_conditions:
                supported, uncertain = _requirements_supporting(capability, by_identity)
                parent_rows = [*supported, *uncertain]
            for slot in capability.generated_requirement_slots:
                grouped.setdefault(requirement_identity(slot.identity), []).append(
                    (capability, slot, result, parent_rows)
                )

        for identity, sources in grouped.items():
            row = by_identity.get(identity)
            active_sources = [item for item in sources if item[2] is True]
            conditional_sources = [item for item in sources if item[2] is None]
            relevant_sources = [*active_sources, *conditional_sources]
            if not relevant_sources and row is None:
                continue
            if row is not None and not (
                row.origin == "rule_derived" or row.parent_capability_keys or row.activation_reason
            ):
                # A directly stated requirement sharing a registry identity remains authoritative.
                continue
            if row is None and generated >= max_generated:
                truncated = True
                continue

            applicability = (
                "applicable" if active_sources else "conditional" if conditional_sources
                else "not_applicable"
            )
            active_keys = sorted(item[0].key for item in active_sources)
            historical_keys = sorted(
                set(row.parent_capability_keys if row else [])
                | {item[0].key for item in relevant_sources}
            )
            parent_ids = sorted({
                parent.id
                for item in relevant_sources
                for parent in item[3]
                if parent is not None
            })
            active_labels = sorted(item[0].label for item in active_sources)
            conditional_labels = sorted(item[0].label for item in conditional_sources)
            explanation = (
                "Currently supported by capability rules: " + ", ".join(active_labels) + "."
                if active_sources
                else "Conditionally relevant to capability rules: " + ", ".join(conditional_labels) + "."
                if conditional_sources
                else "No supporting capability rule is currently active."
            )
            if row is None:
                slot = sources[0][1]
                row = Requirement(
                    id=str(uuid5(NAMESPACE_URL, f"briefready:{project_id}:derived:{identity}")),
                    project_id=project_id,
                    identity_key=identity,
                    title=slot.title,
                    description=slot.description,
                    category=slot.category,
                    status="missing",
                    kind=getattr(slot, "kind", "decision"),
                    applicability=applicability,
                    importance=slot.importance,
                    decision_owner=slot.decision_owner,
                    evidence=[],
                    uncertainty_reason=(
                        "This decision becomes relevant only if a related capability is selected."
                        if applicability == "conditional"
                        else "This applicable decision has not been specified yet."
                    ),
                    activation_reason=explanation,
                    parent_requirement_ids=parent_ids,
                    parent_capability_keys=historical_keys,
                    active_parent_capability_keys=active_keys,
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
                "parent_capability_keys": historical_keys,
                "active_parent_capability_keys": active_keys,
            }
            for field, value in fields.items():
                if getattr(row, field) != value:
                    setattr(row, field, value)
                    changed.add(row.id)
                    pass_changed = True
            if not row.manual_fields and row.origin == "rule_derived":
                expected_reason = (
                    "This decision becomes relevant only if a related capability is selected."
                    if applicability == "conditional"
                    else "This applicable decision has not been specified yet."
                    if applicability == "applicable" and row.status == "missing"
                    else "No currently active capability requires this decision."
                    if applicability == "not_applicable"
                    else None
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

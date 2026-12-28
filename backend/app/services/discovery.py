"""Deterministic, bounded expansion of capability-specific decisions."""

import re
import unicodedata
from collections import deque
from dataclasses import dataclass
from hashlib import sha256
from itertools import pairwise
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.engines import infer_disposition, requirement_identity
from app.models import AnalysisRun, ProjectCapability, Requirement
from app.registries.service import CAPABILITY_REGISTRY, capability_keys_for_requirement
from app.schemas import AnalysisCandidate, RequirementCandidate

MAX_EXPANSION_PASSES = 8
MAX_GENERATED_REQUIREMENTS = 64
MAX_GAP_INVESTIGATION_TARGETS = 48
MAX_GAP_INTERACTION_PAIRS = 24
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
INVESTIGATION_LENSES = (
    "purpose_and_expected_outcome",
    "actors_and_responsibilities",
    "inputs_and_prerequisites",
    "business_rules_and_restrictions",
    "approval_and_authorization",
    "state_transitions_and_handoffs",
    "exceptions_and_recovery",
    "acceptance_and_operational_constraints",
)
CONTEXTUAL_INVESTIGATION_LENSES = {
    "design_assets_and_content": re.compile(
        r"\b(brand|branding|logo|mascot|design|visual|photo|image|content|copy|text|asset)s?\b",
        re.IGNORECASE,
    ),
    "data_and_existing_systems": re.compile(
        r"\b(data|record|file|history|spreadsheet|existing system|integration|export|import|sync)\w*\b",
        re.IGNORECASE,
    ),
        }
def _investigation_lenses(label: str, evidence: list[str]) -> list[str]:
    context = " ".join([label, *evidence])
    return [
        *INVESTIGATION_LENSES,
        *(
            lens for lens, pattern in CONTEXTUAL_INVESTIGATION_LENSES.items()
            if pattern.search(context)
        ),
    ]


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


def _generic_question_wording(text: str) -> bool:
    generic_stems = (
        r"what should be included in\b",
        r"which features should\b",
        r"what features should\b",
        r"how should (?:this|the system|the application|the app) work\b",
        r"how should (?:orders?|requests?|bookings?|appointments?) be (?:confirmed|handled|managed|processed)\b",
    )
    return any(re.match(rf"\s*{stem}", text, re.IGNORECASE) for stem in generic_stems)


def _question_source_context_score(text: str, source_text: str | None) -> int:
    if not source_text:
        return 0
    stop_words = {
        "a", "about", "after", "allow", "an", "book", "can", "client", "customer", "does",
        "first", "from", "have", "how", "into", "need", "once", "people", "should",
        "system", "their", "them", "there", "these", "this", "what", "when", "where",
        "which", "will", "with", "would",
    }
    question_terms = set(requirement_identity(text).split()) - stop_words
    source_terms = set(requirement_identity(source_text).split()) - stop_words
    return len(question_terms & source_terms)


def _decision_identity_for_dedup(title: str, *, normalized: bool = False) -> str:
    """Normalize generic decision nouns without collapsing distinct choices."""
    identity = " ".join(title.split()) if normalized else requirement_identity(title)
    tokens = identity.split()
    if len(tokens) > 2 and tokens[-1] in {"behavior", "proces", "workflow"}:
        tokens.pop()
    return " ".join(tokens)


DECISION_IDENTITY_ANCHORS = frozenset({
    "access", "approval", "availability", "capacity", "confirmation", "frequency",
    "method", "platform", "policy", "process", "retention", "timing",
})


def _decision_titles_are_close_aliases(
    left: RequirementCandidate, right: RequirementCandidate
) -> bool:
    """Match only a uniquely shared decision core, not general topic overlap."""
    left_tokens = set(_decision_identity_for_dedup(left.title).split())
    right_tokens = set(_decision_identity_for_dedup(right.title).split())
    shared = left_tokens & right_tokens
    union = left_tokens | right_tokens
    left_description = set(requirement_identity(left.description).split())
    right_description = set(requirement_identity(right.description).split())
    description_union = left_description | right_description
    description_similarity = (
        len(left_description & right_description) / len(description_union)
        if description_union else 0
    )
    return (
        len(shared) >= 2
        and bool(shared & DECISION_IDENTITY_ANCHORS)
        and len(shared) / len(union) >= 0.5
        and description_similarity >= 0.5
    )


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


def breadth_exploration_plan(candidate: AnalysisCandidate, source_text: str | None) -> dict:
    """Build a bounded concern map from source anchors and proposal links."""
    nodes: dict[str, dict] = {}
    edges: dict[str, list[str]] = {}
    roots = []

    def add(key: str, level: int, label: str, **details) -> str:
        nodes.setdefault(key, {"id": key, "level": level, "label": label, **details})
        return key

    def connect(parent: str, child: str) -> None:
        children = edges.setdefault(parent, [])
        if child not in children:
            children.append(child)

    def quotes(item) -> list[str]:
        return [e.quote.strip() for e in item.evidence
                if e.quote.strip() and source_text is not None and e.quote.strip() in source_text
                and infer_disposition(e.quote, source_text, "included")[0] not in {"excluded", "conflicting"}]

    def applicable(item) -> bool:
        return item.disposition not in {"excluded", "conflicting"} and (
            source_text is None or infer_disposition(item.title, source_text, item.disposition)[0]
            not in {"excluded", "conflicting"}
        )

    for item in candidate.requirements:
        if item.status.value not in {"confirmed", "unclear"} or not applicable(item) or not quotes(item):
            continue
        key = add("requirement:" + requirement_identity(item.title), 1, item.title,
                  status=item.status.value, kind=item.kind, evidence=quotes(item),
                  investigation_lenses=_investigation_lenses(item.title, quotes(item)))
        if key not in roots:
            roots.append(key)
    root_by_title = {requirement_identity(nodes[key]["label"]): key for key in roots}
    proposals = [
        ("capability", item.key, item.label, item.supporting_requirement_titles,
         item.related_user_activities, item.unresolved_decisions, quotes(item))
        for item in candidate.capabilities
    ] + [
        ("workflow", item.key, item.goal, item.related_requirement_titles,
         item.steps, [], quotes(item))
        for item in candidate.workflows
    ]
    proposal_titles: dict[str, list[str]] = {}
    for kind, key, label, titles, activities, leads, evidence in proposals:
        parents = [root_by_title[identity] for title in titles
                   if (identity := requirement_identity(title)) in root_by_title]
        if not parents:
            continue
        node = add(kind + ":" + key, 2, label, state="proposal",
                   activities=activities, evidence=evidence,
                   investigation_lenses=_investigation_lenses(label, evidence))
        proposal_titles[node] = titles
        for parent in parents:
            connect(parent, node)
        for title in leads:
            identity = requirement_identity(title)
            decision = next((r for r in candidate.requirements
                             if requirement_identity(r.title) == identity), None)
            if decision and (decision.status.value == "confirmed" or not applicable(decision)
                             or decision.decision_owner not in {"client", "joint"}):
                continue
            lead = add("decision:" + identity, 3, title, state="investigation_lead")
            connect(node, lead)

    for decision in candidate.requirements:
        if (decision.kind != "decision" or decision.status.value not in {"missing", "unclear"}
                or not applicable(decision) or decision.decision_owner not in {"client", "joint"}):
            continue
        identity = requirement_identity(decision.title)
        parents = [node for node, titles in proposal_titles.items()
                   if any(requirement_identity(title) == identity for title in titles)]
        for question in candidate.questions:
            if any(requirement_identity(t) == identity for t in question.related_titles):
                parents.extend(root_by_title[requirement_identity(t)] for t in question.related_titles
                               if requirement_identity(t) in root_by_title
                               and requirement_identity(t) != identity)
        for parent in dict.fromkeys(parents):
            lead = add("decision:" + identity, 3, decision.title,
                       state="unresolved_decision", uncertainty=decision.uncertainty_reason)
            connect(parent, lead)

    visited = set()
    layers = [[], [], []]
    for level in range(1, 4):
        frontier = roots if level == 1 else [
            child for parent in nodes if parent in visited for child in edges.get(parent, [])
            if nodes[child]["level"] == level
        ]
        queue = deque(dict.fromkeys(frontier))
        while queue and len(visited) < 48:
            key = queue.popleft()
            if key in visited:
                continue
            visited.add(key)
            layers[level - 1].append(nodes[key])
    for layer in layers:
        for node in layer:
            node["parent_ids"] = [parent for parent, children in edges.items()
                                  if parent in visited and node["id"] in children]
    return {"max_levels": 3, "max_nodes": 48, "visited_count": len(visited),
            "truncated": len(nodes) > len(visited), "layers": layers}


def candidate_gap_targets(
    candidate: AnalysisCandidate, source_text: str | None = None
) -> list[dict]:
    """Return bounded backend-derived investigation targets, not generated requirements."""
    candidate = assign_implementation_decision_owners(candidate, source_text)
    requirements = {
        requirement_identity(item.title): item for item in candidate.requirements
    }
    definitions = {item.key: item for item in CAPABILITY_REGISTRY.capabilities}
    targets: dict[tuple[str, str], dict] = {}
    supported_registry_keys = set()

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
        if definition:
            supported_registry_keys.add(registry_key)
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
            if existing and (
                existing.status == "confirmed"
                or existing.disposition == "excluded"
                or existing.decision_owner == "developer"
            ):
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
            # The shared project-context investigation already covers these
            # requirements without assuming registry coverage defines the project.
            if source_text is not None:
                continue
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
            and infer_disposition(evidence.quote, source_text, item.disposition)[0] not in {"excluded", "conflicting"}
            and infer_disposition(item.title, source_text, item.disposition)[0] == "included"
            for evidence in item.evidence
        ))
    ]
    unsupported_facts = [
        item for item in candidate.requirements
        if item.status == "confirmed" and item.disposition == "included"
        and source_text is not None
        and (not item.evidence or not any(
            e.quote.strip() and e.quote.strip() in source_text
            and infer_disposition(e.quote, source_text, item.disposition)[0] not in {"excluded", "conflicting"}
            and infer_disposition(item.title, source_text, item.disposition)[0] == "included"
            for e in item.evidence
        ))
    ]
    if unsupported_facts and (supported_titles or all(not item.evidence for item in unsupported_facts)):
        targets[("project_context", "evidence")] = {
            "target_id": "project_context:evidence",
            "capability_key": None,
            "dimension": "source_validation",
            "missing_decision_identity": None,
            "reason": (
                "The listed proposals lack verified quotations. Re-examine "
                "the original source: return only supported facts with exact quotations "
                "and relevant missing decisions. Do not preserve unsupported claims. "
                "A source mention of an existing tool does not request an integration."
            ),
            "supporting_requirement_titles": [r.title for r in unsupported_facts],
        }
    client_uncertainties = [
        item for item in candidate.requirements
        if item.status in {"missing", "unclear"}
        and item.decision_owner in {"client", "joint"}
        and item.disposition != "excluded"
    ]
    responsibility_excerpts = []
    resource_excerpts = []
    if source_text is not None:
        responsibility_pattern = re.compile(
            r"\b(provide|suppl(?:y|ies|ied)|send|upload|update|maintain|edit|manage|replace)\b"
            r".{0,100}\b(photo|image|picture|content|text|copy|logo|mascot|asset|file|material)s?\b",
            re.IGNORECASE,
        )
        responsibility_excerpts = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text)
            if responsibility_pattern.search(sentence)
        ]
        resource_pattern = re.compile(
            r"\b(already have|have|own|available|existing|already own|keep|reuse)\b"
            r".{0,100}\b(logo|mascot|asset|photo|image|picture|file|material|template|document|data)s?\b",
            re.IGNORECASE,
        )
        resource_excerpts = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text)
            if resource_pattern.search(sentence)
        ]
    # Share the investigation across targets so a busy registry cannot crowd
    # out independent requirements or create a separate request per feature.
    exploration = breadth_exploration_plan(candidate, source_text)
    if supported_titles or responsibility_excerpts or exploration["visited_count"]:
        targets[("project_context", "breadth")] = {
            "target_id": "project_context:breadth",
            "capability_key": None,
            "dimension": "contextual_breadth",
            "missing_decision_identity": None,
            "reason": "Check for omitted responsibilities and decisions across the supported work.",
            "supporting_requirement_titles": supported_titles,
        }
        first = targets[("project_context", "breadth")]
        first["breadth_first_exploration"] = exploration
        if source_text is not None:
            source_statements = []
            raw_statements = re.split(r"(?<=[.!?])\s+|\n+", source_text)
            for statement_index, statement in enumerate(raw_statements, start=1):
                statement = statement.strip()
                if not statement:
                    continue
                linked = []
                for requirement in candidate.requirements:
                    matched_quotes = [
                        evidence.quote.strip()
                        for evidence in requirement.evidence
                        if evidence.quote.strip()
                        and evidence.quote.strip() in statement
                        and evidence.quote.strip() in source_text
                    ]
                    if matched_quotes:
                        linked.append({
                            "requirement_title": requirement.title,
                            "requirement_status": requirement.status.value,
                            "matched_quotes": matched_quotes,
                        })
                source_statements.append({
                    "statement_id": f"source_statement:{statement_index}",
                    "source_statement": statement[:600],
                    "source_truncated": len(statement) > 600,
                    "evidence_linked_requirements": linked,
                })
                if len(source_statements) >= 48:
                    break
            first["source_statement_coverage"] = {
                "statements": source_statements,
                "truncated": len([item for item in raw_statements if item.strip()]) > 48,
                "instruction": (
                    "Use this as a source-to-extraction audit, not as a list of requirements. "
                    "An evidence-linked requirement may cover only part of a compound statement. "
                    "Check each distinct activity, change, condition, and exception in the original "
                    "statement; preserve client facts as facts and ask only when a material product "
                    "decision remains unresolved."
                ),
            }
        source_activity_nodes = [
            node
            for layer in exploration["layers"]
            for node in layer
            if node["level"] == 1 and node.get("evidence")
        ]
        all_interaction_pairs = [
            (left, right)
            for index, left in enumerate(source_activity_nodes)
            for right in source_activity_nodes[index + 1 :]
        ]
        interaction_pairs = all_interaction_pairs
        if len(all_interaction_pairs) > MAX_GAP_INTERACTION_PAIRS:
            # Use disjoint adjacent comparisons so the bounded set covers as
            # many major activities as possible; report the omitted pair count.
            activity_pairs = list(pairwise(source_activity_nodes))
            interaction_pairs = activity_pairs[::2][:MAX_GAP_INTERACTION_PAIRS]
            if len(interaction_pairs) < MAX_GAP_INTERACTION_PAIRS:
                chosen = {frozenset((left["id"], right["id"])) for left, right in interaction_pairs}
                interaction_pairs.extend(
                    pair for pair in all_interaction_pairs
                    if frozenset((pair[0]["id"], pair[1]["id"])) not in chosen
                    and len(interaction_pairs) < MAX_GAP_INTERACTION_PAIRS
                )
        first["relationship_and_lifecycle_review"] = {
            "activities": [
                {
                    "activity_id": node["id"],
                    "activity": node["label"],
                    "evidence": node["evidence"],
                    "related_proposals": [
                        child["label"]
                        for layer in exploration["layers"][1:]
                        for child in layer
                        if node["id"] in child.get("parent_ids", [])
                    ],
                }
                for node in source_activity_nodes
            ],
            "scenario_simulation": {
                "main_activity_order": [
                    {"activity_id": node["id"], "activity": node["label"]}
                    for node in source_activity_nodes
                ],
                "instruction": (
                    "Build one normal end-to-end journey using only these supported activities. "
                    "Then replay every change, exception, or conditional event stated in the source "
                    "at the relevant point in that journey. Trace effects on later activities, "
                    "approvals, work already underway, responsibilities, resources, cost, and timing. "
                    "Return a separate decision for each independently answerable consequence."
                ),
            },
            "interaction_pairs": [
                {
                    "pair_id": f"{left['id']}|{right['id']}",
                    "activity_ids": [left["id"], right["id"]],
                    "activities": [left["label"], right["label"]],
                    "source_statement_ids": [
                        node["id"] for node in (left, right)
                        if node["id"].startswith("source_statement:")
                    ],
                }
                for left, right in interaction_pairs[:MAX_GAP_INTERACTION_PAIRS]
            ],
            "interaction_pair_count": len(interaction_pairs),
            "potential_interaction_pair_count": len(all_interaction_pairs),
            "interaction_pairs_truncated": len(all_interaction_pairs) > len(interaction_pairs),
            "compare_activities_for": [
                "state change: what becomes different after each material activity",
                "dependency: what later work or another activity relies on that state or resource",
                "invalidation: whether a change makes prior approval, quote, schedule, or work stale",
                "concurrency: whether people or activities can claim or change the same resource at once",
                "ownership: who acts, approves, or takes responsibility at each handoff",
            ],
            "trace_each_relevant_activity_through": [
                "trigger and prerequisites",
                "inputs, actor, rules, and action",
                "handoff and expected outcome",
                "material changes, failures, and recovery",
            ],
            "consequence_chain": [
                "what changed",
                "which work, people, resources, approvals, cost, or timing are affected",
                "who decides or acts next",
                "what state or outcome follows",
            ],
            "coverage_rule": (
                "Examine each source-supported activity and material relationship. "
                "Do not infer a feature from a checklist item. Leave irrelevant areas "
                "out, mark unresolved material decisions explicitly, and keep conditional "
                "branches closed until their prerequisite is answered."
            ),
        }
        first["assessment_target_catalog"] = [
            {
                "activity": node["label"],
                "concerns": node.get("investigation_lenses", []),
            }
            for node in source_activity_nodes
        ]
        provisional_decisions = {
            requirement_identity(item.title): SimpleNamespace(
                id=requirement_identity(item.title), status=item.status.value,
                disposition=item.disposition, applicability=getattr(item, "applicability", "applicable"),
                canonical_value=item.canonical_value, review_state="clear",
            )
            for item in candidate.requirements
        }
        complexity = complexity_exploration(supported_registry_keys, provisional_decisions)
        first["complexity_exploration"] = {
            "max_depth": complexity["max_depth"], "max_nodes": complexity["max_nodes"],
            "truncated": complexity["truncated"],
            "nodes": [
                {
                    "id": entry["node"].key,
                    "capability_key": entry["node"].capability_key,
                    "decision_identity": entry["node"].decision.identity,
                    "question_intent": entry["node"].question,
                    "path": list(entry["path"]),
                    "applicability": (
                        "applicable" if entry["state"] is True else
                        "not_applicable" if entry["state"] is False else "undecided"
                    ),
                    "decision_owner": entry["node"].decision.decision_owner,
                }
                for entry in complexity["entries"]
            ],
        }
        first["requirement_investigation"] = {
            "examine_each": supported_titles,
            "investigation_lenses": list(INVESTIGATION_LENSES),
            "contextual_lenses": {
                key: "Assess only when the source or activity makes this concern relevant."
                for key in CONTEXTUAL_INVESTIGATION_LENSES
            },
            "responsibility_source_excerpts": responsibility_excerpts,
            "existing_resource_source_excerpts": resource_excerpts,
            "responsibility_check": (
                "For each listed material, record separately who supplies the initial material and who maintains it. "
                "A maintenance responsibility does not establish who supplies the initial material."
            ),
            "resource_check": (
                "An existing resource is a fact, not a request to use it. Its existence does not establish that use is requested. "
                "Where its intended use is unstated and materially affects the project, "
                "keep availability as a confirmed fact and ask whether or where the client wants it used."
            ),
            "existing_goals": [goal.description for goal in candidate.goals],
            "goal_check": (
                "Check that the client outcome is represented by a concise business or user goal. "
                "Add a goal only when the source directly supports it, and do not duplicate an existing goal."
            ),
            "existing_uncertainties": [r.title for r in client_uncertainties],
            "check": "Inputs, responsibility transfers, rules, unavailable inputs, outcomes and dependencies between these activities.",
            "dimensions": [
                "actor and responsibility",
                "information the actor must provide",
                "business rules and constraints",
                "exceptions that materially change the requested behavior",
                "what happens after the requested action",
                "dependencies on other requirements or decisions",
            ],
            "output_instruction": (
                "For each source-supported activity, identify only materially important dimensions that remain unknown. "
                "Represent each client-owned unknown as a missing or unclear decision with a specific client question. "
                "When one unresolved decision changes another activity (for example, whether an order is accepted before a selected date is reserved), "
                "ask that relationship directly. Keep dimensions that do not affect scope or behavior out of the questionnaire."
            ),
            "workflow_check": (
                "If two or more confirmed, evidence-linked requirements describe ordered customer actions and no workflow already covers them, "
                "return one reviewable proposed workflow with only those supported actions. Put unresolved steps or rules in uncertainty_reason; "
                "do not invent them as facts."
            ),
        }
        # Give each significant requirement an independent focus in the same
        # supplemental request. The shared relationship target cannot reliably
        # communicate every feature's depth when a project has several activities.
        supported_by_identity = {
            requirement_identity(item.title): item
            for item in candidate.requirements
            if item.title in supported_titles
        }
        for title in supported_titles:
            requirement = supported_by_identity.get(requirement_identity(title))
            if requirement is None:
                continue
            exact_quotes = [
                evidence.quote.strip()
                for evidence in requirement.evidence
                if evidence.quote.strip() in (source_text or "")
            ]
            targets[("requirement_depth", requirement_identity(title))] = {
                "target_id": f"requirement_depth:{requirement_identity(title).replace(' ', '_')}",
                "capability_key": None,
                "dimension": "requirement_depth",
                "missing_decision_identity": None,
                "reason": (
                    f"Investigate this independently confirmed requirement: {title}. "
                    "Its evidence establishes the activity but may not establish how it behaves."
                ),
                "supporting_requirement_titles": [title],
                "requirement_investigation": {
                    "focus_requirement": title,
                    "exact_source_evidence": exact_quotes,
                    "investigation_lenses": _investigation_lenses(title, exact_quotes),
                    "check": [
                        "who performs the activity",
                        "information they need to provide",
                        "material rules and constraints",
                        "exceptions that change behavior",
                        "what happens after the activity",
                        "dependencies on other requirements or decisions",
                    ],
                    "output_instruction": (
                        "Return a specific unresolved decision and linked client question for each unknown dimension "
                        "that would materially change development or scope. Do not add speculative requirements or ask routine implementation questions."
                    ),
                },
            }
    return sorted(
        targets.values(),
        key=lambda item: (
            item["dimension"] != "source_validation",
            item["target_id"] != "project_context:breadth",
            item["dimension"] != "requirement_depth",
            item["missing_decision_identity"] is None,
            item["target_id"],
        ),
    )[:MAX_GAP_INVESTIGATION_TARGETS]


def merge_supplemental_candidate(
    initial: AnalysisCandidate, supplemental: AnalysisCandidate, source_text: str | None = None
) -> AnalysisCandidate:
    """Add novel candidate identities while preserving all initial analysis values."""
    existing_decisions: dict[str, list[str]] = {}
    existing_decision_candidates: list[RequirementCandidate] = []
    for item in initial.requirements:
        if (
            item.kind != "decision"
            or item.status.value not in {"missing", "unclear", "confirmed"}
            or getattr(item, "applicability", "applicable") == "not_applicable"
            or item.disposition in {"excluded", "conflicting"}
        ):
            continue
        key = _decision_identity_for_dedup(item.title)
        if len(key.split()) >= 2:
            existing_decisions.setdefault(key, []).append(item.title)
            existing_decision_candidates.append(item)

    aliases: dict[str, str] = {}
    for item in supplemental.requirements:
        if (
            item.kind != "decision"
            or item.status.value not in {"missing", "unclear"}
            or getattr(item, "applicability", "applicable") == "not_applicable"
            or item.disposition in {"excluded", "conflicting"}
        ):
            continue
        key = _decision_identity_for_dedup(item.title)
        matches = existing_decisions.get(key, [])
        if not matches:
            matches = [
                existing.title
                for existing in existing_decision_candidates
                if _decision_titles_are_close_aliases(item, existing)
            ]
        if len(key.split()) >= 2 and len(matches) == 1 and matches[0] != item.title:
            aliases[item.title] = matches[0]

    if aliases:
        data = supplemental.model_dump(mode="json")
        data["requirements"] = [
            item for item in data["requirements"]
            if item.get("title") not in aliases
        ]
        for collection, fields in (
            ("questions", ("related_titles",)),
            ("workflows", ("related_requirement_titles",)),
            ("capabilities", ("supporting_requirement_titles", "unresolved_decisions")),
            ("architecture_components", ("supporting_requirement_titles", "required_decision_titles")),
        ):
            for item in data[collection]:
                for field in fields:
                    item[field] = list(dict.fromkeys(
                        aliases.get(title, title) for title in item.get(field, [])
                    ))
        for assessment in data.get("investigation_assessments", []):
            for field in ("decision_title", "prerequisite_decision"):
                if assessment.get(field) in aliases:
                    assessment[field] = aliases[assessment[field]]
        supplemental = AnalysisCandidate.model_validate(data)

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
        if existing is None or existing["status"] == "missing":
            continue
        if any(e["quote"].strip() and (source_text is None or e["quote"].strip() in source_text)
               for e in existing["evidence"]):
            continue
        repaired = [e.model_dump(mode="json") for e in requirement.evidence
                    if e.quote.strip() and (source_text is None or e.quote.strip() in source_text)]
        if repaired and requirement.status == existing["status"] and requirement.disposition == existing["disposition"]:
            existing["evidence"] = repaired
    identity_fields = {
        "requirements": lambda item: requirement_identity(item["title"]),
        "workflows": lambda item: item["key"],
        "architecture_components": lambda item: item["key"],
        "deliverables": lambda item: requirement_identity(item["title"]),
        "questions": lambda item: requirement_identity(
            item.get("internal_intent") or item.get("text", "")
        ),
    }
    decision_identities = {
        requirement_identity(item["title"])
        for item in merged["requirements"]
        if item.get("kind") == "decision" and item.get("status") in {"missing", "unclear"}
    }
    decision_identities.update(
        requirement_identity(item.title)
        for item in supplemental.requirements
        if item.kind == "decision" and item.status.value in {"missing", "unclear"}
    )
    for field, identity_of in identity_fields.items():
        if field == "goals":
            continue
        if field == "questions":
            for item in supplemental.questions:
                value = item.model_dump(mode="json")
                identity = identity_of(value)
                related_decisions = {
                    requirement_identity(title)
                    for title in value.get("related_titles", [])
                    if requirement_identity(title) in decision_identities
                }
                if len(related_decisions) > 1:
                    # Accept an explicit assessment mapping, never infer the
                    # intended decision from overlapping words in a question.
                    mapped = {requirement_identity(a.decision_title or "")
                              for a in supplemental.investigation_assessments
                              if a.question and a.question.strip() == value["text"].strip()
                              and a.status == "unresolved" and a.unknown and a.impact}
                    mapped &= related_decisions
                    if len(mapped) != 1:
                        continue
                    related_decisions = mapped
                    value["related_titles"] = [title for title in value["related_titles"]
                                               if requirement_identity(title) in mapped]
                existing_item = next(
                    (
                        entry for entry in merged[field]
                        if (
                            related_decisions and related_decisions == {
                                requirement_identity(title)
                                for title in entry.get("related_titles", [])
                                if requirement_identity(title) in decision_identities
                            }
                        ) or (
                            identity_of(entry) == identity
                            and set(entry.get("related_titles", [])) == set(value.get("related_titles", []))
                        )
                    ),
                    None,
                )
                if existing_item is None:
                    merged[field].append(value)
                    continue
                # Keep the original decision identity. A longer sentence is not
                # evidence of better wording: only replace a generic prompt with
                # a specific question about the activity or relationship.
                improves_context = (
                    _question_source_context_score(value["text"], source_text) >= 2
                    and _question_source_context_score(value["text"], source_text)
                    > _question_source_context_score(existing_item["text"], source_text)
                )
                if (
                    (_generic_question_wording(existing_item["text"])
                     and not _generic_question_wording(value["text"]))
                    or improves_context
                ):
                    related_titles = list(existing_item.get("related_titles", []))
                    related_identities = {requirement_identity(title) for title in related_titles}
                    for title in value.get("related_titles", []):
                        title_identity = requirement_identity(title)
                        if title_identity and title_identity not in related_identities:
                            related_titles.append(title)
                            related_identities.add(title_identity)
                    for key in (
                        "text", "why_it_matters", "priority",
                        "question_type", "options", "help_text",
                    ):
                        existing_item[key] = value[key]
                    existing_item["related_titles"] = related_titles
            continue
        if field == "workflows":
            list_fields = (
                "preconditions", "required_information", "steps", "alternatives",
                "failure_scenarios", "business_rules", "state_transitions",
                "recovery_paths", "acceptance_criteria", "related_goal_keys",
                "related_requirement_titles",
            )
            scalar_fields = ("actor", "goal", "trigger", "expected_outcome", "uncertainty_reason")
            by_key = {entry["key"]: entry for entry in merged[field]}
            for item in supplemental.workflows:
                value = item.model_dump(mode="json")
                existing_item = by_key.get(value["key"])
                if existing_item is None:
                    merged[field].append(value)
                    by_key[value["key"]] = value
                    continue
                for key in scalar_fields:
                    if not existing_item.get(key) and value.get(key):
                        existing_item[key] = value[key]
                for key in list_fields:
                    combined = list(existing_item.get(key, []))
                    identities = {requirement_identity(str(entry)) for entry in combined}
                    for entry in value.get(key, []):
                        identity = requirement_identity(str(entry))
                        if identity and identity not in identities:
                            combined.append(entry)
                            identities.add(identity)
                    existing_item[key] = combined
                known_evidence = {
                    (entry.get("quote", ""), entry.get("source_id"))
                    for entry in existing_item.get("evidence", [])
                }
                for evidence in value.get("evidence", []):
                    quote = evidence.get("quote", "").strip()
                    marker = (quote, evidence.get("source_id"))
                    if quote and (source_text is None or quote in source_text) and marker not in known_evidence:
                        existing_item.setdefault("evidence", []).append(evidence)
                        known_evidence.add(marker)
            continue
        if field == "requirements":
            for item in supplemental.requirements:
                value = item.model_dump(mode="json")
                matches = [r for r in merged[field] if identity_of(r) == identity_of(value)]
                equivalent = next((r for r in matches if r["status"] == value["status"]
                    and r["disposition"] == value["disposition"]
                    and r.get("canonical_value") == value.get("canonical_value")), None)
                if equivalent is None:
                    # A supplemental rewrite without a distinct verified choice
                    # must not duplicate or downgrade the initial requirement.
                    if matches and (value["status"] == "missing"
                        or not any(e.get("quote", "").strip() and
                                   (source_text is None or e["quote"].strip() in source_text)
                                   for e in value.get("evidence", []))):
                        continue
                    if matches and value["status"] != "confirmed" and any(
                        r["status"] == "confirmed" and r.get("canonical_value") == value.get("canonical_value")
                        and {e.get("quote") for e in r.get("evidence", [])} >=
                            {e.get("quote") for e in value.get("evidence", [])}
                        for r in matches):
                        continue
                    merged[field].append(value)
                    continue
                known = {e.get("quote") for e in equivalent.get("evidence", [])}
                for e in value.get("evidence", []):
                    q = e.get("quote", "").strip()
                    if q and q not in known and (source_text is None or q in source_text):
                        equivalent.setdefault("evidence", []).append(e)
                        known.add(q)
            continue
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
    for item in supplemental.goals:
        value = item.model_dump(mode="json")
        existing_goal = next((
            entry for entry in merged["goals"]
            if entry["key"] == value["key"]
            or (
                entry.get("goal_type") == value.get("goal_type")
                and requirement_identity(entry.get("description", ""))
                == requirement_identity(value.get("description", ""))
            )
        ), None)
        if existing_goal is None:
            merged["goals"].append(value)
            continue
        has_verified_evidence = any(
            evidence.get("quote", "").strip()
            and (source_text is None or evidence["quote"].strip() in source_text)
            for evidence in existing_goal.get("evidence", [])
        )
        if has_verified_evidence or existing_goal["status"] != value["status"]:
            continue
        repaired_evidence = [
            evidence.model_dump(mode="json") for evidence in item.evidence
            if evidence.quote.strip() and (source_text is None or evidence.quote.strip() in source_text)
        ]
        if repaired_evidence:
            existing_goal["evidence"] = repaired_evidence
    merged["unsupported_claim_titles"] = sorted(set(supplemental.unsupported_claim_titles) & {
        item.title for item in initial.requirements if item.status.value == "confirmed"
    })
    merged["decision_aliases"] = [alias.model_dump() for alias in supplemental.decision_aliases]
    merged["complexity_assessments"] = [
        item.model_dump(mode="json") for item in supplemental.complexity_assessments
    ]
    assessment_index = {
        (item.get("activity", "").casefold(), item.get("concern", "").casefold()): index
        for index, item in enumerate(merged.get("investigation_assessments", []))
    }
    for item in supplemental.investigation_assessments:
        value = item.model_dump(mode="json")
        identity = (value["activity"].casefold(), value["concern"].casefold())
        if identity in assessment_index:
            merged["investigation_assessments"][assessment_index[identity]] = value
        else:
            assessment_index[identity] = len(merged["investigation_assessments"])
            merged["investigation_assessments"].append(value)
    contextualized = contextualize_quality_questions(
        assign_implementation_decision_owners(
            apply_candidate_reviews(AnalysisCandidate.model_validate(merged)), source_text
        ),
        source_text,
    )
    with_dependencies = add_time_selection_confirmation_dependency(contextualized, source_text)
    return add_requirement_input_and_availability_questions(with_dependencies, source_text)


def apply_candidate_reviews(candidate: AnalysisCandidate) -> AnalysisCandidate:
    if not candidate.unsupported_claim_titles and not candidate.decision_aliases:
        return candidate
    merged = candidate.model_dump(mode="json")
    unsupported = set(candidate.unsupported_claim_titles)
    missing = {r["title"] for r in merged["requirements"]
               if r["kind"] == "decision" and r["status"] == "missing" and r["decision_owner"] == "client"}
    aliases = {}
    for alias in candidate.decision_aliases:
        old, keep = alias.duplicate_title, alias.keep_title
        if old != keep and {old, keep} <= missing and old not in aliases.values() and keep not in aliases:
            aliases.setdefault(old, keep)
    merged["requirements"] = [r for r in merged["requirements"]
                              if r["title"] not in unsupported and r["title"] not in aliases]
    for collection, fields in (
        ("questions", ("related_titles",)),
        ("workflows", ("related_requirement_titles",)),
        ("capabilities", ("supporting_requirement_titles", "unresolved_decisions")),
        ("architecture_components", ("supporting_requirement_titles", "required_decision_titles")),
    ):
        retained = []
        for entry in merged[collection]:
            if unsupported.intersection(entry.get(fields[0], [])):
                continue
            for field in fields:
                entry[field] = list(dict.fromkeys(aliases.get(t, t) for t in entry[field] if t not in unsupported))
            retained.append(entry)
        merged[collection] = retained
    return AnalysisCandidate.model_validate(merged)


def assign_implementation_decision_owners(
    candidate: AnalysisCandidate, source_text: str | None
) -> AnalysisCandidate:
    """Keep unrequested access and deployment mechanisms with the developer."""
    data = candidate.model_dump(mode="json")
    implementation_choice = re.compile(
        r"\b(account access|access method|authentication|login|sign[ -]?in|"
        r"hosting provider|server provider|database provider|framework choice|"
        r"how (?:should|can) .{0,48} access (?:the|your|this)\b|"
        r"\b(?:manager|staff|administrator).{0,40}\baccess\b|"
        r"\baccess\b.{0,40}\b(?:manager|staff|administrator)\b)",
        re.IGNORECASE,
    )
    client_named_choice = re.compile(
        r"\b(account|login|sign[ -]?in|authentication|domain|hosting|server)\b",
        re.IGNORECASE,
    )
    for requirement in data["requirements"]:
        if requirement.get("kind") != "decision" or requirement.get("status") not in {"missing", "unclear"}:
            continue
        subject = f"{requirement.get('title', '')} {requirement.get('description', '')}"
        if implementation_choice.search(subject) and not (
            source_text and client_named_choice.search(source_text)
        ):
            requirement["decision_owner"] = "developer"
    if not (source_text and client_named_choice.search(source_text)):
        data["questions"] = [
            question
            for question in data["questions"]
            if not implementation_choice.search(
                f"{question.get('text', '')} {question.get('internal_intent', '')}"
            )
        ]
    return AnalysisCandidate.model_validate(data)


def contextualize_quality_questions(
    candidate: AnalysisCandidate, source_text: str | None
) -> AnalysisCandidate:
    """Replace vague ease questions with choices grounded in verified project activities."""
    if not source_text:
        return candidate
    data = candidate.model_dump(mode="json")
    supported_activities = sorted([
        requirement for requirement in candidate.requirements
        if requirement.status == "confirmed"
        and requirement.disposition == "included"
        and any(
            evidence.quote.strip() in source_text
            and infer_disposition(evidence.quote, source_text, requirement.disposition)[0] not in {"excluded", "conflicting"}
            and infer_disposition(requirement.title, source_text, requirement.disposition)[0] == "included"
            for evidence in requirement.evidence
        )
        and not re.search(
            r"\b(simple|easy|ease|design|brand|logo|mascot|content|photo|image|manager|staff|deadline|budget|website|application|project|software|creation|supply|provision|maintenance)\b",
            f"{requirement.title} {requirement.category}", re.IGNORECASE,
        )
    ], key=lambda requirement: min(
        (source_text.find(evidence.quote.strip()) for evidence in requirement.evidence
         if evidence.quote.strip() and source_text.find(evidence.quote.strip()) >= 0),
        default=len(source_text),
    ))[:4]
    activity_options: list[tuple[str, list[str]]] = []
    activity_pattern = re.compile(
        r"\b(?P<verb>browse|view|request|submit|choose|select|book|reserve|create|edit|update|upload|"
        r"review|approve|measure|record|export|monitor|track|calculate|compare|schedule|receive|send|"
        r"manage|publish|share|download|search|filter|order|purchase)\b\s+"
        r"(?:a\s+|an\s+|the\s+)?(?P<object>[a-z][a-z -]{1,40}?)"
        r"(?=\s+\b(?:and|but|though|or|when|while|if|with|for)\b|[.,;!?]|$)",
        re.IGNORECASE,
    )
    for requirement in candidate.requirements:
        if requirement.status != "confirmed" or requirement.disposition != "included":
            continue
        for evidence in requirement.evidence:
            quote = evidence.quote.strip()
            if not quote or quote not in source_text:
                continue
            if re.search(r"\b(manager|staff|administrator|developer|owner)\b", quote, re.IGNORECASE):
                continue
            for match in activity_pattern.finditer(quote):
                label = f"{match.group('verb').casefold()} {' '.join(match.group('object').split()).strip(' .:-')}"
                label_identity = requirement_identity(label)
                exact_activity = next(
                    (item for item in supported_activities
                     if requirement_identity(item.title) == label_identity),
                    None,
                )
                if exact_activity:
                    label = exact_activity.title
                elif match.group("verb").casefold() in {"choose", "select", "pick"}:
                    label = label[:1].upper() + label[1:]
                if label and not re.search(r"\b(access|log in|authenticate)\b", label):
                    activity_options.append((label, [requirement.title]))
    for workflow in candidate.workflows:
        if not any(
            evidence.quote.strip() and evidence.quote.strip() in source_text
            for evidence in workflow.evidence
        ) or re.search(r"\b(manager|staff|administrator|developer|owner)\b", workflow.actor, re.IGNORECASE):
            continue
        for step in workflow.steps:
            label = re.sub(rf"^{re.escape(workflow.actor)}\s+", "", step.strip(), flags=re.IGNORECASE)
            label = label[:1].lower() + label[1:]
            if label and not re.search(r"\b(access|log in|authenticate|website is accessible)\b", label, re.IGNORECASE):
                activity_options.append((label, workflow.related_requirement_titles))
    unique_activity_options: list[tuple[str, list[str]]] = []
    ignored_activity_words = {
        "a", "an", "the", "and", "or", "on", "in", "for", "with", "available", "website",
        "people", "customer", "customers", "user", "users", "request", "requests",
    }
    action_aliases = {"view": "browse", "choose": "select", "pick": "select", "submit": "request"}

    def activity_signature(label: str) -> tuple[str, set[str]]:
        words = requirement_identity(label).split()
        action = action_aliases.get(words[0], words[0]) if words else ""
        return action, set(words[1:]) - ignored_activity_words

    for label, titles in activity_options:
        action, tokens = activity_signature(label)
        duplicate_index = None
        for index, (existing_label, _) in enumerate(unique_activity_options):
            existing_action, existing_tokens = activity_signature(existing_label)
            if (
                action == existing_action
                and tokens
                and existing_tokens
                and len(tokens.intersection(existing_tokens)) / min(len(tokens), len(existing_tokens)) >= 0.7
            ):
                duplicate_index = index
                break
        if duplicate_index is None:
            unique_activity_options.append((label, titles))
        else:
            existing_label, existing_titles = unique_activity_options[duplicate_index]
            unique_activity_options[duplicate_index] = (
                existing_label, list(dict.fromkeys(existing_titles + titles))
            )
    activity_options = unique_activity_options
    if len(activity_options) < 2 and len(supported_activities) >= 2:
        activity_options = []
        for item in supported_activities:
            label = re.sub(
                r"\b(capability|feature|functionality)\b", "", item.title, flags=re.IGNORECASE
            )
            label = " ".join(label.split()).strip(" .:-")
            selected = re.fullmatch(r"(.+?)\s+selection", label, re.IGNORECASE)
            if selected:
                label = f"Choose {selected.group(1).strip().casefold()}"
            activity_options.append((label or item.title, [item.title]))
    for question in data["questions"]:
        if not re.search(r"\b(simple|easier|easy to use|intuitive|straightforward)\b", question["text"], re.IGNORECASE):
            continue
        linked = [
            item for item in candidate.requirements
            if any(requirement_identity(title) == requirement_identity(item.title)
                   for title in question.get("related_titles", []))
        ]
        if not any(re.search(r"\b(simple|easy|ease|design|usability)\b", item.title + " " + item.category, re.IGNORECASE)
                   for item in linked):
            continue
        if len(activity_options) < 2:
            continue
        labels = [label for label, _ in activity_options]
        question["text"] = (
            "Which task should be easiest for people to complete: "
            + ", ".join(f"“{label}”" for label in labels[:-1])
            + (", or " if len(labels) > 2 else " or ")
            + f"“{labels[-1]}”?"
        )
        question["why_it_matters"] = (
            "This helps prioritize the customer activities already included in the project request."
        )
        # A general ease-of-use preference should not crowd out unresolved
        # behavior, responsibility, or asset-use decisions in the first batch.
        question["priority"] = "medium"
        question["question_type"] = "single_choice"
        question["options"] = [
            {
                "label": label,
                "value": re.sub(r"[^a-z0-9]+", "_", label.casefold()).strip("_") or f"activity_{index + 1}",
            }
            for index, (label, _) in enumerate(activity_options)
        ] + [{"label": "I’m not sure yet", "value": "undecided"}]
    return AnalysisCandidate.model_validate(data)


def add_source_backed_responsibility_facts(
    candidate: AnalysisCandidate, source_text: str | None
) -> AnalysisCandidate:
    """Retain explicitly stated material owners as separate, evidenced facts."""
    if not source_text:
        return candidate
    data = candidate.model_dump(mode="json")
    supplied_content_quote = next((
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text)
        if re.search(r"\b(?:provide|supply)\w*\b", sentence, re.IGNORECASE)
        and re.search(r"\b(?:content|text|copy|photo|image|logo|asset)s?\b", sentence, re.IGNORECASE)
    ), None)
    if supplied_content_quote:
        for requirement in data["requirements"]:
            if (
                requirement.get("status") == "missing"
                and "content responsibility" in requirement_identity(requirement.get("title", ""))
            ):
                old_title = requirement["title"]
                requirement["title"] = "Content maintenance after delivery"
                requirement["description"] = (
                    "Who will maintain or update the supplied content after the project is delivered?"
                )
                requirement["category"] = "responsibilities"
                requirement["kind"] = "decision"
                for question in data["questions"]:
                    if any(
                        requirement_identity(title) == requirement_identity(old_title)
                        for title in question.get("related_titles", [])
                    ):
                        question["related_titles"] = [
                            requirement["title"] if requirement_identity(title) == requirement_identity(old_title) else title
                            for title in question.get("related_titles", [])
                        ]
                        question["text"] = "Who will maintain or update the supplied content after the project is delivered?"
                        question["why_it_matters"] = (
                            "Ongoing updates determine whether the client or freelancer needs to maintain the content."
                        )
                        question["internal_intent"] = "Content maintenance after delivery"
    responsibility = re.compile(
        r"(?P<actor>i(?:['’]ll| will)|we(?:['’]ll| will)|my manager|the manager|manager|"
        r"the client|client|staff|owner)\s+"
        r"(?:(?:will|shall|can|must|should)\s+)?"
        r"(?P<verb>provide|supply|update|maintain|manage|edit|replace)\s+"
        r"(?P<resource>[^,.;!?]+)",
        re.IGNORECASE,
    )
    gerunds = {
        "provide": "providing", "supply": "supplying", "update": "updating",
        "maintain": "maintaining", "manage": "managing", "edit": "editing",
        "replace": "replacing",
    }
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text):
        clauses = re.split(r",\s*but\s+|\bbut\s+", sentence, flags=re.IGNORECASE)
        resource_context = ""
        for clause in clauses:
            match = responsibility.search(clause)
            if not match:
                continue
            actor_text = " ".join(match.group("actor").split()).casefold()
            actor = (
                "Client" if actor_text in {"i'll", "i’ll", "i will", "we'll", "we’ll", "we will", "the client", "client", "owner"}
                else "Manager" if "manager" in actor_text
                else "Staff"
            )
            verb = match.group("verb").casefold()
            resource = " ".join(match.group("resource").split()).strip(" ")
            if re.fullmatch(r"(?:them|it|these|those)", resource, re.IGNORECASE):
                resource = resource_context
            elif resource and not re.search(r"\b(photo|image|picture|content|text|copy|logo|mascot|asset|file|material)s?\b", resource, re.IGNORECASE):
                resource = resource_context or resource
            if not resource:
                continue
            resource_context = resource
            action = {
                "provide": "provides", "supply": "supplies", "update": "updates",
                "maintain": "maintains", "manage": "manages", "edit": "edits",
                "replace": "replaces",
            }[verb]
            resources = [resource]
            remainder = clause[match.end():]
            for listed in re.split(r",|\band\b", remainder, flags=re.IGNORECASE):
                listed = listed.strip(" .:-")
                if listed and re.search(
                    r"\b(photo|image|picture|content|text|copy|logo|mascot|asset|file|material)s?\b",
                    listed,
                    re.IGNORECASE,
                ):
                    resources.append(listed)
            for resource_item in dict.fromkeys(resources):
                title = f"{actor} {action} {resource_item}"
                identity = requirement_identity(title)
                if any(requirement_identity(item.get("title", "")) == identity for item in data["requirements"]):
                    continue
                data["requirements"].append({
                    "title": title,
                    "description": f"{actor} is responsible for {gerunds[verb]} {resource_item}.",
                    "category": "responsibility",
                    "kind": "requirement",
                    "status": "confirmed",
                    "applicability": "applicable",
                    "importance": "medium",
                    "decision_owner": "client",
                    "disposition": "included",
                    "evidence": [{"quote": sentence.strip()}],
                })
    return AnalysisCandidate.model_validate(data)


def add_material_decision_questions(
    candidate: AnalysisCandidate, source_text: str | None
) -> AnalysisCandidate:
    """Keep common behavior decisions visible when first-pass extraction omits them."""
    if not source_text:
        return candidate
    data = candidate.model_dump(mode="json")
    rules = [
        {
            "trigger": r"\b(book(?:ing|ings)?|reservations?|reserve)\b.{0,80}\b(tables?|appointments?|slots?|dates?|times?)\b",
            "answered": r"\b(party size|\d+\s+(?:people|guests|seats)|capacity|available|availability|limit)\b",
            "title": "Booking party size",
            "equivalent": r"party size|group size|number of (?:people|guests)|how many (?:people|guests)",
            "description": "Clarify how many people can be included in one booking.",
            "question": "How many people should each booking allow for?",
            "intent": "Clarify the party size or group size for a booking.",
        },
        {
            "trigger": r"\b(book(?:ing|ings)?|reservations?|reserve)\b.{0,100}\b(dates?|times?|slots?|appointments?)\b",
            "answered": r"\b(availability|available dates?|available times?|capacity|maximum|limit|blackout)\b",
            "title": "Booking availability and capacity",
            "equivalent": r"availability|available (?:dates?|times?)|time slots?|capacity|full (?:time )?slots?",
            "description": "Clarify which booking times are available and how overlapping requests are handled.",
            "question": "Which dates and times should be available, and how should the system handle a full time slot?",
            "intent": "Clarify booking availability and capacity rules.",
        },
        {
            "trigger": r"\b(book(?:ing|ings)?|reservations?|reserve|appointments?)\b",
            "answered": r"\b(cancel(?:lation)?|reschedul\w*|change an? (?:appointment|reservation|booking)|modify)\b",
            "title": "Booking changes and cancellation",
            "equivalent": r"cancel|reschedul|change (?:or )?(?:a )?booking|booking changes?",
            "description": "Clarify whether clients can change or cancel a booking and any rules that apply.",
            "question": "Can people change or cancel a booking after it is made, and are there any limits on when?",
            "intent": "Clarify booking changes and cancellation rules.",
        },
        {
            "trigger": r"\b(managers?|supervisors?|approvers?)\b.{0,100}\b(approve|approval|review)\b|\bapproval\b.{0,80}\badjustments?\b",
            "answered": r"\b(reject(?:ed|ion)?|declin(?:e|ed)|deny|denied)\b",
            "title": "Approval rejection behavior",
            "equivalent": r"reject|declin|den(?:y|ied)|approval rejection",
            "description": "Clarify what happens to a proposed change when an approver rejects it.",
            "question": "What should happen to the proposed change and its explanation if the manager rejects it?",
            "intent": "Clarify the outcome of a rejected approval.",
        },
        {
            "trigger": r"\b(shared (?:study )?(?:space|workspace)|workspace owner)\b",
            "answered": r"\b(invite|add|join|membership|who can bring|who can add)\b",
            "title": "Shared workspace invitations",
            "equivalent": r"invitation|invite|add (?:new )?colleagues?|join the (?:shared )?(?:study )?space",
            "description": "Clarify who can add colleagues to the shared workspace.",
            "question": "Who can invite or add colleagues to the shared workspace?",
            "intent": "Clarify shared workspace membership and invitation responsibility.",
        },
        {
            "trigger": r"\b(mention|tag)\w*\b.{0,60}\b(colleagues?|coworkers?|researchers?|people|users?)\b|\b(colleagues?|coworkers?)\b.{0,50}\b(mention|tag)\w*\b",
            "answered": r"\b(notif(?:y|ies|ication)|alert|message|email)\w*\b",
            "title": "Mention notifications",
            "equivalent": r"mention.{0,50}notif|notif.{0,50}mention|alert.{0,50}mention|mentioned colleagues?",
            "description": "Clarify whether mentioning a colleague should notify them.",
            "question": "Should mentioning a colleague notify them, or is the mention only a reference in the note?",
            "intent": "Clarify the behavior of colleague mentions.",
        },
        {
            "trigger": r"\b(see|show|track|record)\b.{0,40}\b(who changed|changes|change history|history)\b|\b(who changed|change history)\b",
            "answered": r"\b(previous version|before and after|full history|every edit|version history)\b",
            "title": "Change history detail",
            "equivalent": r"change history|history.{0,60}(?:edit|previous|detail)|previous (?:text|version)|each edit|who changed",
            "description": "Clarify how much of each change should be retained and shown.",
            "question": "Should the history show only who changed a note, or also the previous text and each edit?",
            "intent": "Clarify the detail retained in change history.",
        },
        {
            "trigger": r"\b(?:two|both|multiple|several)\b.{0,80}\b(?:probes?|sensors?|readings?)\b.{0,80}\b(disagree|differ|mismatch|conflict)\b|\b(disagree|differ|mismatch)\b.{0,80}\b(?:two|both|multiple|several)\b.{0,80}\b(?:probes?|sensors?|readings?)\b",
            "answered": r"\b(threshold|tolerance|within\s+\d|difference of\s+\d|variance of\s+\d)\b",
            "title": "Probe disagreement threshold",
            "equivalent": r"probe.{0,60}(?:disagree|difference|variance|threshold|tolerance)|(?:disagree|difference|variance|threshold|tolerance).{0,60}probes?",
            "description": "Clarify how much difference between probe readings counts as disagreement.",
            "question": "What difference between the two probe readings should count as a disagreement?",
            "intent": "Clarify the threshold for disagreeing probe readings.",
        },
        {
            "trigger": r"\b(target range|temperature range|setpoint)\b.{0,80}\b(device|controller|instrument)\b|\b(device|controller|instrument)\b.{0,80}\b(target range|temperature range|setpoint)\b",
            "answered": r"\b(persist|retain|save|restore|power cycle|restart|power loss)\w*\b",
            "title": "Target range persistence",
            "equivalent": r"target range.{0,60}(?:persist|restart|power)|(?:persist|restart|power).{0,60}target range",
            "description": "Clarify whether a configured target range should survive power loss or restart.",
            "question": "Should the target range remain set after the controller loses power or restarts?",
            "intent": "Clarify whether target settings persist across restarts.",
        },
    ]

    for rule in rules:
        trigger = re.compile(rule["trigger"], re.IGNORECASE)
        if not trigger.search(source_text) or re.search(rule["answered"], source_text, re.IGNORECASE):
            continue
        parent = next((
            item for item in data["requirements"]
            if item.get("status") == "confirmed"
            and item.get("disposition") == "included"
            and any(
                evidence.get("quote", "").strip() in source_text
                and trigger.search(evidence.get("quote", ""))
                for evidence in item.get("evidence", [])
            )
        ), None)
        if parent is None:
            continue
        title_pattern = re.compile(rule["title"].replace(" ", r"\s*"), re.IGNORECASE)
        equivalent_pattern = re.compile(rule["equivalent"], re.IGNORECASE)
        if any(
            item.get("status") in {"missing", "unclear"}
            and (
                title_pattern.search(f"{item.get('title', '')} {item.get('description', '')}")
                or equivalent_pattern.search(f"{item.get('title', '')} {item.get('description', '')}")
            )
            for item in data["requirements"]
        ) or any(
            title_pattern.search(f"{question.get('text', '')} {question.get('internal_intent', '')}")
            or equivalent_pattern.search(f"{question.get('text', '')} {question.get('internal_intent', '')}")
            for question in data["questions"]
        ):
            continue
        data["requirements"].append({
            "title": rule["title"],
            "description": rule["description"],
            "category": "project_specific_decision",
            "kind": "decision",
            "status": "missing",
            "applicability": "applicable",
            "importance": "high",
            "decision_owner": "client",
            "disposition": "uncertain",
            "evidence": [],
            "uncertainty_reason": "The source supports the activity but does not specify this behavior.",
        })
        data["questions"].append({
            "text": rule["question"],
            "why_it_matters": "This answer changes how the requested activity should behave.",
            "priority": "high",
            "internal_intent": rule["intent"],
            "question_type": "short_text",
            "options": [],
            "related_titles": [parent.get("title", ""), rule["title"]],
        })
    return AnalysisCandidate.model_validate(data)


def add_time_selection_confirmation_dependency(
    candidate: AnalysisCandidate, source_text: str | None
) -> AnalysisCandidate:
    """Surface a reviewable timing choice when selection and approval are co-stated."""
    if not source_text:
        return candidate
    data = candidate.model_dump(mode="json")
    time_selection = re.compile(
        r"\b(pickup date|time slot|appointment|booking|date|time)\b", re.IGNORECASE
    )
    confirmation = re.compile(r"\b(confirm(?:ation|ed)?|approv(?:al|e|ed))\b", re.IGNORECASE)
    for selected in data["requirements"]:
        if selected.get("status") != "confirmed" or selected.get("disposition") != "included":
            continue
        resource_match = time_selection.search(
            f"{selected.get('title', '')} {selected.get('description', '')}"
        )
        if not resource_match:
            continue
        selected_quotes = [
            item.get("quote", "").strip()
            for item in selected.get("evidence", [])
            if item.get("quote", "").strip() in source_text
        ]
        if not selected_quotes:
            continue
        for decision in data["requirements"]:
            if (
                decision is selected
                or decision.get("status") not in {"missing", "unclear"}
                or decision.get("decision_owner", "client") not in {"client", "joint"}
                or not confirmation.search(
                    f"{decision.get('title', '')} {decision.get('description', '')}"
                )
            ):
                continue
            decision_quotes = [
                item.get("quote", "").strip()
                for item in decision.get("evidence", [])
                if item.get("quote", "").strip() in source_text
            ]
            co_stated = any(
                selected_quote in sentence and decision_quote in sentence
                for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text)
                for selected_quote in selected_quotes
                for decision_quote in decision_quotes
            )
            if not co_stated:
                continue

            resource = " ".join(resource_match.group(0).split()).casefold()
            subject_match = re.search(
                r"\b(order|booking|reservation|request)\b",
                f"{decision.get('title', '')} {decision.get('description', '')}",
                re.IGNORECASE,
            )
            subject = subject_match.group(1).casefold() if subject_match else "request"
            title = f"{resource.title()} reservation timing"
            identity = requirement_identity(title)
            existing_timing = next(
                (
                    item for item in data["requirements"]
                    if requirement_identity(item.get("title", "")) == identity
                ),
                None,
            )
            if existing_timing and existing_timing.get("status") == "confirmed":
                continue
            if existing_timing is None:
                existing_timing = {
                    "title": title,
                    "description": (
                        f"Clarify when the selected {resource} is held in relation to {subject} confirmation."
                    ),
                    "category": "project_specific_decision",
                    "kind": "decision",
                    "status": "missing",
                    "applicability": "applicable",
                    "importance": "high",
                    "decision_owner": "client",
                    "disposition": "uncertain",
                    "evidence": [],
                    "uncertainty_reason": (
                        "The source requests selecting a date or time and leaves confirmation unresolved, "
                        "but does not say when the selected resource is held."
                    ),
                }
                data["requirements"].append(existing_timing)
            related_titles = list(dict.fromkeys([
                selected.get("title", ""), decision.get("title", ""), existing_timing.get("title", title)
            ]))
            timing_question = next(
                (
                    question for question in data["questions"]
                    if identity in {
                        requirement_identity(linked)
                        for linked in question.get("related_titles", [])
                    }
                    or (
                        re.search(r"\b(hold|reserve|reservation)\b", question.get("text", ""), re.IGNORECASE)
                        and resource in question.get("text", "").casefold()
                    )
                ),
                None,
            )
            if timing_question is None:
                timing_question = {}
                data["questions"].append(timing_question)
            timing_question.update({
                "text": (
                    f"Should the selected {resource} be held when the {subject} request is submitted, "
                    f"or only after the {subject} is confirmed?"
                ),
                "why_it_matters": "This determines how selection and confirmation work together.",
                "priority": "high",
                "internal_intent": f"Clarify when a selected {resource} is held relative to {subject} confirmation.",
                "question_type": "single_choice",
                "options": [
                    {"label": "Hold it when the request is submitted", "value": "when_submitted"},
                    {"label": "Hold it only after confirmation", "value": "after_confirmation"},
                ],
                "related_titles": list(dict.fromkeys(
                    timing_question.get("related_titles", []) + related_titles
                )),
            })
            return AnalysisCandidate.model_validate(data)
    return candidate


def add_requirement_input_and_availability_questions(
    candidate: AnalysisCandidate, source_text: str | None
) -> AnalysisCandidate:
    """Keep material request inputs and date availability on the investigation backlog."""
    if not source_text:
        return candidate
    data = candidate.model_dump(mode="json")
    def has_related_decision(pattern: str, parent: dict) -> bool:
        parent_identity = requirement_identity(parent.get("title", ""))
        parent_tokens = {
            token.rstrip("s") for token in parent_identity.split()
            if token not in {"and", "the", "for", "with", "their", "user"}
        }
        parent_quotes = {
            item.get("quote", "").strip()
            for item in parent.get("evidence", [])
            if item.get("quote", "").strip() in source_text
        }
        linked_in_question = any(
            parent_identity in {
                requirement_identity(linked) for linked in question.get("related_titles", [])
            }
            and re.search(pattern, question.get("text", ""), re.IGNORECASE)
            for question in data["questions"]
        )
        if linked_in_question:
            return True
        for question in data["questions"]:
            question_text = question.get("text", "")
            question_tokens = {
                token.rstrip("s") for token in requirement_identity(question_text).split()
                if token not in {"what", "should", "the", "be", "provide", "when", "submitting"}
            }
            if re.search(pattern, question_text, re.IGNORECASE) and len(
                parent_tokens.intersection(question_tokens)
            ) >= 2:
                return True
        for item in data["requirements"]:
            if (
                item is parent
                or item.get("status") not in {"missing", "unclear"}
                or item.get("decision_owner", "client") not in {"client", "joint"}
                or item.get("disposition") == "excluded"
                or not re.search(pattern, f"{item.get('title', '')} {item.get('description', '')}", re.IGNORECASE)
            ):
                continue
            item_tokens = {
                token.rstrip("s")
                for token in requirement_identity(item.get("title", "")).split()
                if token not in {"and", "the", "for", "with", "their", "user"}
            }
            if len(parent_tokens.intersection(item_tokens)) >= 2:
                return True
            item_quotes = {
                evidence.get("quote", "").strip()
                for evidence in item.get("evidence", [])
                if evidence.get("quote", "").strip() in source_text
            }
            if parent_quotes.intersection(item_quotes):
                return True
        return False

    def add_decision(parent: dict, title: str, description: str, question_text: str, intent: str) -> None:
        identity = requirement_identity(title)
        if any(requirement_identity(item.get("title", "")) == identity for item in data["requirements"]):
            return
        data["requirements"].append({
            "title": title,
            "description": description,
            "category": "project_specific_decision",
            "kind": "decision",
            "status": "missing",
            "applicability": "applicable",
            "importance": "high",
            "decision_owner": "client",
            "disposition": "uncertain",
            "evidence": [],
            "uncertainty_reason": "The requested activity is source-supported, but this behavior is undecided.",
        })
        data["questions"].append({
            "text": question_text,
            "why_it_matters": "This clarifies the information or rules needed to implement the requested activity.",
            "priority": "high",
            "internal_intent": intent,
            "question_type": "short_text",
            "options": [],
            "related_titles": [parent.get("title", ""), title],
        })

    for parent in list(data["requirements"]):
        if parent.get("status") != "confirmed" or parent.get("disposition") != "included":
            continue
        quotes = [
            evidence.get("quote", "").strip()
            for evidence in parent.get("evidence", [])
            if evidence.get("quote", "").strip() in source_text
        ]
        if not quotes:
            continue
        title = parent.get("title", "").strip()
        request_quote = next((
            quote for quote in quotes
            if re.search(r"\brequest(?:s|ed|ing)?\s+(?:custom\s+)?(?:orders?|cakes?|products?|items?)\b", quote, re.IGNORECASE)
        ), "")
        if request_quote and not has_related_decision(
            r"\b(details?|information|fields?|content)\b", parent
        ):
            request_match = re.search(r"\brequests?\s+(.+)$", title, re.IGNORECASE)
            if not request_match and request_quote:
                request_match = re.search(
                    r"\brequests?\s+((?:custom\s+)?(?:orders?|cakes?|products?|items?))\b",
                    request_quote, re.IGNORECASE,
                )
            subject = (
                request_match.group(1).strip(" .:-")
                if request_match
                else re.sub(r"\brequests?\b", "", title, flags=re.IGNORECASE).strip(" .:-")
            )
            add_decision(
                parent,
                f"{title.title()} information requirements",
                f"Clarify what information must be supplied when requesting {subject.casefold()}.",
                f"What information should customers provide when requesting {subject.casefold()}?",
                f"Clarify information required for {subject.casefold()}.",
            )

        time_match = re.search(r"\b(pickup date|date|time slot|appointment time|time)\b", title, re.IGNORECASE)
        if time_match and re.search(r"\b(select|selection|choose|choice|pick|book|reserve)\b", title, re.IGNORECASE) and not has_related_decision(
            r"\b(available|availability|capacity|lead time|advance notice|date rule|date window)\b", parent
        ):
            resource = time_match.group(1).casefold()
            add_decision(
                parent,
                f"{resource.title()} availability rules",
                f"Clarify which {resource} options can be selected and what rules limit availability.",
                f"What rules should determine which {resource} options are available to select?",
                f"Clarify availability rules for {resource} selection.",
            )

    resource_availability = re.compile(
        r"\b(?:already have|have|own|available|existing)\s+(?:a\s+|an\s+|the\s+)?"
        r"(?P<resources>[^.!?\n]{1,100}?)\s*[.!?]",
        re.IGNORECASE,
    )
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text):
        match = resource_availability.search(sentence)
        if not match:
            continue
        resource_phrase = " ".join(match.group("resources").split()).strip(" ,")
        if not re.search(
            r"\b(logo|mascot|asset|photo|image|picture|file|material|template|document)\b",
            resource_phrase,
            re.IGNORECASE,
        ):
            continue
        if re.search(
            r"\b(?:must|should|want|need)\s+(?:to\s+)?(?:use|display|include|incorporate|feature|place)\b",
            sentence,
            re.IGNORECASE,
        ):
            continue
        quote = sentence.strip()
        parent = next(
            (
                item for item in data["requirements"]
                if any(
                    evidence.get("quote", "").strip() in quote
                    or quote in evidence.get("quote", "").strip()
                    for evidence in item.get("evidence", [])
                    if evidence.get("quote", "").strip()
                )
            ),
            None,
        )
        title = f"{resource_phrase.title()} intended use"
        identity = requirement_identity(title)
        existing_decision = next(
            (
                item for item in data["requirements"]
                if item.get("status") in {"missing", "unclear"}
                and re.search(r"\b(use|usage|placement|display|appear|incorporate)\b", f"{item.get('title', '')} {item.get('description', '')}", re.IGNORECASE)
                and re.search(r"\b(logo|mascot|asset|photo|image|picture|file|material)\b", f"{item.get('title', '')} {item.get('description', '')}", re.IGNORECASE)
            ),
            None,
        )
        if existing_decision is None:
            existing_decision = next(
                (item for item in data["requirements"] if requirement_identity(item.get("title", "")) == identity),
                None,
            )
        if existing_decision is None:
            existing_decision = {
                "title": title,
                "description": f"Clarify whether and where the existing {resource_phrase.casefold()} should be used.",
                "category": "project_specific_decision",
                "kind": "decision",
                "status": "missing",
                "applicability": "applicable",
                "importance": "medium",
                "decision_owner": "client",
                "disposition": "uncertain",
                "evidence": [],
                "uncertainty_reason": "The source establishes that the resource exists but does not establish its intended use.",
            }
            data["requirements"].append(existing_decision)
        related_titles = [existing_decision.get("title", title)]
        if parent:
            related_titles.insert(0, parent.get("title", ""))
        related_titles = list(dict.fromkeys(related_titles))
        asset_question = next(
            (
                question for question in data["questions"]
                if re.search(r"\b(logo|mascot|asset|photo|image|picture|file|material)\b", question.get("text", ""), re.IGNORECASE)
                and re.search(r"\b(use|used|display|placement|appear|where|incorporate|include|included|feature)\b", question.get("text", ""), re.IGNORECASE)
            ),
            None,
        )
        if asset_question:
            asset_question["text"] = (
                f"Where, if anywhere, would you like the existing {resource_phrase.casefold()} to be used?"
            )
            asset_question["why_it_matters"] = (
                "This keeps an available resource from becoming an assumed design requirement."
            )
            asset_question["priority"] = "medium"
            asset_question["internal_intent"] = f"Clarify intended use of existing {resource_phrase.casefold()}."
            asset_question["question_type"] = "short_text"
            asset_question["options"] = []
            asset_question["related_titles"] = list(dict.fromkeys(
                asset_question.get("related_titles", []) + related_titles
            ))
        else:
            data["questions"].append({
                "text": f"Where, if anywhere, would you like the existing {resource_phrase.casefold()} to be used?",
                "why_it_matters": "This keeps an available resource from becoming an assumed design requirement.",
                "priority": "medium",
                "internal_intent": f"Clarify intended use of existing {resource_phrase.casefold()}.",
                "question_type": "short_text",
                "options": [],
                "related_titles": related_titles,
            })
    return AnalysisCandidate.model_validate(data)
    return AnalysisCandidate.model_validate(data)


def contextualize_question_batch(
    candidate: AnalysisCandidate,
    questions: list[dict],
    requirements: list[dict],
    source_text: str,
) -> list[dict]:
    """Apply source-grounded quality wording after deterministic question generation."""
    if not questions:
        return questions
    title_by_id = {item.get("id"): item["title"] for item in requirements if item.get("id")}
    synthetic = candidate.model_dump(mode="json")
    synthetic["requirements"] = [
        {
            "title": item["title"],
            "status": item["status"],
            "disposition": item["disposition"],
            "evidence": [
                {"quote": evidence["quote"]}
                for evidence in item.get("evidence", [])
                if evidence.get("quote")
            ],
        }
        for item in requirements
    ]
    synthetic["questions"] = [
        {
            "text": question["text"],
            "why_it_matters": question.get("why_it_matters", ""),
            "priority": question.get("priority", "medium"),
            "related_titles": [
                title_by_id[requirement_id]
                for requirement_id in question.get("related_requirement_ids", [])
                if requirement_id in title_by_id
            ],
            "internal_intent": question.get("internal_intent", ""),
            "question_type": question.get("question_type", "short_text"),
            "options": question.get("options", []),
            "help_text": question.get("help_text", ""),
        }
        for question in questions
    ]
    revised = contextualize_quality_questions(
        AnalysisCandidate.model_validate(synthetic), source_text
    ).questions
    return [
        {
            **question,
            "text": revision.text,
            "why_it_matters": revision.why_it_matters,
            "question_type": revision.question_type,
            "options": revision.options,
            "help_text": revision.help_text,
        }
        for question, revision in zip(questions, revised)
    ]


def _row_value(row: Requirement | None):
    if row is None:
        return None
    if getattr(row, "review_state", "clear") != "clear":
        return {"__state__": "unknown"}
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


def complexity_exploration(
    capability_keys: set[str],
    decisions: dict,
    *,
    nodes=None,
    max_depth: int | None = None,
    max_nodes: int | None = None,
    assessments: dict[str, str] | None = None,
) -> dict:
    """Explore reviewed decision branches breadth first, stopping at unresolved parents."""
    definitions = nodes if nodes is not None else getattr(CAPABILITY_REGISTRY, "complexity_nodes", [])
    settings = get_settings()
    max_depth = settings.complexity_max_depth if max_depth is None else max_depth
    max_nodes = settings.complexity_max_nodes if max_nodes is None else max_nodes
    by_key = {node.key: node for node in definitions}
    children = {child for node in definitions for child in node.children}
    queue = deque(
        (node.key, (), ()) for node in definitions
        if node.key not in children and node.capability_key in capability_keys
    )
    visited = set()
    entries = []
    truncated = False
    cycles = 0
    while queue:
        key, path, parent_ids = queue.popleft()
        if key in path:
            cycles += 1
            continue
        if key in visited:
            continue
        if len(path) >= max_depth or len(visited) >= max_nodes:
            truncated = True
            continue
        node = by_key.get(key)
        if node is None or node.capability_key not in capability_keys:
            continue
        visited.add(key)
        conditions = [_condition_value(condition, decisions) for condition in node.conditions]
        if node.any_context_capabilities:
            conditions.append(
                True if capability_keys.intersection(node.any_context_capabilities) else None
            )
        for dependency in node.dependencies:
            dependency_node = by_key.get(dependency)
            row = decisions.get(requirement_identity(dependency_node.decision.identity)) if dependency_node else None
            conditions.append(_condition_value(
                _known_condition(dependency_node.decision.identity), decisions
            ) if row and dependency_node else None)
        state = False if False in conditions else None if None in conditions else True
        if assessments is not None:
            assessment = assessments.get(key)
            if assessment in {"not_applicable", "developer_owned"}:
                state = False
            elif assessment == "relevant_answered":
                row = decisions.get(requirement_identity(node.decision.identity))
                if _row_value(row) in (None, {"__state__": "unknown"}, {"__state__": "inactive"}):
                    state = None
            elif assessment not in {"relevant_unresolved", "conditional"} and (
                not path or not node.conditions
            ):
                state = None
            if assessment == "conditional" and not node.conditions:
                state = None
        current_path = (*path, key)
        entries.append({
            "node": node, "state": state, "path": current_path, "parent_ids": parent_ids,
        })
        row = decisions.get(requirement_identity(node.decision.identity))
        if state is True and row and _row_value(row) not in (
            None, {"__state__": "unknown"}, {"__state__": "inactive"}, {"__state__": "excluded"}
        ):
            for child in node.children:
                queue.append((child, current_path, (*parent_ids, row.id) if row.id else parent_ids))
    return {"entries": entries, "truncated": truncated, "visited_count": len(visited),
            "cycles_detected": cycles, "max_depth": max_depth, "max_nodes": max_nodes}


def validate_complexity_assessments(candidate: AnalysisCandidate, targets: list[dict], source: str) -> dict:
    """Accept assessments only for supplied targets with verifiable source evidence."""
    allowed = {
        node["id"]: node for target in targets
        for node in target.get("complexity_exploration", {}).get("nodes", [])
    }
    accepted = {}
    details = []
    rejected = 0
    for item in candidate.complexity_assessments:
        if item.node_id not in allowed or item.node_id in accepted:
            rejected += 1
            continue
        if item.status != "insufficient_information" and not any(
            e.quote.strip() and e.quote.strip() in source for e in item.evidence
        ):
            rejected += 1
            continue
        if item.decision_title and requirement_identity(item.decision_title) != requirement_identity(
            allowed[item.node_id]["decision_identity"]
        ):
            rejected += 1
            continue
        accepted[item.node_id] = item.status
        detail = item.model_dump(mode="json")
        detail["evidence"] = [
            evidence for evidence in detail["evidence"]
            if evidence["quote"].strip() and evidence["quote"].strip() in source
        ]
        details.append(detail)
    return {"states": accepted, "rejected_count": rejected,
            "unassessed_count": len(allowed.keys() - accepted.keys()), "details": details}


def _known_condition(identity):
    from app.registries.schemas import ActivationCondition

    return ActivationCondition(decision_identity=identity, operator="known")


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
    affected_requirement_ids: set[str] | None = None,
    complexity_assessments: dict[str, str] | None = None,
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
    if complexity_assessments is None:
        latest = db.scalar(
            select(AnalysisRun).where(AnalysisRun.project_id == project_id)
            .order_by(AnalysisRun.created_at.desc()).limit(1)
        )
        if latest:
            complexity_assessments = (
                (latest.result or {}).get("gap_investigation", {})
                .get("complexity_assessments", {}).get("states", {})
            )
    for _ in range(max_passes):
        pass_changed = False
        active.clear()
        grouped: dict[str, list[tuple[object, object, bool | None, list[Requirement | None]]]] = {}
        supported_capabilities = set()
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
                supported_capabilities.add(capability.key)
            if not capability.activation_conditions:
                supported, uncertain = _requirements_supporting(capability, by_identity)
                parent_rows = [*supported, *uncertain]
            for slot in capability.generated_requirement_slots:
                grouped.setdefault(requirement_identity(slot.identity), []).append(
                    (capability, slot, result, parent_rows)
                )

        plan = complexity_exploration(
            supported_capabilities, by_identity, assessments=complexity_assessments
        )
        truncated = truncated or plan["truncated"]
        capabilities = {item.key: item for item in CAPABILITY_REGISTRY.capabilities}
        nodes = getattr(CAPABILITY_REGISTRY, "complexity_nodes", [])
        affected_nodes = None
        if affected_requirement_ids is not None:
            affected_identities = {
                requirement_identity(row.identity_key or row.title)
                for row in rows if row.id in affected_requirement_ids
            }
            # Follow persisted parent links and registry conditions to include
            # downstream decisions when a client changes a prerequisite.
            changed_ids = set(affected_requirement_ids)
            while True:
                descendants = [
                    row for row in rows if row.id not in changed_ids
                    and changed_ids.intersection(row.parent_requirement_ids or [])
                ]
                if not descendants:
                    break
                changed_ids.update(row.id for row in descendants)
                affected_identities.update(
                    requirement_identity(row.identity_key or row.title) for row in descendants
                )
            affected_caps = {
                cap.key for cap in CAPABILITY_REGISTRY.capabilities
                if any(requirement_identity(c.decision_identity) in affected_identities
                       for c in cap.activation_conditions)
            }
            for cap in CAPABILITY_REGISTRY.capabilities:
                if not cap.activation_conditions:
                    supported, uncertain = _requirements_supporting(cap, by_identity)
                    if any(row.id in changed_ids for row in (*supported, *uncertain)):
                        affected_caps.add(cap.key)
            affected_nodes = {
                node.key for node in nodes
                if node.capability_key in affected_caps
                or set(node.any_context_capabilities) & affected_caps
                or requirement_identity(node.decision.identity) in affected_identities
                or any(requirement_identity(c.decision_identity) in affected_identities
                       for c in node.conditions)
            }
            while True:
                expanded = affected_nodes | {
                    child for node in nodes if node.key in affected_nodes
                    for child in (*node.children, *node.dependencies)
                } | {
                    node.key for node in nodes if set(node.dependencies) & affected_nodes
                }
                if expanded == affected_nodes:
                    break
                affected_nodes = expanded
        explored = {entry["node"].key: entry for entry in plan["entries"]}
        rows_by_id = {row.id: row for row in rows}
        discovery_paths = {}
        for node in nodes:
            if affected_nodes is not None and node.key not in affected_nodes:
                continue
            identity = requirement_identity(node.decision.identity)
            entry = explored.get(node.key)
            if entry is None:
                if plan["truncated"]:
                    continue
                # Retire previously derived branches without deleting their answers.
                if identity not in by_identity:
                    continue
                state, parents = False, []
            else:
                state = entry["state"]
                parents = [rows_by_id[key] for key in entry["parent_ids"] if key in rows_by_id]
                discovery_paths[identity] = " → ".join(entry["path"])
            grouped.setdefault(identity, []).append(
                (capabilities[node.capability_key], node.decision, state, parents)
            )

        for identity, sources in grouped.items():
            row = by_identity.get(identity)
            if row is None:
                # A semantic or registry-derived decision may already cover a
                # generated slot even when its display title ends differently.
                # Reuse only one open, in-scope decision with the same conservative
                # normalized base; ambiguous matches remain separate for review.
                equivalent_rows = [
                    item for item in rows
                    if item.kind == "decision"
                    and item.status in {"missing", "unclear", "confirmed"}
                    and item.applicability != "not_applicable"
                    and item.disposition not in {"excluded", "conflicting"}
                    and _decision_identity_for_dedup(
                        item.identity_key or item.title, normalized=bool(item.identity_key)
                    )
                    == _decision_identity_for_dedup(identity, normalized=True)
                    and len(_decision_identity_for_dedup(identity, normalized=True).split()) >= 2
                ]
                if len(equivalent_rows) == 1:
                    row = equivalent_rows[0]
                    by_identity[identity] = row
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
            active_keys = sorted({item[0].key for item in active_sources})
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
            active_labels = sorted({item[0].label for item in active_sources})
            conditional_labels = sorted({item[0].label for item in conditional_sources})
            explanation = (
                "Currently supported by capability rules: " + ", ".join(active_labels) + "."
                if active_sources
                else "Conditionally relevant to capability rules: " + ", ".join(conditional_labels) + "."
                if conditional_sources
                else "No supporting capability rule is currently active."
            )
            if identity in discovery_paths:
                explanation += f" Discovery path: {discovery_paths[identity]}."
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


def _target_concerns_by_activity(targets: list[dict]) -> dict[str, set[str]]:
    concerns_by_activity: dict[str, set[str]] = {}

    def add_concerns(activity: str, concerns: list[str]) -> None:
        identity = requirement_identity(activity)
        if identity:
            concerns_by_activity.setdefault(identity, set()).update(concerns)

    plan = next((t.get("breadth_first_exploration") for t in targets
                 if t.get("breadth_first_exploration")), {})
    for layer in plan.get("layers", []):
        for node in layer:
            if node.get("label"):
                add_concerns(node["label"], node.get("investigation_lenses", []))
    for target in targets:
        investigation = target.get("requirement_investigation") or {}
        focus = investigation.get("focus_requirement")
        if focus:
            add_concerns(focus, investigation.get("investigation_lenses", []))
        for title in target.get("supporting_requirement_titles", []):
            add_concerns(
                title,
                investigation.get("investigation_lenses", investigation.get("lenses", [])),
            )
    return concerns_by_activity


def materialize_unresolved_assessments(
    candidate: AnalysisCandidate, targets: list[dict]
) -> tuple[AnalysisCandidate, int]:
    """Promote complete, target-linked unresolved assessments to normal candidates.

    Gemini sometimes returns a useful unresolved assessment but omits its parallel
    requirement or question array entry. Preserve that finding through the same
    canonical validation and persistence pipeline. Incomplete or unlinked assessments
    remain review metadata and cannot create project state.
    """
    allowed = _target_concerns_by_activity(targets)
    data = candidate.model_dump(mode="json")
    decisions = {
        requirement_identity(item["title"]): item
        for item in data["requirements"]
        if item.get("kind") == "decision"
    }
    questions = data["questions"]
    promoted = 0
    for assessment in candidate.investigation_assessments:
        if (
            assessment.status != "unresolved"
            or not assessment.decision_title
            or not assessment.question
            or not assessment.unknown.strip()
            or not assessment.impact.strip()
        ):
            continue
        activity_identity = requirement_identity(assessment.activity)
        if assessment.concern not in allowed.get(activity_identity, set()):
            continue
        title = assessment.decision_title.strip()
        identity = requirement_identity(title)
        if not identity:
            continue
        existing = decisions.get(identity)
        if existing and existing.get("status") == "confirmed":
            continue
        if existing is None:
            existing = {
                "title": title,
                "description": assessment.unknown.strip(),
                "category": "discovered_decision",
                "status": "missing",
                "kind": "decision",
                "importance": "medium",
                "decision_owner": "client",
                "evidence": [],
                "uncertainty_reason": assessment.impact.strip(),
                "disposition": "included",
            }
            data["requirements"].append(existing)
            decisions[identity] = existing
            promoted += 1
        elif existing.get("status") == "unclear" and not existing.get("evidence"):
            # An unsupported "unclear" claim cannot pass evidence verification.
            # A validated, target-linked investigation can instead identify a
            # missing decision without asserting an unverified client fact.
            existing.update({
                "status": "missing",
                "description": assessment.unknown.strip(),
                "uncertainty_reason": assessment.impact.strip(),
                "disposition": "uncertain",
            })
            promoted += 1
        if not any(
            identity in {
                requirement_identity(linked)
                for linked in question.get("related_titles", [])
            }
            for question in questions
        ):
            questions.append({
                "text": assessment.question.strip(),
                "why_it_matters": assessment.impact.strip(),
                "priority": "medium",
                "related_titles": [existing["title"]],
                "internal_intent": assessment.unknown.strip(),
                "question_type": "short_text",
                "options": [],
                "help_text": "",
            })
            promoted += 1
    return AnalysisCandidate.model_validate(data), promoted


def investigation_report(candidate: AnalysisCandidate, targets: list[dict]) -> dict:
    """Report model assessments as reviewable analysis, never verified coverage."""
    titles = {requirement_identity(r.title): r for r in candidate.requirements}
    concerns_by_activity = _target_concerns_by_activity(targets)
    activities = set(concerns_by_activity)
    accepted, issues = [], []
    for assessment in candidate.investigation_assessments:
        item = assessment.model_dump(mode="json")
        reason = None
        if requirement_identity(assessment.activity) not in activities:
            reason = "Activity is not linked to an investigation target."
        elif assessment.concern not in concerns_by_activity.get(
            requirement_identity(assessment.activity), set()
        ):
            reason = "Concern is not one of the selected investigation lenses for this activity."
        elif assessment.status == "unresolved":
            decision = titles.get(requirement_identity(assessment.decision_title or ""))
            if not assessment.unknown or not assessment.impact:
                reason = "Unresolved concern has no unknown or impact."
            elif not decision or decision.kind != "decision" or decision.status.value not in {"missing", "unclear"}:
                reason = "Unresolved concern has no open canonical decision candidate."
        elif assessment.status == "dependent" and requirement_identity(
            assessment.prerequisite_decision or ""
        ) not in titles:
            reason = "Prerequisite decision is not present."
        if reason:
            issues.append({"activity": assessment.activity, "concern": assessment.concern, "reason": reason})
        else:
            item["review_state"] = "required"
            accepted.append(item)
    assessed_pairs = {
        (requirement_identity(item["activity"]), item["concern"])
        for item in accepted
    }
    assessed_activities = {activity for activity, _ in assessed_pairs}
    expected_pairs = {
        (activity, concern)
        for activity, concerns in concerns_by_activity.items()
        for concern in concerns
    }
    return {"status": "reported" if accepted else "unassessed", "assessments": accepted,
            "validation_issues": issues,
            "unassessed_activity_count": len(activities - assessed_activities),
            "unassessed_concern_count": len(expected_pairs - assessed_pairs),
            "meaning": "Model-reported investigation observations pending review. They do not establish completeness."}

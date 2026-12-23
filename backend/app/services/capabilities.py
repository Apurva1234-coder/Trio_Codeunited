"""Evidence-bounded validation for model-proposed project capabilities."""

import re

from app.engines import infer_disposition, requirement_identity
from app.registries.service import CAPABILITY_REGISTRY
from app.schemas import AnalysisCandidate
from app.services.semantic_entities import entity_role


def verify_capability_candidates(
    candidate: AnalysisCandidate,
    source_id: str,
    source_text: str,
    candidate_to_requirement: dict[str, str],
) -> tuple[list[dict], list[dict[str, str]]]:
    """Validate candidate provenance and project links without treating proposals as facts."""
    registered = {item.key: item for item in CAPABILITY_REGISTRY.capabilities}
    requirements_by_identity = {
        requirement_identity(requirement.title): requirement
        for requirement in candidate.requirements
    }
    by_key: dict[str, dict] = {}
    review: list[dict[str, str]] = []

    for item in candidate.capabilities:
        canonical = item.registry_key or (item.key if item.key in registered else None)
        if canonical and canonical not in registered:
            review.append({
                "title": item.label,
                "reason": "The proposed registry capability identifier is unknown; it remains a project-specific review proposal.",
            })
            canonical = None

        evidence = []
        for citation in item.evidence:
            quote = citation.quote.strip()
            if citation.source_id and citation.source_id != source_id:
                continue
            offset = source_text.find(quote) if quote else -1
            if offset >= 0:
                evidence.append({
                    "source_id": source_id,
                    "quote": quote,
                    "start_offset": offset,
                    "end_offset": offset + len(quote),
                    "verified": True,
                })

        linked: set[str] = set()
        unsupported_links: list[str] = []
        capability_quotes = [record["quote"].casefold() for record in evidence]
        for title in item.supporting_requirement_titles:
            identity = requirement_identity(title)
            requirement_id = candidate_to_requirement.get(identity)
            supporting_requirement = requirements_by_identity.get(identity)
            if supporting_requirement is None:
                continue
            disposition, _ = infer_disposition(
                supporting_requirement.title,
                source_text,
                supporting_requirement.disposition,
            )
            if (
                supporting_requirement.status.value == "missing"
                or entity_role(supporting_requirement.model_dump(mode="json")) != "functional_requirement"
                or disposition in {"excluded", "conflicting"}
                or supporting_requirement.disposition in {"excluded", "conflicting"}
            ):
                unsupported_links.append(title)
                continue
            requirement_quotes = [
                evidence.quote.strip().casefold()
                for evidence in supporting_requirement.evidence
                if evidence.quote.strip() in source_text
            ] if supporting_requirement else []
            quote_linked = any(
                left in right or right in left
                for left in capability_quotes
                for right in requirement_quotes
            )
            if requirement_id and quote_linked:
                linked.add(requirement_id)
            elif requirement_id:
                unsupported_links.append(title)
        requirement_ids = sorted(linked)
        if unsupported_links:
            review.append({
                "title": item.label,
                "reason": "The capability evidence does not support its linked requirement(s): "
                + ", ".join(unsupported_links),
            })
        if not evidence:
            review.append({
                "title": item.label,
                "reason": "No exact source quotation supports this capability proposal; it was not persisted.",
            })
            continue
        if not requirement_ids:
            review.append({
                "title": item.label,
                "reason": "The proposal does not link to a reconciled project requirement; it was not persisted.",
            })
            continue

        resource_availability_only = re.compile(
            r"\b(?:already have|have|own|available|existing)\b.{0,80}"
            r"\b(?:logo|mascot|asset|photo|image|picture|file|material|template|document|data)s?\b",
            re.IGNORECASE,
        )
        explicit_use = re.compile(
            r"\b(?:use|incorporate|display|include|apply|show|feature|integrate|place)"
            r"(?:s|d|ed|ing)?\b",
            re.IGNORECASE,
        )
        if any(resource_availability_only.search(quote) for quote in (e["quote"] for e in evidence)) and not any(
            explicit_use.search(quote) for quote in (e["quote"] for e in evidence)
        ) and explicit_use.search(f"{item.label} {item.description}"):
            review.append({
                "title": item.label,
                "reason": (
                    "The source confirms that a resource exists but does not request that it be used; "
                    "the capability remains a review proposal and was not persisted."
                ),
            })
            continue

        definition = registered.get(canonical) if canonical else None
        project_specific_label = None
        project_specific_description = None
        if definition:
            supported_text = " ".join(
                f"{requirements_by_identity[identity].title} "
                + " ".join(evidence.quote for evidence in requirements_by_identity[identity].evidence
                           if evidence.quote.strip() in source_text)
                for identity, requirement_id in (
                    (requirement_identity(title), candidate_to_requirement.get(requirement_identity(title)))
                    for title in item.supporting_requirement_titles
                )
                if requirement_id in requirement_ids and identity in requirements_by_identity
            ).casefold()
            definition_terms = [definition.label, *definition.aliases]
            if not any(
                re.search(rf"(?<![a-z0-9]){re.escape(term.casefold())}(?![a-z0-9])", supported_text)
                for term in definition_terms if term.strip()
            ):
                review.append({
                    "title": item.label,
                    "reason": (
                        f"The source-backed activity does not establish the registered meaning "
                        f"'{definition.label}'. Kept as a project-specific capability for review."
                    ),
                })
                related = [
                    requirements_by_identity[requirement_identity(title)]
                    for title in item.supporting_requirement_titles
                    if requirement_identity(title) in requirements_by_identity
                ]
                if related:
                    project_specific_label = related[0].title
                    project_specific_description = related[0].description or related[0].title
                canonical = None

        key = canonical or f"project_{re.sub(r'[^a-z0-9]+', '_', item.key.casefold()).strip('_')}"
        definition = registered.get(canonical) if canonical else None
        record = by_key.setdefault(key, {
            "key": key,
            "label": definition.label if definition else project_specific_label or item.label.strip(),
            "description": (
                definition.description
                if definition
                else project_specific_description or item.description.strip()
            ),
            "requirement_ids": [],
            "evidence": [],
            "provenance": (
                "ai_registry" if definition
                else "ai_explicit" if item.origin == "explicit"
                else "ai_inferred"
            ),
            "review_state": "required",
        })
        record["requirement_ids"] = sorted(set(record["requirement_ids"]) | set(requirement_ids))
        record["decision_proposals"] = sorted(
            set(record.get("decision_proposals", []))
            | {" ".join(value.split()).strip() for value in item.unresolved_decisions if value.strip()}
        )
        evidence_by_marker = {
            (entry["source_id"], entry["quote"]): entry for entry in record["evidence"]
        }
        evidence_by_marker.update({
            (entry["source_id"], entry["quote"]): entry for entry in evidence
        })
        record["evidence"] = list(evidence_by_marker.values())

    return list(by_key.values()), review

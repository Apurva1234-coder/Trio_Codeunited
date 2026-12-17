import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.engines import infer_disposition, requirement_identity
from app.registries.schemas import (
    CapabilityRegistry,
    ComponentRegistry,
    DomainRegistry,
    QuestionTemplateRegistry,
    RegistryBundle,
)
from app.schemas import AnalysisCandidate

DATA_DIR = Path(__file__).parent / "data"


@dataclass(frozen=True)
class RegistryAugmentation:
    candidate: AnalysisCandidate
    domain_key: str
    domain_keys: tuple[str, ...]
    capability_keys: tuple[str, ...]
    review_items: tuple[dict[str, str], ...]


@dataclass(frozen=True)
class LoadedRegistries:
    domains: DomainRegistry
    capabilities: CapabilityRegistry
    components: ComponentRegistry
    questions: QuestionTemplateRegistry


@lru_cache(maxsize=1)
def load_registries() -> LoadedRegistries:
    domains = DomainRegistry.model_validate_json((DATA_DIR / "domains.json").read_text())
    capabilities = CapabilityRegistry.model_validate_json(
        (DATA_DIR / "capabilities.json").read_text()
    )
    components = ComponentRegistry.model_validate_json((DATA_DIR / "components.json").read_text())
    questions = QuestionTemplateRegistry.model_validate_json(
        (DATA_DIR / "question_templates.json").read_text()
    )
    RegistryBundle(domains=domains, capabilities=capabilities)
    component_keys = {item.key for item in components.components}
    capability_keys = {item.key for item in capabilities.capabilities}
    domain_keys = {item.key for item in domains.domains}
    for component in components.components:
        if set(component.trigger_domains) - domain_keys:
            raise ValueError(f"Component {component.key} refers to an unknown domain.")
        if set(component.trigger_capabilities) - capability_keys:
            raise ValueError(f"Component {component.key} refers to an unknown capability.")
        if set(component.depends_on) - component_keys:
            raise ValueError(f"Component {component.key} refers to an unknown component.")
    question_identities = {
        requirement_identity(item.requirement_identity) for item in questions.templates
    }
    for capability in capabilities.capabilities:
        unknown_domains = set(capability.supported_domains) - domain_keys
        if unknown_domains:
            raise ValueError(
                f"Capability {capability.key} refers to unknown domains: "
                f"{', '.join(sorted(unknown_domains))}."
            )
        unknown_components = set(capability.proposed_components) - component_keys
        if unknown_components:
            raise ValueError(
                f"Capability {capability.key} refers to unknown components: "
                f"{', '.join(sorted(unknown_components))}."
            )
        for slot in capability.generated_requirement_slots:
            if requirement_identity(slot.identity) not in question_identities:
                raise ValueError(
                    f"Capability {capability.key} requirement {slot.identity} has no question template."
                )
    return LoadedRegistries(domains, capabilities, components, questions)


REGISTRIES = load_registries()
DOMAIN_REGISTRY = REGISTRIES.domains
CAPABILITY_REGISTRY = REGISTRIES.capabilities
COMPONENT_REGISTRY = REGISTRIES.components
QUESTION_TEMPLATE_REGISTRY = REGISTRIES.questions


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", without_marks).strip()


def _contains_phrase(text: str, phrase: str) -> bool:
    normalized_text = f" {_normalize(text)} "
    normalized_phrase = _normalize(phrase)
    return bool(normalized_phrase) and f" {normalized_phrase} " in normalized_text


def canonical_domain_key(project_type: str) -> str:
    normalized = _normalize(project_type)
    for domain in DOMAIN_REGISTRY.domains:
        if normalized == _normalize(domain.key) or normalized == _normalize(domain.label):
            return domain.key
        if any(normalized == _normalize(alias) for alias in domain.aliases):
            return domain.key
    return DOMAIN_REGISTRY.fallback_domain


def _recognized_domain_key(domain_name: str) -> str | None:
    normalized = _normalize(domain_name)
    for domain in DOMAIN_REGISTRY.domains:
        if normalized in {
            _normalize(domain.key),
            _normalize(domain.label),
            *(_normalize(alias) for alias in domain.aliases),
        }:
            return domain.key
    return None


def capabilities_for_requirements(requirements: list[dict]) -> set[str]:
    """Map evidence-backed, non-excluded requirements to known capabilities."""
    detected: set[str] = set()
    for requirement in requirements:
        if (
            requirement.get("status") != "confirmed"
            or requirement.get("applicability", "applicable") != "applicable"
        ):
            continue
        if requirement.get("disposition") in {"excluded", "uncertain", "conflicting"}:
            continue
        text = " ".join(
            str(requirement.get(field, ""))
            for field in ("title", "description", "category")
        )
        evidence = requirement.get("evidence", [])
        if isinstance(evidence, list):
            text += " " + " ".join(
                str(item.get("quote", "")) for item in evidence if isinstance(item, dict)
            )
        for capability in CAPABILITY_REGISTRY.capabilities:
            if any(_contains_phrase(text, alias) for alias in [capability.label, *capability.aliases]):
                detected.add(capability.key)
    return detected


def _candidate_mentions_slot(candidate_item, slot) -> bool:
    # Match the semantic title, not incidental words in a description. For example,
    # "customers can book appointments" must not be mistaken for the Target users slot
    # just because the description contains the word "customers".
    title = f"{candidate_item.title} {candidate_item.category}"
    aliases = (slot.title, slot.key.replace("_", " "), *slot.aliases)
    return any(_contains_phrase(title, alias) for alias in aliases)


def _slot_for_candidate(candidate_item, domain):
    matches = [slot for slot in domain.slots if _candidate_mentions_slot(candidate_item, slot)]
    return matches[0] if len(matches) == 1 else None


def _source_mentions_slot(source_text: str, slot) -> bool:
    return any(_contains_phrase(source_text, alias) for alias in (slot.title, *slot.aliases))


def augment_analysis_candidate(
    candidate: AnalysisCandidate,
    source_text: str,
    existing_requirement_details: dict[str, dict[str, str]] | None = None,
) -> RegistryAugmentation:
    """Canonicalize the domain and add only applicable, still-unresolved template slots.

    Registry-generated requirements are missing decisions, never confirmed facts. A mention in
    the source that was not captured as a requirement becomes a review item instead of being
    incorrectly labelled missing.
    """
    domain_key = canonical_domain_key(candidate.project_type)
    candidate_data = candidate.model_dump(mode="json")
    domain_keys = [domain_key]
    verified_domain_candidates = []
    review_items: list[dict[str, str]] = []
    for domain_candidate in candidate.domain_candidates:
        candidate_domain_key = _recognized_domain_key(domain_candidate.domain_id)
        quotes = [
            item.quote.strip()
            for item in domain_candidate.supporting_evidence
            if item.quote.strip() and item.quote.strip() in source_text
        ]
        if candidate_domain_key is None:
            review_items.append({
                "title": domain_candidate.domain_id,
                "reason": "The proposed project domain is not in the reviewed registry; it was not activated.",
            })
            continue
        if not quotes:
            review_items.append({
                "title": domain_candidate.domain_id,
                "reason": "No exact source evidence supports this additional domain; it was not activated.",
            })
            continue
        domain_definition = next(
            item for item in DOMAIN_REGISTRY.domains if item.key == candidate_domain_key
        )
        if not any(
            _contains_phrase(quote, alias)
            for quote in quotes
            for alias in (domain_definition.label, *domain_definition.aliases)
        ):
            review_items.append({
                "title": domain_candidate.domain_id,
                "reason": "The evidence quote does not contain a reviewed signal for this domain; it remains a review suggestion.",
            })
            continue
        if candidate_domain_key not in domain_keys:
            domain_keys.append(candidate_domain_key)
        verified_domain_candidates.append(domain_candidate.model_dump(mode="json"))
    candidate_data["domain_candidates"] = verified_domain_candidates
    ordered_domain_keys = [domain_key, *sorted(set(domain_keys) - {domain_key})]
    domains = [
        next(item for item in DOMAIN_REGISTRY.domains if item.key == key)
        for key in ordered_domain_keys
    ]
    # Shared slot keys merge across domains; the primary domain's reviewed wording wins.
    applicable_slots = []
    seen_slot_keys = set()
    for domain in domains:
        for slot in domain.slots:
            if slot.key not in seen_slot_keys:
                applicable_slots.append(slot)
                seen_slot_keys.add(slot.key)
    verified_objective = (
        candidate.objective
        if candidate.objective.strip() and candidate.objective.strip() in source_text
        else ""
    )

    evidence_backed: list[dict] = []
    for item in candidate.requirements:
        if item.status.value == "missing":
            continue
        if any(evidence.quote.strip() and evidence.quote.strip() in source_text for evidence in item.evidence):
            disposition, _ = infer_disposition(item.title, source_text, item.disposition)
            if disposition not in {"excluded", "conflicting"}:
                evidence_backed.append(
                    {
                        "title": item.title,
                        "description": item.description,
                        "category": item.category,
                        "status": item.status.value,
                        "disposition": disposition,
                        "evidence": [{"quote": evidence.quote} for evidence in item.evidence],
                    }
                )

    capability_keys = capabilities_for_requirements(evidence_backed)
    generated_requirements: list[dict] = []
    generated_questions: list[dict] = []
    title_aliases: dict[str, str] = {}
    for source_item, output_item in zip(candidate.requirements, candidate_data["requirements"]):
        source_identity = requirement_identity(source_item.title)
        existing = (existing_requirement_details or {}).get(source_identity)
        if existing:
            output_item["category"] = existing["category"]
            title_aliases[_normalize(source_item.title)] = source_item.title
            continue
        matches = [slot for slot in applicable_slots if _candidate_mentions_slot(source_item, slot)]
        slot = matches[0] if len(matches) == 1 else None
        if slot:
            title_aliases[_normalize(source_item.title)] = slot.title
            output_item["title"] = slot.title
            output_item["category"] = slot.category
    for question in candidate_data["questions"]:
        question["related_titles"] = [
            title_aliases.get(_normalize(title), title)
            for title in question.get("related_titles", [])
        ]

    for slot in applicable_slots:
        if slot.requires_any_capability and not capability_keys.intersection(
            slot.requires_any_capability
        ):
            continue
        if any(_candidate_mentions_slot(item, slot) for item in candidate.requirements):
            continue
        if slot.key == "business_objective" and candidate.objective.strip():
            objective = candidate.objective.strip()
            if objective in source_text:
                generated_requirements.append(
                    {
                        "title": slot.title,
                        "description": objective,
                        "category": slot.category,
                        "status": "confirmed",
                        "importance": slot.importance,
                        "decision_owner": "client",
                        "evidence": [{"quote": objective}],
                        "uncertainty_reason": None,
                        "disposition": "included",
                    }
                )
            else:
                review_items.append(
                    {
                        "title": slot.title,
                        "reason": (
                            "The extracted project objective could not be matched to an exact "
                            "source quotation. Review it before treating it as confirmed."
                        ),
                    }
                )
            continue
        if _source_mentions_slot(source_text, slot):
            review_items.append(
                {
                    "title": slot.title,
                    "reason": (
                        "The source may contain information about this decision that was not "
                        "captured as a requirement. Review the original request."
                    ),
                }
            )
            continue

        generated_requirements.append(
            {
                "title": slot.title,
                "description": slot.description,
                "category": slot.category,
                "status": "missing",
                "importance": slot.importance,
                "decision_owner": "client",
                "evidence": [],
                "uncertainty_reason": "This applicable decision was not specified in the source.",
                "disposition": "included",
            }
        )
        generated_questions.append(
            {
                "text": slot.question,
                "why_it_matters": slot.why_it_matters,
                "priority": slot.importance,
                "related_titles": [slot.title],
            }
        )

    candidate_data["project_type"] = domain_key
    candidate_data["objective"] = verified_objective
    candidate_data["requirements"].extend(generated_requirements)
    candidate_data["questions"].extend(generated_questions)

    # Keep generated identities deterministic and tied to the registry slot's canonical title.
    # Requirement reconciliation preserves this identity when users later edit display text.
    normalized_candidate = AnalysisCandidate.model_validate(candidate_data)
    return RegistryAugmentation(
        candidate=normalized_candidate,
        domain_key=domain_key,
        domain_keys=tuple(ordered_domain_keys),
        capability_keys=tuple(sorted(capability_keys)),
        review_items=tuple(review_items),
    )

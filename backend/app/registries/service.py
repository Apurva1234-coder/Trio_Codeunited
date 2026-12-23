import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.engines import UNCERTAINTY_PATTERN, infer_disposition, requirement_identity
from app.registries.schemas import (
    CapabilityRegistry,
    ComponentRegistry,
    DomainRegistry,
    QuestionTemplateRegistry,
    RegistryBundle,
)
from app.schemas import AnalysisCandidate

DATA_DIR = Path(__file__).parent / "data"

# Commercial and project-wide context is useful when it is in scope, but adding
# these questions to every domain turns the first client questionnaire into a
# generic intake form. Source signals or explicit candidate decisions activate
# them instead. Budget and delivery timing are standard project constraints and
# are added for every project when the client has not already supplied them.
OPTIONAL_CONTEXT_SLOT_KEYS = {
    "scope_boundaries",
    "acceptance_criteria",
}


@dataclass(frozen=True)
class RegistryAugmentation:
    candidate: AnalysisCandidate
    domain_key: str
    domain_keys: tuple[str, ...]
    capability_keys: tuple[str, ...]
    review_items: tuple[dict[str, str], ...]
    domain_assessments: tuple[dict, ...] = ()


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
    for node in capabilities.complexity_nodes:
        if set(node.blocking_components) - component_keys:
            raise ValueError(f"Complexity {node.key} refers to an unknown component.")
    capability_keys = {item.key for item in capabilities.capabilities}
    domain_keys = {item.key for item in domains.domains}
    for domain in domains.domains:
        if set(domain.associated_capabilities) - capability_keys:
            raise ValueError(f"Domain {domain.key} refers to an unknown capability.")
        node_keys = {node.key for node in capabilities.complexity_nodes}
        if set(domain.hidden_complexity_refs) - node_keys:
            raise ValueError(f"Domain {domain.key} refers to an unknown complexity.")
    for component in components.components:
        if set(component.trigger_domains) - domain_keys:
            raise ValueError(f"Component {component.key} refers to an unknown domain.")
        if (set(component.trigger_capabilities) | set(component.inferred_from_all)) - capability_keys:
            raise ValueError(f"Component {component.key} refers to an unknown capability.")
        if (set(component.depends_on) | set(component.depends_on_when_present)) - component_keys:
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
    # Model labels often combine a business context with a product format,
    # such as "bakery website" or "research mobile app". Keep the recognized
    # format while leaving the unfamiliar business context project-specific.
    specific_domains = [
        domain for domain in DOMAIN_REGISTRY.domains if domain.key != DOMAIN_REGISTRY.fallback_domain
    ]
    specific_domains.sort(
        key=lambda domain: max(
            (len(_normalize(value)) for value in [domain.key, domain.label, *domain.aliases]),
            default=0,
        ),
        reverse=True,
    )
    for domain in specific_domains:
        phrases = [domain.key, domain.label, *domain.aliases]
        if any(_contains_phrase(normalized, _normalize(phrase)) for phrase in phrases):
            return domain.key
    return DOMAIN_REGISTRY.fallback_domain


def evidence_backed_domain_key(project_type: str, source_text: str) -> str:
    """Use a recognized product format only when the client actually named it."""
    key = canonical_domain_key(project_type)
    if key == DOMAIN_REGISTRY.fallback_domain:
        return key
    domain = next(item for item in DOMAIN_REGISTRY.domains if item.key == key)
    if not domain_evidence_matches(domain, source_text):
        return DOMAIN_REGISTRY.fallback_domain
    if infer_disposition(domain.label, source_text, "included")[0] == "excluded":
        return DOMAIN_REGISTRY.fallback_domain
    return key


def domain_evidence_matches(domain, text: str) -> bool:
    """Require evidence of the product format, with negation scoped to its clause."""
    if domain.key == "mobile_application":
        # Device compatibility and responsive web design do not establish a native app.
        pattern = re.compile(
            r"\b(?:(?:native\s+)?(?:mobile|ios|android)\s+(?:app(?:lication)?|client)"
            r"|native\s+app(?:lication)?|app(?:lication)?\s+for\s+(?:ios|android))\b",
            re.IGNORECASE,
        )
        return any(
            _affirmed_signal(clause, match.start(), match.end())
            for clause in re.split(r"(?<=[.!?;])\s+|\n+|\bbut\b", text)
            for match in pattern.finditer(clause)
        )
    return any(
        _affirmed_signal(clause, match.start(), match.end())
        for clause in re.split(r"(?<=[.!?;])\s+|\n+|\bbut\b", text)
        for signal in (domain.label, *domain.aliases, *domain.semantic_signals)
        if signal
        for match in re.finditer(r"(?<!\w)" + re.escape(signal) + r"(?!\w)", clause, re.IGNORECASE)
    )


def _affirmed_signal(clause: str, start: int, end: int) -> bool:
    prefix, suffix = clause[:start], clause[end:]
    negated_prefix = re.search(
        r"\b(?:no|without|exclude|excluding|not|don['’]t|do not)\s+"
        r"(?:(?:want|need|require|include|build|create|a|an|any|the|separate|native)\s+){0,5}$",
        prefix, re.IGNORECASE,
    )
    negated_suffix = re.match(r"\s+(?:is|are|will be|should be)\s+(?:not|excluded|out of scope)\b", suffix, re.IGNORECASE)
    return not (negated_prefix or negated_suffix)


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
    return set().union(*capability_matches(requirements).values()) if requirements else set()


def capability_matches(requirements: list[dict]) -> dict[str, set[str]]:
    """Resolve contextual matches once, retaining the originating requirement."""
    matches = {item.get("id", str(index)): capability_keys_for_requirement(item)
               for index, item in enumerate(requirements)}
    commerce = any(keys & {"checkout", "order_management"} for keys in matches.values())
    if commerce:
        for index, item in enumerate(requirements):
            key = item.get("id", str(index))
            if (item.get("status") == "confirmed" and item.get("applicability", "applicable") == "applicable"
                    and item.get("disposition") == "included" and matches[key] == set()
                    and re.search(r"\b(?:browse|browseable|browsing)\b", item.get("title", ""), re.IGNORECASE)):
                matches[key].add("catalogue")
    return matches


def capability_keys_for_requirement(
    requirement: dict, *, evidence_only: bool = False
) -> set[str]:
    """Resolve reviewed capability aliases supported by one eligible requirement."""
    from app.services.semantic_entities import entity_role

    if (
        requirement.get("status") != "confirmed"
        or requirement.get("applicability", "applicable") != "applicable"
        or requirement.get("disposition") in {"excluded", "uncertain", "conflicting"}
        or entity_role(requirement) != "functional_requirement"
    ):
        return set()
    # A quotation can span several independent claims. Match the atomic title
    # first so that every claim does not inherit every capability in the quote.
    text = "" if evidence_only else str(requirement.get("title", ""))
    if not evidence_only:
        title_matches = {
            capability.key for capability in CAPABILITY_REGISTRY.capabilities
            if any(_contains_phrase(text, alias) for alias in [capability.label, *capability.aliases])
        }
        if title_matches:
            return title_matches
        text = str(requirement.get("description", "")) or text
        if re.search(r"\b(?:book|reserve|schedule)\s+(?:[\w-]+\s+){0,3}(?:workshops?|sessions?|events?|classes?)\b",
                     str(requirement.get("title", "")), re.IGNORECASE):
            return {"session_booking"}
    evidence = requirement.get("evidence", [])
    if isinstance(evidence, list):
        text += " " + " ".join(
            str(item.get("quote", "")) for item in evidence if isinstance(item, dict)
        )
    return {
        capability.key
        for capability in CAPABILITY_REGISTRY.capabilities
        if any(_contains_phrase(text, alias) for alias in [capability.label, *capability.aliases])
    }


def _candidate_mentions_slot(candidate_item, slot) -> bool:
    # Match the semantic title, not incidental words in a description. For example,
    # "customers can book appointments" must not be mistaken for the Target users slot
    # just because the description contains the word "customers".
    title = candidate_item.title
    aliases = (slot.title, slot.key.replace("_", " "), *slot.aliases)
    return any(_contains_phrase(title, alias) for alias in aliases)


def _slot_for_candidate(candidate_item, domain):
    matches = [slot for slot in domain.slots if _candidate_mentions_slot(candidate_item, slot)]
    return matches[0] if len(matches) == 1 else None


def _source_mentions_slot(source_text: str, slot) -> bool:
    if slot.decision_value_aliases:
        return bool(_decision_value_evidence(source_text, slot)[0])
    return any(_contains_phrase(source_text, alias) for alias in (slot.title, *slot.aliases))


def _decision_value_evidence(source_text: str, slot) -> tuple[list[str], list[str], bool]:
    """Resolve only explicit values in source text for finite-value decisions.

    A product label such as "mobile app" cannot resolve the separate platform choice.
    The function returns canonical values, exact source sentences, and whether the
    source presents mutually exclusive values as an unresolved choice.
    """
    found: dict[str, str] = {}
    ambiguous_choice = False
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", source_text) if part.strip()]
    negative = re.compile(r"\b(?:not|no|without|never|excluding|exclude|avoid|do not|don t|doesn t|won t)\b")
    for sentence in sentences:
        normalized_sentence = f" {_normalize(sentence)} "
        sentence_values: set[str] = set()
        for value, aliases in slot.decision_value_aliases.items():
            for alias in aliases:
                normalized_alias = _normalize(alias)
                marker = f" {normalized_alias} "
                position = normalized_sentence.find(marker)
                if position < 0:
                    continue
                left = normalized_sentence.rfind(",", 0, position)
                right = normalized_sentence.find(",", position + len(marker))
                context_start = left + 1 if left >= 0 else 0
                context_end = right if right >= 0 else len(normalized_sentence)
                context = normalized_sentence[context_start:context_end]
                alias_is_explicitly_negative = bool(
                    re.match(r"^(?:no |without |do not |don t |doesn t |won t )", normalized_alias)
                )
                if not alias_is_explicitly_negative and negative.search(context):
                    continue
                # Store the smallest exact source phrase that supports the value. This
                # keeps evidence useful while retaining original casing and punctuation.
                original_alias = re.search(
                    r"\b" + r"\s+".join(re.escape(part) for part in alias.split()) + r"\b",
                    sentence,
                    re.IGNORECASE,
                )
                found[value] = original_alias.group(0) if original_alias else sentence
                sentence_values.add(value)
                break
        if len(sentence_values) > 1 and re.search(r"\bor\b", sentence, re.IGNORECASE):
            ambiguous_choice = True
    values = sorted(found)
    evidence = sorted(set(found.values()))
    return values, evidence, ambiguous_choice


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
    proposed_domain_key = canonical_domain_key(candidate.project_type)
    domain_key = evidence_backed_domain_key(candidate.project_type, source_text)
    if domain_key == DOMAIN_REGISTRY.fallback_domain and any(
        requirement_identity(slot.title) in (existing_requirement_details or {})
        for domain in DOMAIN_REGISTRY.domains
        if domain.key == proposed_domain_key
        for slot in domain.slots
    ):
        # A new message may answer a platform decision without repeating the
        # already established product format. Keep the prior format in context.
        domain_key = proposed_domain_key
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
        if not any(domain_evidence_matches(domain_definition, quote) for quote in quotes):
            review_items.append({
                "title": domain_candidate.domain_id,
                "reason": "The evidence quote does not contain a reviewed signal for this domain; it remains a review suggestion.",
            })
            continue
        if infer_disposition(domain_definition.label, source_text, "included")[0] in {
            "excluded", "conflicting"
        }:
            review_items.append({
                "title": domain_candidate.domain_id,
                "reason": "The source excludes or conflicts with this domain.",
            })
            continue
        if candidate_domain_key not in domain_keys:
            domain_keys.append(candidate_domain_key)
        verified_domain_candidates.append(domain_candidate.model_dump(mode="json"))
    # Explicit product signals in verified requirement evidence can recover a
    # domain omitted by the model. Shared capabilities alone never activate it.
    for item in candidate.requirements:
        if item.status.value != "confirmed" or item.disposition != "included":
            continue
        if infer_disposition(item.title, source_text, item.disposition)[0] != "included":
            continue
        quotes = [e.quote.strip() for e in item.evidence
                  if e.quote.strip() and e.quote.strip() in source_text]
        for domain in DOMAIN_REGISTRY.domains:
            if domain.key in domain_keys or domain.key == DOMAIN_REGISTRY.fallback_domain:
                continue
            if not any(domain_evidence_matches(domain, quote) for quote in quotes):
                continue
            if infer_disposition(domain.label, source_text, "included")[0] in {
                "excluded", "conflicting"
            }:
                continue
            domain_keys.append(domain.key)
    candidate_data["domain_candidates"] = verified_domain_candidates
    ordered_domain_keys = [domain_key, *sorted(set(domain_keys) - {domain_key})]
    domain_assessments = []
    for proposed in candidate.domain_candidates:
        recognized = _recognized_domain_key(proposed.domain_id)
        quotes = [
            item.quote.strip() for item in proposed.supporting_evidence
            if item.quote.strip() and item.quote.strip() in source_text
        ]
        definition = next((d for d in DOMAIN_REGISTRY.domains if d.key == recognized), None)
        has_signal = bool(definition and any(
            _contains_phrase(quote, signal) for quote in quotes
            for signal in (definition.label, *definition.aliases, *definition.semantic_signals)
        ))
        domain_assessments.append({
            "domain_id": recognized or proposed.domain_id,
            "status": "confirmed" if recognized in ordered_domain_keys and has_signal
            else "possible" if quotes and recognized else "unsupported",
            "evidence": quotes,
        })
    for key in ordered_domain_keys:
        if key == DOMAIN_REGISTRY.fallback_domain or any(
            item["domain_id"] == key and item["status"] == "confirmed"
            for item in domain_assessments
        ):
            continue
        domain = next(item for item in DOMAIN_REGISTRY.domains if item.key == key)
        signals = [
            signal for signal in domain.semantic_signals
            if _contains_phrase(source_text, signal)
        ]
        domain_assessments.append({
            "domain_id": key, "status": "confirmed", "matched_signals": signals,
        })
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
            if not any(
                _candidate_mentions_slot(source_item, slot)
                and slot.decision_value_aliases
                for slot in applicable_slots
            ):
                continue
        matches = [slot for slot in applicable_slots if _candidate_mentions_slot(source_item, slot)]
        slot = matches[0] if len(matches) == 1 else None
        if slot:
            title_aliases[_normalize(source_item.title)] = slot.title
            output_item["title"] = slot.title
            output_item["category"] = slot.category
            output_item["kind"] = slot.kind
            # Never trust a model-supplied canonical value. Finite-value decisions
            # are resolved only from an explicit value found in the original source.
            output_item["canonical_value"] = None
            if slot.decision_value_aliases:
                values, quotes, ambiguous_choice = _decision_value_evidence(source_text, slot)
                disposition, uncertainty = infer_disposition(
                    source_item.title, source_text, source_item.disposition
                )
                if disposition in {"excluded", "conflicting"}:
                    output_item["status"] = "confirmed" if disposition == "excluded" else "unclear"
                    output_item["disposition"] = disposition
                    output_item["uncertainty_reason"] = uncertainty
                    output_item["evidence"] = [
                        {"quote": quote, "source_id": evidence.source_id}
                        for evidence in source_item.evidence
                        if (quote := evidence.quote.strip()) and quote in source_text
                    ]
                elif values and not ambiguous_choice:
                    output_item["status"] = "confirmed"
                    output_item["canonical_value"] = values[0] if len(values) == 1 else values
                    output_item["disposition"] = "included"
                    output_item["uncertainty_reason"] = None
                    output_item["evidence"] = [
                        {"quote": quote, "source_id": source_item.evidence[0].source_id if source_item.evidence else None}
                        for quote in quotes
                    ]
                else:
                    output_item["status"] = "unclear" if ambiguous_choice or disposition == "uncertain" else "missing"
                    output_item["canonical_value"] = None
                    output_item["disposition"] = "uncertain" if output_item["status"] == "unclear" else "included"
                    output_item["uncertainty_reason"] = (
                        "The source mentions more than one possible value without choosing one."
                        if ambiguous_choice
                        else uncertainty or "The product type is known, but this specific decision is not resolved."
                    )
                    output_item["evidence"] = (
                        [{"quote": quote} for quote in quotes]
                        if output_item["status"] == "unclear"
                        else []
                    )
    for question in candidate_data["questions"]:
        question["related_titles"] = [
            title_aliases.get(_normalize(title), title)
            for title in question.get("related_titles", [])
        ]
    for capability in candidate_data["capabilities"]:
        capability["supporting_requirement_titles"] = [
            title_aliases.get(_normalize(title), title)
            for title in capability.get("supporting_requirement_titles", [])
        ]

    for slot in applicable_slots:
        if not slot.decision_value_aliases:
            continue
        matched_items = [
            (source_item, output_item)
            for source_item, output_item in zip(candidate.requirements, candidate_data["requirements"])
            if _candidate_mentions_slot(source_item, slot)
        ]
        if len(matched_items) != 1 or matched_items[0][1]["status"] not in {"missing", "unclear"}:
            continue
        if any(
            any(requirement_identity(title) == requirement_identity(slot.title)
                for title in question.get("related_titles", []))
            for question in candidate_data["questions"]
        ):
            continue
        generated_questions.append(
            {
                "text": slot.question,
                "why_it_matters": slot.why_it_matters,
                "priority": slot.importance,
                "related_titles": [slot.title],
            }
        )

    for slot in applicable_slots:
        if slot.requires_any_capability and not capability_keys.intersection(
            slot.requires_any_capability
        ):
            continue
        if any(_candidate_mentions_slot(item, slot) for item in candidate.requirements):
            continue
        if slot.key in OPTIONAL_CONTEXT_SLOT_KEYS and not _source_mentions_slot(source_text, slot):
            continue
        if slot.key == "business_objective" and (
            candidate.goals
            or candidate.workflows
            or candidate.requirements
        ):
            continue
        if slot.key == "target_users" and (
            candidate.goals or candidate.workflows or candidate.requirements
        ):
            continue
        if slot.key == "business_objective" and candidate.objective.strip():
            objective = candidate.objective.strip()
            if objective in source_text:
                generated_requirements.append(
                    {
                        "title": slot.title,
                        "description": objective,
                        "category": slot.category,
                        "kind": slot.kind,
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
        if slot.decision_value_aliases:
            values, quotes, ambiguous_choice = _decision_value_evidence(source_text, slot)
            if values:
                generated_requirements.append(
                    {
                        "title": slot.title,
                        "description": slot.description,
                        "category": slot.category,
                        "kind": slot.kind,
                        "status": "unclear" if ambiguous_choice else "confirmed",
                        "importance": slot.importance,
                        "decision_owner": "client",
                        "canonical_value": None if ambiguous_choice else values[0] if len(values) == 1 else values,
                        "evidence": [{"quote": quote} for quote in quotes],
                        "uncertainty_reason": (
                            "The source mentions more than one possible value without choosing one."
                            if ambiguous_choice else None
                        ),
                        "disposition": "uncertain" if ambiguous_choice else "included",
                    }
                )
                generated_questions.extend(
                    [{
                        "text": slot.question,
                        "why_it_matters": slot.why_it_matters,
                        "priority": slot.importance,
                        "related_titles": [slot.title],
                    }]
                    if ambiguous_choice else []
                )
                continue

        uncertain_quote = next((
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text)
            if UNCERTAINTY_PATTERN.search(sentence)
            and _source_mentions_slot(sentence, slot)
        ), None) if slot.kind == "decision" else None
        if uncertain_quote:
            generated_requirements.append({
                "title": slot.title, "description": slot.description,
                "category": slot.category, "kind": slot.kind, "status": "unclear",
                "importance": slot.importance, "decision_owner": "client",
                "evidence": [{"quote": uncertain_quote}],
                "uncertainty_reason": "The client explicitly expressed uncertainty about this decision.",
                "disposition": "uncertain",
            })
            generated_questions.append({
                "text": slot.question, "why_it_matters": slot.why_it_matters,
                "priority": slot.importance, "related_titles": [slot.title],
            })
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
                "kind": slot.kind,
                "status": "missing",
                "importance": slot.importance,
                "decision_owner": "client",
                "evidence": [],
                "canonical_value": None,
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
        domain_assessments=tuple(domain_assessments),
    )

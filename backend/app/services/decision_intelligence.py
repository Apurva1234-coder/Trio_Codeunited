"""Evidence-constrained coverage recovery and batched decision matching."""
import logging
import re
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, Field

from app.ai.provider import ProviderFailure, ProviderNotConfigured, generate_intelligence_json
from app.schemas import RequirementCandidate

logger = logging.getLogger("briefready")

class CoverageResult(BaseModel):
    requirements: list[RequirementCandidate] = Field(default_factory=list)


class DecisionMatch(BaseModel):
    candidate_index: int
    requirement_id: str
    relation: str
    previous_quote: str
    incoming_quote: str
    reason: str


class MatchResult(BaseModel):
    matches: list[DecisionMatch] = Field(default_factory=list)


class DecisionMatches(dict):
    """Comparison results with an explicit incomplete-provider indicator."""
    incomplete = False


COVERAGE_INSTRUCTION = """Audit the supplied source against the already extracted requirements.
Return every explicit requirement, constraint, exclusion, policy and technical choice
that is missing or only partly represented. Split compound statements into independent
decisions where appropriate. Preserve qualifiers, values, units and scope. Quote exact
contiguous source text for each item. Use confirmed only for explicit client decisions;
never infer a choice from examples or suggest new features. Return an empty list if
coverage is complete. Do not generate questions or architecture."""


def source_sections(text, size=6000):
    """Keep exact source substrings and prefer paragraph boundaries."""
    while len(text) > size:
        cut = text.rfind("\n", size // 2, size)
        if cut < 0:
            cut = text.rfind(" ", size // 2, size)
        if cut < 0:
            cut = size
        yield text[:cut]
        text = text[cut:]
    if text.strip():
        yield text


async def recover_coverage(text, existing):
    recovered = []
    for section in source_sections(text):
        relevant = []
        for item in existing:
            quotes = [q for q in item.get("quotes", []) if q and q in section]
            if quotes:
                relevant.append({"title": item["title"], "description": item.get("description", ""),
                                 "quotes": quotes})
        result = await generate_intelligence_json(COVERAGE_INSTRUCTION,
            {"source": section, "existing_requirements": relevant}, CoverageResult)
        for item in result.requirements:
            # Never accept model-generated evidence or a missing decision as a recovered fact.
            quotes = [e for e in item.evidence if e.quote.strip() and e.quote.strip() in text]
            if quotes:
                recovered.append(item.model_copy(update={"evidence": quotes, "parent_goal_key": None}))
    return recovered


def candidate_coverage(candidate):
    return [{"title": r.title, "description": r.description,
             "quotes": [e.quote for e in r.evidence]} for r in candidate.requirements]


MATCH_INSTRUCTION = """Compare incoming evidence-backed requirements with existing project decisions.
Identify the same underlying decision and scope even when titles and wording differ.
Return matches only for the same decision, with the existing requirement_id and incoming
candidate_index. Relations are conflict, duplicate, addition, or unclear. A conflict
requires incompatible explicit statements, including exclusive choices, policy polarity,
limits, roles, technologies or scope. Compatible additions are not conflicts. Respect
negation, conditions, units, and time scope. Do not infer exclusivity from an example
or a missing value. For each match copy the shortest exact clause supporting the
same decision from the supplied existing and incoming quotes. A quote may contain
several decisions. Match only the relevant clause, never a neighboring decision.
Return conflict only when both clauses make incompatible choices about that same
decision. Questions, generic decision descriptions, unspecified values and no
preference are not contradictory choices. Explain the specific incompatibility.
Omit unrelated candidates. Never use unclear or missing answers as established facts."""


async def match_decisions(rows, candidates):
    """Batch semantic interpretation; accept only IDs and quotations supplied to the model."""
    from app.services.decision_review import active_evidence
    def usable(status, disposition, evidence):
        if status == "missing":
            return False
        quotes = [e["quote"] for e in evidence if e.get("verified") and e.get("quote", "").strip()]
        if disposition in {"included", "excluded"}:
            return bool(quotes)
        # An uncertain classification may still quote an explicit decision.
        # The semantic comparison must establish the actual contradiction.
        return status == "unclear" and any(
            re.search(r"\b(?:must|shall|will|only|prohibit(?:ed)?|required|cannot|never)\b", q, re.IGNORECASE)
            and not re.search(r"\b(?:not decided|not specified|unsure|undecided|no preference)\b|\?", q, re.IGNORECASE)
            for q in quotes)

    old = [{"id": r.id, "identity": r.identity_key, "title": r.title, "description": r.description,
            "category": r.category, "status": r.status, "value": r.canonical_value,
            "quotes": [e["quote"] for e in active_evidence(r)][:3]}
           for r in rows if usable(r.status, r.disposition, active_evidence(r))
           or any(c.resolution_status == "open" and (c.review_details or {}).get("previous_status") == "confirmed"
                  for c in r.conflicts)]
    old = [r for r in old if r["quotes"]]
    incoming = [(i, c) for i, c in enumerate(candidates)
                if usable(c["status"], c.get("disposition"), c.get("evidence", []))]
    def tokens(text):
        return set(re.findall(r"[a-z0-9]{3,}", text.casefold())) - {
            "the", "and", "for", "with", "should", "must", "will", "this", "from"}
    index = {r["id"]: tokens(" ".join([r["title"], r["description"] or "", *r["quotes"]]))
             for r in old}
    found = {}
    incomplete = False
    # Partition the entire existing set. Retrieval orders batches but never
    # excludes a decision solely because it fell outside a lexical shortlist.
    for start in range(0, len(incoming), 12):
        batch = incoming[start:start + 12]
        queries = [tokens(" ".join([c["title"], c["description"], *[e["quote"] for e in c["evidence"]]]))
                   for _, c in batch]
        identities = {c["identity_key"] for _, c in batch}
        categories = {c["category"] for _, c in batch}
        ranked = sorted(old, key=lambda r: (
            r["identity"] in identities,
            r["category"] in categories,
            max((len(q & index[r["id"]]) / max(1, len(q | index[r["id"]])) for q in queries), default=0)
        ), reverse=True)
        payload = [{"index": i, "title": c["title"], "description": c["description"],
                    "category": c["category"], "value": c.get("canonical_value"),
                    "quotes": [e["quote"] for e in c["evidence"]]} for i, c in batch]
        by_index = dict(batch)
        for offset in range(0, len(ranked), 64):
            subset = ranked[offset:offset + 64]
            by_id = {r["id"]: r for r in subset}
            try:
                result = await generate_intelligence_json(MATCH_INSTRUCTION,
                    {"existing": subset, "incoming": payload}, MatchResult)
            except (ProviderFailure, ProviderNotConfigured) as exc:
                incomplete = True
                logger.warning("Decision comparison batch failed offset=%s count=%s error=%s",
                               offset, len(subset), type(exc).__name__)
                continue
            for match in result.matches:
                prior = by_id.get(match.requirement_id)
                current = by_index.get(match.candidate_index)
                reason = None
                if not prior or not current:
                    reason = "unknown_id_or_index"
                elif match.relation not in {"conflict", "duplicate", "addition", "unclear"}:
                    reason = "invalid_relation"
                elif not match.previous_quote.strip() or not any(match.previous_quote in q for q in prior["quotes"]):
                    reason = "previous_quote_not_verified"
                elif not match.incoming_quote.strip() or not any(match.incoming_quote in e["quote"] for e in current["evidence"]):
                    reason = "incoming_quote_not_verified"
                if reason:
                    logger.warning("Rejected semantic match index=%s requirement=%s reason=%s",
                                   match.candidate_index, match.requirement_id, reason)
                    continue
                found.setdefault(match.candidate_index, {})[match.requirement_id] = match
    result = DecisionMatches({i: list(matches.values()) for i, matches in found.items()})
    result.incomplete = incomplete
    return result


UNITS = {
    "km": ("distance", "1000"), "kilometer": ("distance", "1000"), "kilometre": ("distance", "1000"),
    "m": ("distance", "1"), "meter": ("distance", "1"), "metre": ("distance", "1"),
    "day": ("duration", "86400"), "week": ("duration", "604800"), "hour": ("duration", "3600"),
    "%": ("percent", "1"), "percent": ("percent", "1"),
    "inr": ("INR", "1"), "₹": ("INR", "1"), "usd": ("USD", "1"), "$": ("USD", "1"),
}
NUMBER_WORDS = dict(zip(["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"], range(1, 11)))


def quantities(text):
    units = r"km|kilomet(?:er|re)s?|meters?|metres?|m|days?|weeks?|hours?|percent|%|inr|usd|₹|\$"
    number = r"\d[\d,]*(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten"
    pattern = rf"(?P<n>{number})\s*[- ]?\s*(?P<u>{units})(?!\w)|(?P<currency>₹|\$|inr|usd)\s*(?P<amount>{number})"
    values = {}
    for m in re.finditer(pattern, text.casefold()):
        n = m.group("n") or m.group("amount")
        u = m.group("u") or m.group("currency")
        u = u.rstrip("s") if u not in {"$", "%"} else u
        if u not in UNITS:
            continue
        dimension, factor = UNITS[u]
        try:
            value = Decimal(str(NUMBER_WORDS.get(n, n.replace(",", "")))) * Decimal(factor)
        except InvalidOperation:
            continue
        values.setdefault(dimension, set()).add(value)
    return values


def numeric_difference(previous, incoming):
    a, b = quantities(previous), quantities(incoming)
    for unit in a.keys() & b.keys():
        if len(a[unit]) == len(b[unit]) == 1 and a[unit] != b[unit]:
            return unit
    return None

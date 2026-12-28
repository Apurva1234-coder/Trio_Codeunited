"""Evidence-constrained coverage recovery and batched decision matching."""
import re
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, Field
from app.ai.provider import generate_intelligence_json
from app.schemas import RequirementCandidate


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
        if len(section.strip()) < 30:
            continue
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
or a missing value. For each match copy an exact previous_quote from the supplied
existing quotes and incoming_quote from incoming quotes. Explain the relationship.
Omit unrelated candidates. Never use unclear or missing answers as established facts."""


async def match_decisions(rows, candidates):
    """Batch semantic interpretation; accept only IDs and quotations supplied to the model."""
    old = [{"id": r.id, "identity": r.identity_key, "title": r.title, "description": r.description,
            "status": r.status, "value": r.canonical_value,
            "quotes": [e["quote"] for e in (r.evidence or [])
                       if e.get("verified") and e.get("quote")][:3]}
           for r in rows if (r.status == "confirmed" and r.disposition not in {"uncertain", "conflicting"})
           or any(c.resolution_status == "open" and (c.review_details or {}).get("previous_status") == "confirmed"
                  for c in r.conflicts)]
    old = [r for r in old if r["quotes"]]
    incoming = [(i, c) for i, c in enumerate(candidates)
                if c["status"] == "confirmed" and c.get("evidence")]
    # Retrieve a bounded set of plausible decisions before asking the model.
    # Titles, descriptions and evidence all contribute to retrieval.
    def tokens(text):
        return set(re.findall(r"[a-z0-9]{3,}", text.casefold())) - {
            "the", "and", "for", "with", "should", "must", "will", "this", "from"}
    index = {r["id"]: tokens(" ".join([r["title"], r["description"] or "", *r["quotes"]]))
             for r in old}
    allowed = {}
    for i, c in incoming:
        query = tokens(" ".join([c["title"], c["description"], *[e["quote"] for e in c["evidence"]]]))
        ranked = sorted(old, key=lambda r: (
            r["identity"] == c.get("identity_key"),
            len(query & index[r["id"]]) / max(1, len(query | index[r["id"]])),
            r["id"]), reverse=True)
        allowed[i] = {r["id"] for r in ranked[:24]}
    found = {}
    for start in range(0, len(incoming), 30):
        batch = incoming[start:start + 30]
        selected_ids = set().union(*(allowed[i] for i, _ in batch))
        selected = [r for r in old if r["id"] in selected_ids]
        for offset in range(0, len(selected), 80):
            subset = selected[offset:offset + 80]
            by_id = {r["id"]: r for r in subset}
            by_index = {i: c for i, c in batch}
            payload = [{"index": i, "title": c["title"], "description": c["description"],
                        "value": c.get("canonical_value"),
                        "quotes": [e["quote"] for e in c["evidence"]]} for i, c in batch]
            result = await generate_intelligence_json(MATCH_INSTRUCTION,
                {"existing": subset, "incoming": payload}, MatchResult)
            for match in result.matches:
                prior = by_id.get(match.requirement_id)
                current = by_index.get(match.candidate_index)
                if match.requirement_id not in allowed.get(match.candidate_index, set()):
                    continue
                if not prior or not current or match.relation not in {"conflict", "duplicate", "addition", "unclear"}:
                    continue
                if not match.previous_quote.strip() or match.previous_quote not in prior["quotes"]:
                    continue
                if match.incoming_quote not in [e["quote"] for e in current["evidence"]]:
                    continue
                found.setdefault(match.candidate_index, {})[match.requirement_id] = match
    return {i: list(matches.values()) for i, matches in found.items()}


UNITS = {
    "km": ("distance", "1000"), "kilometer": ("distance", "1000"), "kilometre": ("distance", "1000"),
    "m": ("distance", "1"), "meter": ("distance", "1"), "metre": ("distance", "1"),
    "day": ("duration", "86400"), "week": ("duration", "604800"), "hour": ("duration", "3600"),
    "%": ("percent", "1"), "percent": ("percent", "1"),
    "inr": ("INR", "1"), "₹": ("INR", "1"), "usd": ("USD", "1"), "$": ("USD", "1"),
}
NUMBER_WORDS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))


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

import re
from hashlib import sha256

from app.schemas import AnalysisCandidate, EvidenceRead, QuestionRead, RequirementRead

HARNESS_VERSION = "0.1.0"
SCHEMA_VERSION = "0.1.0"


def make_cache_key(project_id: str, source_hash: str, model_id: str) -> str:
    raw = f"{project_id}:{source_hash}:initial_extraction:{model_id}:{HARNESS_VERSION}:{SCHEMA_VERSION}"
    return sha256(raw.encode()).hexdigest()


def verified_deliverables(candidate: AnalysisCandidate, source_text: str) -> list[str]:
    verified: list[str] = []
    seen: set[str] = set()
    for item in candidate.deliverables:
        title = item.title.strip()
        if not title or title.casefold() in seen:
            continue
        if any(
            evidence.quote.strip() in source_text
            for evidence in item.evidence
            if evidence.quote.strip()
        ):
            verified.append(title)
            seen.add(title.casefold())
    return verified


def verified_requirements(
    candidate: AnalysisCandidate, source_id: str, source_text: str
) -> list[dict]:
    normalized: dict[str, dict] = {}
    for item in candidate.requirements:
        key = re.sub(r"\W+", " ", item.title.casefold()).strip()
        if not key:
            continue
        status = item.status.value
        evidence = []
        if status != "missing":
            for citation in item.evidence:
                quote = citation.quote.strip()
                offset = source_text.find(quote) if quote else -1
                if offset >= 0:
                    evidence.append(
                        {
                            "source_id": source_id,
                            "quote": quote,
                            "start_offset": offset,
                            "end_offset": offset + len(quote),
                            "verified": True,
                        }
                    )
            if not evidence:
                status = "missing"
        if status == "missing":
            evidence = []
        row = {
            "title": item.title.strip(),
            "description": item.description.strip(),
            "category": item.category.strip().lower() or "general",
            "status": status,
            "importance": item.importance
            if item.importance in {"low", "medium", "high", "critical"}
            else "medium",
            "decision_owner": item.decision_owner
            if item.decision_owner in {"client", "developer", "shared"}
            else "client",
            "evidence": evidence,
            "uncertainty_reason": item.uncertainty_reason
            or (
                "No exact supporting quotation was verified; this is treated as an unanswered decision."
                if status == "missing"
                else None
            ),
            "origin": "ai",
        }
        if key in normalized:
            old = normalized[key]
            old["evidence"] = list({e["quote"]: e for e in old["evidence"] + evidence}.values())
            if status == "confirmed" and old["status"] == "missing":
                old.update(row)
        else:
            normalized[key] = row
    order = {"confirmed": 0, "unclear": 1, "missing": 2}
    return sorted(normalized.values(), key=lambda x: (order[x["status"]], x["title"].casefold()))


def build_questions(candidate: AnalysisCandidate, requirements: list[dict]) -> list[dict]:
    unresolved = {
        r["title"].casefold(): r for r in requirements if r["status"] in {"unclear", "missing"}
    }
    questions: list[dict] = []
    seen: set[str] = set()
    for item in candidate.questions:
        related = [
            unresolved[t.casefold()] for t in item.related_titles if t.casefold() in unresolved
        ]
        if not related:
            continue
        normalized = re.sub(r"\W+", " ", item.text.casefold()).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        priority = (
            item.priority if item.priority in {"low", "medium", "high", "critical"} else "medium"
        )
        questions.append(
            {
                "id": None,
                "text": item.text.strip(),
                "why_it_matters": item.why_it_matters.strip(),
                "priority": priority,
                "related_requirement_ids": [],
                "related_titles": [r["title"] for r in related],
            }
        )
    for requirement in requirements:
        if requirement["status"] not in {"unclear", "missing"}:
            continue
        if any(requirement["title"] in q["related_titles"] for q in questions):
            continue
        text = f"What should be included in {requirement['title'].lower()}?"
        questions.append(
            {
                "id": None,
                "text": text,
                "why_it_matters": "This decision is still unresolved in the project request.",
                "priority": requirement["importance"]
                if requirement["importance"] != "low"
                else "medium",
                "related_requirement_ids": [],
                "related_titles": [requirement["title"]],
            }
        )
    return questions


def requirement_read(row) -> RequirementRead:
    return RequirementRead(
        id=row.id,
        title=row.title,
        description=row.description,
        category=row.category,
        status=row.status,
        importance=row.importance,
        decision_owner=row.decision_owner,
        evidence=[EvidenceRead.model_validate(e) for e in row.evidence],
        uncertainty_reason=row.uncertainty_reason,
        origin=row.origin,
    )


def question_read(question: dict, requirements: list) -> QuestionRead:
    related_titles = {t.casefold() for t in question.get("related_titles", [])}
    existing_ids = {r.id for r in requirements}
    related_ids = [
        requirement_id
        for requirement_id in question.get("related_requirement_ids", [])
        if requirement_id in existing_ids
    ]
    if not related_ids:
        related_ids = [r.id for r in requirements if r.title.casefold() in related_titles]
    return QuestionRead(
        id=question.get("id") or sha256(question["text"].encode()).hexdigest()[:16],
        text=question["text"],
        why_it_matters=question.get("why_it_matters", ""),
        priority=question.get("priority", "medium"),
        related_requirement_ids=related_ids,
    )

"""Interpret written answers against explicitly identified decisions."""
import logging
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.provider import ProviderFailure, generate_intelligence_json
from app.ai.prompts import PROMPT_DIR
from app.schemas import QuestionCandidate, RequirementCandidate

logger = logging.getLogger(__name__)


class AnswerDecision(BaseModel):
    question_id: str
    requirement_id: str
    status: Literal["resolved", "partial", "unclear", "invalid", "ambiguous", "conflicting"]
    answer_quote: str = Field(max_length=1000)
    description: str = Field(max_length=2000)
    canonical_value: str | list[str] | int | float | bool | None = None
    remaining_unknown: str = Field(default="", max_length=1000)
    follow_up_question: str = Field(default="", max_length=500)


class AnswerAnalysis(BaseModel):
    decisions: list[AnswerDecision] = Field(default_factory=list, max_length=128)
    new_requirements: list[RequirementCandidate] = Field(default_factory=list, max_length=64)
    new_questions: list[QuestionCandidate] = Field(default_factory=list, max_length=64)


async def interpret_answers(targets: list[dict], preferred_language: str = "en") -> AnswerAnalysis:
    from app.translation.languages import normalize_language_code
    preferred_language = normalize_language_code(preferred_language)
    instruction = (PROMPT_DIR / "tasks/answer_reconciliation.md").read_text(encoding="utf-8")
    instruction += (
        "\nThe client selected language code " + preferred_language + ". Interpret answers in that "
        "language, including mixed-language answers. Keep canonical decision descriptions and "
        "question intent in English for internal identity matching. Client-facing wording will "
        "be generated separately in the selected language. Preserve exact original evidence quotes."
    )
    combined = AnswerAnalysis()
    for start in range(0, len(targets), 12):
        batch = targets[start:start + 12]
        expected = {(t["question_id"], t["requirement_id"]): t["answer"] for t in batch}
        for attempt in range(2):
            result = await generate_intelligence_json(
                instruction + ("\nReturn exactly one decision per supplied ID pair with an exact quote."
                               if attempt else ""),
                {"targets": batch, "preferred_language": preferred_language}, AnswerAnalysis,
            )
            seen = set()
            problems = []
            for decision in result.decisions:
                key = (decision.question_id, decision.requirement_id)
                if key not in expected or key in seen:
                    problems.append("decision_id_mismatch")
                    continue
                seen.add(key)
                quote = decision.answer_quote.strip()
                if not quote or quote not in expected[key]:
                    problems.append("evidence_quote_failure")
                if decision.status == "resolved" and not decision.description.strip():
                    # Only recover from verified evidence for an explicitly resolved decision.
                    if quote and quote in expected[key]:
                        decision.description = quote
                        logger.info("Written answer recovery reason=missing_description")
            if seen != set(expected):
                problems.append("missing_decision")
            if not problems:
                combined.decisions.extend(result.decisions)
                combined.new_requirements.extend(result.new_requirements)
                combined.new_questions.extend(result.new_questions)
                break
            logger.warning("Written answer contract rejected reasons=%s attempt=%d",
                           sorted(set(problems)), attempt + 1)
        else:
            raise ProviderFailure("Written answer response failed identity or evidence validation.",
                                  category="invalid_response")
    return combined

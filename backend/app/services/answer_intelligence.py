"""Interpret written answers against explicitly identified decisions."""
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.provider import generate_intelligence_json
from app.ai.prompts import PROMPT_DIR
from app.schemas import QuestionCandidate, RequirementCandidate


class AnswerDecision(BaseModel):
    question_id: str
    requirement_id: str
    status: Literal["resolved", "partial", "unclear", "invalid", "ambiguous", "conflicting"]
    answer_quote: str = Field(default="", max_length=1000)
    description: str = Field(default="", max_length=2000)
    canonical_value: str | list[str] | int | float | bool | None = None
    remaining_unknown: str = Field(default="", max_length=1000)
    follow_up_question: str = Field(default="", max_length=500)


class AnswerAnalysis(BaseModel):
    decisions: list[AnswerDecision] = Field(default_factory=list, max_length=128)
    new_requirements: list[RequirementCandidate] = Field(default_factory=list, max_length=64)
    new_questions: list[QuestionCandidate] = Field(default_factory=list, max_length=64)


async def interpret_answers(targets: list[dict]) -> AnswerAnalysis:
    return await generate_intelligence_json(
        (PROMPT_DIR / "tasks/answer_reconciliation.md").read_text(encoding="utf-8"),
        {"targets": targets}, AnswerAnalysis,
    )

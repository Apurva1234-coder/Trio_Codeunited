import asyncio
from functools import wraps
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.ai.provider import ProviderFailure
from app.main import _interpret_written_questionnaire_answers
from app.models import ClarificationQuestion, Requirement
from app.schemas import QuestionnaireAnswerInput
from app.services.answer_intelligence import AnswerAnalysis, AnswerDecision, interpret_answers
from app.services.public_questionnaire import _requirement_answer


def run_async(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        return asyncio.run(fn(*args, **kwargs))
    return wrapped


@pytest.mark.parametrize(("title", "answer"), [
    ("Budget", "Budget: ₹40,000–₹50,000"),
    ("Deadline", "Deadline: 31 January 2027"),
    ("Delivery", "COD only in Pune, maximum ₹5,000"),
    ("Content", "Client will provide all website text and photos"),
    ("Design", "Modern design with black, white and beige colours"),
])
@run_async
async def test_resolved_written_answer_with_empty_description(monkeypatch, title, answer):
    row = Requirement(id="r", title=title, description=title, status="missing",
                      applicability="applicable", disposition="included", decision_owner="client")
    question = ClarificationQuestion(id="q", text=f"What is the {title}?", options=[],
                                     related_requirement_ids=["r"], question_type="short_text")
    db = SimpleNamespace(scalars=lambda _: SimpleNamespace(all=lambda: [row]))

    async def interpret(targets):
        return AnswerAnalysis(decisions=[AnswerDecision(
            question_id="q", requirement_id="r", status="resolved",
            answer_quote=answer, description="",
        )])

    monkeypatch.setattr("app.services.answer_intelligence.interpret_answers", interpret)
    _, result = await _interpret_written_questionnaire_answers(
        db, "p", [QuestionnaireAnswerInput(question_id="q", value=answer)], {"q": question}, {}
    )
    decision = result["q"]["r"]
    assert decision["status"] == "confirmed"
    assert decision["description"] == answer
    assert decision["evidence_quote"] == answer
    assert decision["validation_status"] == "valid"


@run_async
async def test_contract_retries_bad_identity_and_quote(monkeypatch):
    calls = []
    async def generate(instruction, payload, schema):
        calls.append(1)
        return AnswerAnalysis(decisions=[AnswerDecision(
            question_id="wrong" if len(calls) == 1 else "q", requirement_id="r",
            status="resolved", answer_quote="31 January", description="Deadline is 31 January.",
        )])
    monkeypatch.setattr("app.services.answer_intelligence.generate_intelligence_json", generate)
    result = await interpret_answers([{"question_id": "q", "requirement_id": "r",
                                       "answer": "31 January"}])
    assert len(calls) == 2
    assert result.decisions[0].question_id == "q"


@run_async
async def test_unverifiable_evidence_requires_retry(monkeypatch):
    async def generate(instruction, payload, schema):
        return AnswerAnalysis(decisions=[AnswerDecision(
            question_id="q", requirement_id="r", status="resolved",
            answer_quote="invented", description="Invented decision",
        )])
    monkeypatch.setattr("app.services.answer_intelligence.generate_intelligence_json", generate)
    with pytest.raises(ProviderFailure, match="identity or evidence"):
        await interpret_answers([{"question_id": "q", "requirement_id": "r", "answer": "Cash"}])


@run_async
async def test_provider_failure_does_not_mark_answer_incomplete(monkeypatch):
    row = Requirement(id="r", title="Budget", description="Budget", status="missing",
                      applicability="applicable", disposition="included", decision_owner="client")
    question = ClarificationQuestion(id="q", text="What is the budget?", options=[],
                                     related_requirement_ids=["r"], question_type="short_text")
    db = SimpleNamespace(scalars=lambda _: SimpleNamespace(all=lambda: [row]))
    async def unavailable(targets):
        raise ProviderFailure("timeout", category="timeout")
    monkeypatch.setattr("app.services.answer_intelligence.interpret_answers", unavailable)
    with pytest.raises(HTTPException) as error:
        await _interpret_written_questionnaire_answers(
            db, "p", [QuestionnaireAnswerInput(question_id="q", value="50000")], {"q": question}, {}
        )
    assert error.value.status_code == 503
    assert row.status == "missing"


@pytest.mark.parametrize(("status", "expected"), [
    ("partial", "incomplete"), ("ambiguous", "ambiguous"),
    ("invalid", "invalid"), ("conflicting", "conflicting"),
])
@run_async
async def test_nonresolved_written_answers_remain_open(monkeypatch, status, expected):
    row = Requirement(id="r", title="Delivery", description="Delivery", status="missing",
                      applicability="applicable", disposition="included", decision_owner="client")
    question = ClarificationQuestion(id="q", text="How should delivery work?", options=[],
                                     related_requirement_ids=["r"], question_type="short_text")
    db = SimpleNamespace(scalars=lambda _: SimpleNamespace(all=lambda: [row]))
    async def interpret(targets):
        return AnswerAnalysis(decisions=[AnswerDecision(question_id="q", requirement_id="r",
            status=status, answer_quote="Maybe later", description="Maybe later",
            remaining_unknown="Delivery method", follow_up_question="Which delivery method?")])
    monkeypatch.setattr("app.services.answer_intelligence.interpret_answers", interpret)
    _, result = await _interpret_written_questionnaire_answers(
        db, "p", [QuestionnaireAnswerInput(question_id="q", value="Maybe later")], {"q": question}, {}
    )
    assert result["q"]["r"]["status"] == "unclear"
    assert result["q"]["r"]["validation_status"] == expected


def test_partial_status_survives_requirement_mapping():
    row = Requirement(title="Delivery", identity_key="delivery", kind="decision")
    question = ClarificationQuestion(text="How should delivery work?", options=[],
                                     question_type="short_text")
    answer = QuestionnaireAnswerInput(question_id="q", value="Delivery in Pune")
    result = _requirement_answer(row, question, answer, "Delivery in Pune", {
        "status": "unclear", "validation_status": "incomplete",
        "uncertainty_reason": "Maximum order amount is missing.",
    })
    assert result["status"] == "unclear"
    assert result["validation_status"] == "incomplete"
    assert result["uncertainty_reason"] == "Maximum order amount is missing."

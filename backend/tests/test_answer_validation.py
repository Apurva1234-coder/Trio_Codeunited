import pytest

from app.models import ClarificationQuestion, Requirement
from app.schemas import QuestionnaireAnswerInput
from app.services.answer_validation import DEFERRED_REASON, numeric_valid, text_issue
from app.services.public_questionnaire import _requirement_answer


@pytest.mark.parametrize("value", ["ukjuu", "ijk", "hukkk", "jjjjjk", "!!!"])
def test_noise_is_invalid(value):
    assert text_issue(value, "Which payment methods should be supported?") == "invalid"


@pytest.mark.parametrize("value", ["UPI", "Yes", "No", "Cash", "100", "सोमवार"])
def test_short_or_non_english_answers_are_not_rejected_by_shape_check(value):
    assert text_issue(value, "Which payment method?") is None


def test_numeric_and_deferred_answers():
    assert numeric_valid("12.5")
    assert not numeric_valid("NaN")
    assert not numeric_valid("abc")
    question = ClarificationQuestion(text="What is the budget?", question_type="number", options=[])
    requirement = Requirement(title="Budget", identity_key="budget", kind="decision")
    answer = QuestionnaireAnswerInput(question_id="q", value="undecided")
    result = _requirement_answer(requirement, question, answer, "Not decided yet")
    assert result["status"] == "unclear"
    assert result["validation_status"] == "deferred"
    assert result["uncertainty_reason"] == DEFERRED_REASON


def test_invalid_text_cannot_be_promoted_by_model():
    question = ClarificationQuestion(text="Which payment method?", question_type="short_text", options=[])
    requirement = Requirement(title="Payment method", identity_key="payment method", kind="decision")
    answer = QuestionnaireAnswerInput(question_id="q", value="ukjuu")
    result = _requirement_answer(requirement, question, answer, "ukjuu",
        {"status": "confirmed", "validation_status": "valid", "description": "Online payments"})
    assert result["status"] == "unclear"
    assert result["validation_status"] == "invalid"

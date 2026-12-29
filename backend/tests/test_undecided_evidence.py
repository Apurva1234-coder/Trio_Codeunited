from types import SimpleNamespace

import pytest

from app.schemas import QuestionnaireAnswerInput
from app.services.public_questionnaire import (
    _answer_evidence_quote,
    _answer_source_block,
    _original_answer_text,
)


@pytest.mark.parametrize("value,label", [
    ("undecided", "Not decided yet"),
    ("help_me_decide", "Let the designer decide"),
    ("no_preference", "No preference"),
])
@pytest.mark.parametrize("note", ["", "We will decide after the review."])
def test_preference_answer_has_matching_source_evidence(note, value, label):
    question = SimpleNamespace(text="What is the budget?", options=[])
    answer = QuestionnaireAnswerInput(question_id="question", value=value, note=note)
    original = _original_answer_text(question, answer)
    block = _answer_source_block(question, answer, original, "en", {})
    quote = _answer_evidence_quote(question, answer, original)
    assert quote in block.split("Client wrote (en):", 1)[1]
    assert label in quote
    if note:
        assert note in quote

"""Keep automated tests offline. Individual tests may override this provider."""
import pytest


@pytest.fixture(autouse=True)
def offline_decision_intelligence(monkeypatch):
    async def empty_intelligence(instruction, payload, schema):
        return schema.model_validate({})

    monkeypatch.setattr(
        "app.services.decision_intelligence.generate_intelligence_json", empty_intelligence
    )


@pytest.fixture(autouse=True)
def offline_answer_intelligence(monkeypatch):
    from app.services.answer_intelligence import AnswerAnalysis, AnswerDecision

    async def interpret(targets):
        return AnswerAnalysis(decisions=[
            AnswerDecision(question_id=t["question_id"], requirement_id=t["requirement_id"],
                           status="resolved", answer_quote=t["answer"], description=t["answer"])
            for t in targets
        ])

    monkeypatch.setattr("app.services.answer_intelligence.interpret_answers", interpret)

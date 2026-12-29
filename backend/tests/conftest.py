"""Keep automated tests offline. Individual tests may override this provider."""
from contextlib import contextmanager

import pytest


@pytest.fixture(autouse=True)
def isolated_security_storage(monkeypatch):
    from sqlalchemy.orm import Session

    from app import database, security
    from app.main import app

    class TestSessions:
        def __call__(self):
            override = app.dependency_overrides.get(database.get_db)
            if not override:
                return database.SessionLocal()
            generator = override()
            try:
                bind = next(generator).get_bind()
            finally:
                generator.close()
            return Session(bind=bind, expire_on_commit=False)

        @contextmanager
        def begin(self):
            with self() as db, db.begin():
                yield db

    monkeypatch.setattr(security, "SessionLocal", TestSessions())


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

    async def interpret(targets, preferred_language="en"):
        return AnswerAnalysis(decisions=[
            AnswerDecision(question_id=t["question_id"], requirement_id=t["requirement_id"],
                           status="resolved", answer_quote=t["answer"], description=t["answer"])
            for t in targets
        ])

    monkeypatch.setattr("app.services.answer_intelligence.interpret_answers", interpret)

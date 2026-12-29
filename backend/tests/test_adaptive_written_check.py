import asyncio
import io
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.services.adaptive_questioning import routes
from app.services.adaptive_questioning.written_check import (
    add_written_followups,
    cached_checks,
    check_written,
    visual_kind,
)
from app.services.answer_intelligence import AnswerAnalysis, AnswerDecision


def test_visual_controls_only_for_design_questions():
    assert visual_kind({"text": "Which website colour palette do you prefer?"}) == "palette"
    assert visual_kind({"text": "Which website fonts should be used?"}) == "typography"
    assert visual_kind({"text": "What is the project budget?"}) is None


def test_written_check_is_cached_and_invalidated_on_edit(monkeypatch):
    calls = []
    async def interpret(targets, preferred_language="en"):
        calls.append(targets)
        return AnswerAnalysis(decisions=[AnswerDecision(question_id="q", requirement_id="r",
            status="resolved", answer_quote="online", description="Online payments.",
            canonical_value="online")])
    monkeypatch.setattr("app.services.answer_intelligence.interpret_answers", interpret)
    session = SimpleNamespace(answers={"q": {"value": "We accept online payments", "note": ""}}, history=[])
    projection = {"questions": [{"id": "q", "text": "How do customers pay?",
        "question_type": "short_text", "options": [], "related_requirement_ids": ["r"],
        "canonical_text_values": {"online": "online"}}], "derived": {}}
    rows = [SimpleNamespace(id="r", identity_key="payment", title="Payment", description="Payment method")]
    asyncio.run(check_written(projection, rows, session))
    assert cached_checks(session)["q"]["value"] == "online"
    asyncio.run(check_written(projection, rows, session))
    assert len(calls) == 1
    session.answers["q"] = {"value": "Cash only", "note": ""}
    assert not cached_checks(session)


def test_reference_upload_is_scoped_and_rejects_invalid_images(monkeypatch):
    session = SimpleNamespace(history=[])
    db = SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(routes, "_share", lambda *_: object())
    monkeypatch.setattr(routes, "_locked", lambda *_: (object(), object(), session))
    monkeypatch.setattr(routes, "_projection", lambda *_: {"questions": [
        {"id": "q", "text": "What website style do you prefer?"}]})
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.get_db] = lambda: db
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), "orange").save(buffer, format="PNG")
    path = "/api/v1/public/questionnaires/token/adaptive-session/reference-image"
    with TestClient(app) as client:
        assert client.post(path + "?question_id=other", content=buffer.getvalue()).status_code == 422
        assert client.post(path + "?question_id=q", content=b"not an image").status_code == 415
        result = client.post(path + "?question_id=q", content=buffer.getvalue())
        assert result.status_code == 200
        assert session.history[0]["question_id"] == "q"
        assert routes.reference_image(session, result.json()["id"]).media_type == "image/jpeg"


def test_evidence_linked_followup_is_session_only(monkeypatch):
    from app.schemas import QuestionCandidate, RequirementCandidate
    async def interpret(targets, preferred_language="en"):
        return AnswerAnalysis(
            decisions=[AnswerDecision(question_id="q", requirement_id="r", status="resolved",
                answer_quote="delivery tracking", description="Delivery tracking is required.")],
            new_requirements=[RequirementCandidate(title="Tracking retention", status="missing",
                kind="decision", evidence=[{"quote": "delivery tracking"}])],
            new_questions=[QuestionCandidate(text="How long should tracking history be kept?",
                related_titles=["Tracking retention"])],
        )
    monkeypatch.setattr("app.services.answer_intelligence.interpret_answers", interpret)
    session = SimpleNamespace(answers={"q": {"value": "We need delivery tracking", "note": ""}}, history=[])
    projection = {"_project_id": "project", "questions": [{"id": "q", "text": "What is needed?",
        "question_type": "short_text", "options": [], "related_requirement_ids": ["r"], "number": "1"}],
        "derived": {}, "active_ids": ["q"], "unanswered_ids": [], "review_ids": []}
    rows = [SimpleNamespace(id="r", identity_key="delivery", title="Delivery", description="Delivery",
                            category="general", decision_owner="client", disposition="included",
                            parent_requirement_ids=[])]
    asyncio.run(check_written(projection, rows, session))
    add_written_followups("project", projection, rows, session)
    assert len(projection["questions"]) == 2
    assert projection["questions"][1]["parent_id"] == "q"
    assert len(projection["derived"]) == 1
    assert projection["unanswered_ids"] == [projection["questions"][1]["id"]]
    session.answers["q"]["value"] = "No tracking"
    fresh = {"questions": projection["questions"][:1], "derived": {}, "active_ids": ["q"],
             "unanswered_ids": [], "review_ids": []}
    add_written_followups("project", fresh, rows, session)
    assert len(fresh["questions"]) == 1

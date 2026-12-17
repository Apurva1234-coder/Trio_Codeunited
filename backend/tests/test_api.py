from collections.abc import Generator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.provider import ProviderNotConfigured
from app.database import Base, get_db
from app.main import app
from app.schemas import AnalysisCandidate

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(bind=engine)


def override_get_db() -> Generator[Session, None, None]:
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


def test_create_and_list_projects():
    with TestClient(app) as client:
        created = client.post("/api/v1/projects", json={"name": "Ceramics shop"})
        assert created.status_code == 201
        project = created.json()
        assert project["name"] == "Ceramics shop"

        listed = client.get("/api/v1/projects")
        assert listed.status_code == 200
        assert any(item["id"] == project["id"] for item in listed.json())


def test_analysis_without_key_returns_configuration_error(monkeypatch):
    async def missing_key(_source_text):
        raise ProviderNotConfigured("Set GEMINI_API_KEY in the project .env file to run analysis.")

    monkeypatch.setattr("app.main.analyze_with_gemini", missing_key)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "No key project"}).json()
        response = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "A long enough project request to test key handling."},
        )
        assert response.status_code == 503
        assert "GEMINI_API_KEY" in response.json()["detail"]


def test_text_workflow_verifies_saves_and_reuses_cached_analysis(monkeypatch):
    calls = 0

    async def fake_analysis(_source_text):
        nonlocal calls
        calls += 1
        return (
            AnalysisCandidate.model_validate(
                {
                    "project_type": "ecommerce",
                    "overview": "A small online store.",
                    "objective": "Sell handmade ceramics online.",
                    "requirements": [
                        {
                            "title": "Online payments",
                            "status": "confirmed",
                            "evidence": [{"quote": "pay online"}],
                        },
                        {"title": "Launch date", "status": "missing"},
                    ],
                    "deliverables": [
                        {"title": "Online store", "evidence": [{"quote": "online store"}]},
                        {"title": "Stripe integration", "evidence": [{"quote": "Stripe"}]},
                    ],
                    "questions": [
                        {
                            "text": "When do you want to launch?",
                            "related_titles": ["Launch date"],
                        }
                    ],
                }
            ),
            "test-model",
            100,
            50,
            12,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    source_text = "I need a handmade ceramics online store and want people to pay online."
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Test ceramics project"}).json()
        path = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(path, json={"source_text": source_text})
        assert first.status_code == 200
        data = first.json()
        assert data["cache_hit"] is False
        assert data["brief"]["requirements"][0]["status"] == "confirmed"
        assert data["brief"]["requirements"][0]["evidence"][0]["quote"] == "pay online"
        assert data["brief"]["deliverables"] == ["Online store"]
        assert data["brief"]["open_questions"][0]["text"] == "When do you want to launch?"
        missing = next(
            item for item in data["brief"]["requirements"] if item["status"] == "missing"
        )
        rejected_confirmation = client.patch(
            f"/api/v1/requirements/{missing['id']}", json={"status": "confirmed"}
        )
        assert rejected_confirmation.status_code == 422

        source = client.get(f"/api/v1/projects/{project['id']}/sources").json()[0]
        assert source["original_text"] == source_text
        launch_requirement = next(
            item for item in data["brief"]["requirements"] if item["status"] == "missing"
        )
        question_requirement_id = data["brief"]["open_questions"][0]["related_requirement_ids"][0]
        assert question_requirement_id == launch_requirement["id"]
        updated_title = client.patch(
            f"/api/v1/requirements/{launch_requirement['id']}",
            json={"title": "Target launch window"},
        )
        assert updated_title.status_code == 200
        reloaded_brief = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        assert reloaded_brief["open_questions"][0]["related_requirement_ids"] == [
            question_requirement_id
        ]
        edited_text = "# Reviewed brief\n\nThe client approved this draft."
        saved_brief = client.patch(
            f"/api/v1/projects/{project['id']}/brief", json={"edited_text": edited_text}
        )
        assert saved_brief.status_code == 200
        assert saved_brief.json()["edited_text"] == edited_text
        assert (
            client.get(f"/api/v1/projects/{project['id']}/brief").json()["edited_text"]
            == edited_text
        )

        second = client.post(path, json={"source_text": source_text})
        assert second.status_code == 200
        assert second.json()["cache_hit"] is True
        assert second.json()["brief"]["edited_text"] == edited_text
        assert calls == 1

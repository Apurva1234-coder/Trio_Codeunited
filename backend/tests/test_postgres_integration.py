"""Opt-in PostgreSQL concurrency and transaction tests.

Set POSTGRES_TEST_DATABASE_URL to a dedicated database whose name ends in `_test`.
The suite creates its own project rows and removes only those rows after each test.
"""

import asyncio
import os
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.authentication import get_current_user
from app.database import Base, get_db
from app.main import app
from app.models import (
    AnalysisCache,
    AnalysisRun,
    Project,
    ProjectChange,
    ProjectMembership,
    Requirement,
    Source,
    User,
)
from app.schemas import AnalysisCandidate

DATABASE_URL = os.getenv("POSTGRES_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="PostgreSQL integration DB not configured")


def _setup():
    assert DATABASE_URL
    url = make_url(DATABASE_URL)
    if not url.database or not url.database.endswith("_test"):
        raise RuntimeError("POSTGRES_TEST_DATABASE_URL must name a dedicated *_test database")
    engine = create_engine(DATABASE_URL, pool_size=8, max_overflow=8)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def _db_override(factory):
    def override() -> Generator[Session, None, None]:
        db = factory()
        try:
            yield db
        finally:
            db.close()

    return override


def _candidate():
    return AnalysisCandidate.model_validate(
        {
            "project_type": "mobile app",
            "requirements": [
                {
                    "title": "Supported mobile platforms",
                    "kind": "decision",
                    "status": "unclear",
                    "evidence": [{"quote": "We have not chosen between iOS and Android."}],
                },
                {
                    "title": "User accounts",
                    "status": "confirmed",
                    "evidence": [{"quote": "user accounts"}],
                }
            ]
        }
    )


def test_postgres_serializes_concurrent_analysis_and_rolls_back(monkeypatch):
    engine, factory = _setup()
    previous_override = app.dependency_overrides.get(get_db)
    previous_auth_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_db] = _db_override(factory)
    db = factory()
    user_id = "f0000000-0000-4000-8000-000000000001"
    if db.get(User, user_id) is None:
        db.add(User(id=user_id, email="briefready-test@example.com", password_hash="test-only"))
        db.flush()
    project = Project(name="Postgres concurrency integration")
    db.add(project)
    db.flush()
    db.add(ProjectMembership(project_id=project.id, user_id=user_id, role="owner"))
    db.commit()
    integration_user = User(id=user_id, email="briefready-test@example.com", password_hash="test-only")
    app.dependency_overrides[get_current_user] = lambda: integration_user
    project_id = project.id
    db.close()
    calls = 0

    async def fake_analysis(_source_text):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.2)
        return _candidate(), "integration-model", 1, 1, 1

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    path = f"/api/v1/projects/{project_id}/analyses"
    body = {"source_text": "The mobile app requires user accounts. We have not chosen between iOS and Android."}
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(_post, path, body) for _ in range(2)]
            responses = [future.result(timeout=20) for future in futures]
        assert all(response.status_code in {200, 409} for response in responses)
        assert any(response.status_code == 200 for response in responses)
        responses = [_post(path, body) if response.status_code == 409 else response for response in responses]
        assert all(response.status_code == 200 for response in responses)
        assert sorted(response.json()["cache_hit"] for response in responses) == [False, True]
        platform_ids = [
            next(
                item["id"]
                for item in response.json()["brief"]["requirements"]
                if item["title"] == "Supported mobile platforms"
            )
            for response in responses
        ]
        assert platform_ids[0] == platform_ids[1]
        assert calls == 1  # The shared lease prevents a second provider call.

        db = factory()
        requirement = db.scalar(
            select(Requirement).where(
                Requirement.project_id == project_id, Requirement.title == "User accounts"
            )
        )
        assert requirement is not None
        stable_id = requirement.id
        platform_requirement = db.scalar(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.title == "Supported mobile platforms",
            )
        )
        assert platform_requirement is not None
        assert platform_requirement.id == platform_ids[0]
        source_count = db.scalar(
            select(func.count())
            .select_from(AnalysisRun)
            .where(AnalysisRun.project_id == project_id)
        )
        cache_count = db.scalar(
            select(func.count())
            .select_from(AnalysisCache)
            .where(AnalysisCache.project_id == project_id)
        )
        distinct_source_count = db.scalar(
            select(func.count()).select_from(Source).where(Source.project_id == project_id)
        )
        assert source_count == 2
        assert cache_count == 1
        assert distinct_source_count == 1
        project_revision_before_failure = db.get(Project, project_id).state_revision
        assert project_revision_before_failure == 4
        db.close()

        def fail_reconcile(*_args, **_kwargs):
            raise RuntimeError("forced transaction failure")

        monkeypatch.setattr("app.main.reconcile_requirements", fail_reconcile)
        response = _post(path, {"source_text": "A separate request requires user accounts."})
        assert response.status_code == 500
        db = factory()
        assert (
            db.scalar(select(Requirement.id).where(
                Requirement.project_id == project_id,
                Requirement.title == "User accounts",
            ))
            == stable_id
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(AnalysisRun)
                .where(AnalysisRun.project_id == project_id)
            )
            == source_count
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(AnalysisCache)
                .where(AnalysisCache.project_id == project_id)
            )
            == cache_count
        )
        project = db.get(Project, project_id)
        assert project.state_revision == project_revision_before_failure + 1
        changes = list(
            db.scalars(
                select(ProjectChange)
                .where(ProjectChange.project_id == project_id)
                .order_by(ProjectChange.revision)
            ).all()
        )
        assert [change.operation_type for change in changes] == [
            "source_added",
            "requirements_reconciled",
            "architecture_recalculated",
            "questionnaire_draft_reconciled",
            "source_added",
        ]
        db.close()
    finally:
        db = factory()
        db.query(Project).filter(Project.id == project_id).delete(synchronize_session=False)
        db.commit()
        db.close()
        engine.dispose()
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        if previous_auth_override is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous_auth_override


def _post(path: str, body: dict):
    with TestClient(app) as client:
        return client.post(path, json=body, headers={"X-BriefReady-AI-Consent": "2026-12-v1"})

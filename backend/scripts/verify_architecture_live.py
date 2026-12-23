"""Opt-in Gemini verification using an isolated in-memory database."""

import argparse

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.authentication import get_current_user
from app.database import Base, get_db
from app.main import app
from app.models import User

SOURCE = (
    "I need an online store for my handmade ceramics. Customers should be able to browse "
    "products and pay online. I will provide product photos. We want to launch before "
    "the spring market, but I am not sure how many pages we need yet."
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Allow calls to Gemini")
    if not parser.parse_args().live:
        parser.error("Pass --live to authorize Gemini API calls.")
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        user = User(email="verification@example.test", password_hash="test-only")
        db.add(user)
        db.commit()
        user_id = user.id

    def session():
        with factory() as db:
            yield db

    def current_user():
        with factory() as db:
            return db.get(User, user_id)

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = current_user
    try:
        with TestClient(app) as client:
            project = client.post("/api/v1/projects", json={"name": "Isolated verification"})
            project.raise_for_status()
            project_id = project.json()["id"]
            response = client.post(
                f"/api/v1/projects/{project_id}/analyses", json={"source_text": SOURCE}
            )
            response.raise_for_status()
            graph = client.get(f"/api/v1/projects/{project_id}/architecture").json()
            print("Components:", [
                (node["label"], node.get("applicability"))
                for node in graph["nodes"] if node["type"] == "component"
            ])
            print("Relationship types:", sorted({edge["type"] for edge in graph["edges"]}))
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()


if __name__ == "__main__":
    main()

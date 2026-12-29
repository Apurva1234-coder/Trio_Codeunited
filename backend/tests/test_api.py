import os
from collections.abc import Generator
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient as FastAPITestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.ai.provider import ProviderNotConfigured
from app.authentication import get_current_user
from app.database import Base, get_db
from app.engines import build_questions
from app.main import app
from app.models import (
    AnalysisRun,
    ClarificationQuestion,
    Project,
    ProjectCapability,
    QuestionnaireDraft,
    Requirement,
    TranslationCache,
    User,
)
from app.schemas import AnalysisCandidate, QuestionnaireAnswerInput
from app.security import CONSENT_VERSION
from app.services.public_questionnaire import _display_answer, _requirement_answer
from app.translation.service import translate_project_texts


class TestClient(FastAPITestClient):
    __test__ = False

    def __init__(self, *args, **kwargs):
        headers = dict(kwargs.pop("headers", {}) or {})
        headers["X-BriefReady-AI-Consent"] = CONSENT_VERSION
        super().__init__(*args, headers=headers, **kwargs)

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(bind=engine)
TEST_USER = User(
    id="f0000000-0000-4000-8000-000000000001",
    email="briefready-test@example.com",
    password_hash="test-only",
)
with TestingSession() as setup_db:
    if setup_db.get(User, TEST_USER.id) is None:
        setup_db.add(TEST_USER)
        setup_db.commit()


def override_get_db() -> Generator[Session, None, None]:
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
app.dependency_overrides[get_current_user] = lambda: TEST_USER


def test_invalid_file_status_and_size_limit(tmp_path, monkeypatch):
    from app import uploads

    monkeypatch.setattr(uploads.get_settings(), "upload_root", str(tmp_path))
    monkeypatch.setattr(uploads, "LIMIT", 12)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Invalid media"}).json()
        base = "/api/v1/projects/" + project["id"] + "/uploads"
        url = base + "?filename=test.png"
        assert client.post(url, content=bytes(13)).status_code == 413
        assert not list(tmp_path.rglob("original"))
        job = client.post(url, content=b"fake")
        assert job.status_code == 202
        status = client.get(base + "/" + job.json()["id"]).json()
        assert status["status"] == "failed" and status["error"]


def test_media_roundtrip(tmp_path, monkeypatch):
    from app import uploads

    monkeypatch.setattr(uploads.get_settings(), "upload_root", str(tmp_path))
    monkeypatch.setattr(uploads, "extract", lambda *_args: [
        {"kind": "ocr", "text": "Pay onl1ne", "page": 3},
        {"kind": "interpretation", "text": "Checkout flow", "page": 3},
    ])
    calls = []

    async def analyze(text):
        calls.append(text)
        candidate = AnalysisCandidate.model_validate({
            "project_type": "ecommerce", "overview": "Shop", "objective": "Sell goods",
            "requirements": [{"title": "Online payments", "status": "confirmed",
                              "evidence": [{"quote": "Pay online"}]}],
            "deliverables": [], "questions": [],
        })
        return candidate, "mock", 10, 5, 1

    monkeypatch.setattr(main_module, "analyze_with_gemini", analyze)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Media store"}).json()
        base = "/api/v1/projects/" + project["id"]
        url = base + "/uploads?filename="
        assert client.post(url + "file.exe", content=b"x").status_code == 415
        assert client.post(url + "file.pdf", content=b"").status_code == 422
        identifiers = [client.post(url + name, content=b"pdf").json()["id"]
                       for name in ("first.pdf", "second.pdf")]
        path = base + "/uploads/" + identifiers[0]
        assert client.get(path + "/original").content == b"pdf"
        assert client.get(path).json()["status"] == "ready"
        other = client.post("/api/v1/projects", json={"name": "Other store"}).json()
        assert client.get(path.replace(project["id"], other["id"])).status_code == 404
        body = {"source_text": "An online shop", "excerpts": [
            {"upload_id": identifier, "index": 0, "text": "Pay online"}
            for identifier in identifiers
        ]}
        response = client.post(base + "/analyses", json=body)
        assert response.status_code == 200, response.text
        assert calls == ["An online shop\n\nPay online"]
        source = client.get(base + "/sources").json()[0]
        assert len(source["media_refs"]) == 2
        for ref in source["media_refs"]:
            assert ref["page"] == 3 and ref["edited"]
            assert source["original_text"][ref["start"]:ref["end"]] == "Pay online"
        body["excerpts"][0]["index"] = 1
        assert client.post(base + "/analyses", json=body).status_code == 422


def test_private_blob_upload_roundtrip_persists_processing_metadata(monkeypatch):
    from types import SimpleNamespace

    from app import uploads
    from app.schemas import AnalysisRequest

    class Download:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def __aiter__(self):
            async def chunks():
                yield b"durable image bytes"
            return chunks()

    monkeypatch.setenv("BLOB_STORE_ID", "test-private-store")
    monkeypatch.setattr(uploads, "SessionLocal", TestingSession)
    monkeypatch.setattr(uploads, "extract", lambda *_args: [
        {"kind": "ocr", "text": "Customers can reserve custom cakes for pickup."}
    ])
    monkeypatch.setattr(uploads.blob, "stream_blob", lambda *_args, **_kwargs: Download())

    async def head(pathname):
        return SimpleNamespace(pathname=pathname, size=len(b"durable image bytes"))

    monkeypatch.setattr(uploads.blob, "head_blob", head)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Private blob upload"}).json()
        base = f"/api/v1/projects/{project['id']}/uploads"
        identifier = "b" * 32
        payload = {"id": identifier, "filename": "request.png", "size": len(b"durable image bytes"),
                   "content_type": "image/png"}
        policy = client.get("/api/v1/upload-policy").json()
        assert policy["storage_mode"] == "direct_blob"
        authorized = client.post(base + "/blob-authorize", json=payload)
        assert authorized.status_code == 200
        pathname = authorized.json()["pathname"]
        complete = client.post(base + f"/{identifier}/complete", json={"pathname": pathname})
        assert complete.status_code == 202
        persisted = client.get(base + f"/{identifier}").json()
        assert persisted["status"] == "ready"
        assert persisted["blob_path"] == pathname
        request = AnalysisRequest.model_validate({
            "source_text": "",
            "excerpts": [{"upload_id": identifier, "index": 0,
                          "text": "Customers can reserve custom cakes for pickup."}],
        })
        with TestingSession() as db:
            text, references = uploads.normalize_input(project["id"], request, db)
        assert text == "Customers can reserve custom cakes for pickup."
        assert references[0]["filename"] == "request.png"
        assert references[0]["upload_id"] == identifier


@pytest.mark.parametrize("mime", [None, "application/octet-stream", "audio/ogg", "audio/mpeg"])
def test_add_recording_to_project(tmp_path, monkeypatch, mime):
    from test_recordings import recording

    from app import uploads
    from app.services import media

    monkeypatch.setattr(uploads.get_settings(), "upload_root", str(tmp_path))
    monkeypatch.setattr(media.provider, "extract_media", lambda *_args: media.Transcript(
        segments=[{"start": 0.1, "end": 0.8, "text": "Support online payment", "uncertain": True}]
    ))
    calls = []

    async def analyze(text):
        calls.append(text)
        title = "Online payments" if "payments" in text else "Online store"
        return AnalysisCandidate.model_validate({
            "project_type": "ecommerce", "overview": "Shop", "objective": "Sell goods",
            "requirements": [{"title": title, "status": "confirmed", "evidence": [{"quote": text}]}],
            "deliverables": [], "questions": [],
        }), "mock", 10, 5, 1

    monkeypatch.setattr(main_module, "analyze_with_gemini", analyze)
    with TestClient(app) as client:
        policy = client.get("/api/v1/upload-policy").json()
        assert set(policy["extensions"]) == uploads.FORMATS
        assert policy["max_bytes"] == uploads.LIMIT
        project = client.post("/api/v1/projects", json={"name": "Voice notes"}).json()
        base = "/api/v1/projects/" + project["id"]
        analysis = base + "/analyses"
        first = "We need an online store."
        assert client.post(analysis, json={"source_text": first}).status_code == 200
        data = recording("ogg", "libopus")
        headers = {"content-type": mime} if mime else {}
        excerpts = []
        for name in ("WhatsApp Ptt - Copy.ogg", "Telegram.opus"):
            response = client.post(base + "/uploads", params={"filename": name},
                                   content=data, headers=headers)
            identifier = response.json()["id"]
            path = base + "/uploads/" + identifier
            status = client.get(path).json()
            assert status["status"] == "ready" and status["codec"] == "opus"
            assert bool(status.get("mime_mismatch")) == (mime == "audio/mpeg")
            assert status["parts"][0]["text"] == "Support online payment"
            assert client.get(path + "/original").content == data
            assert client.get(path + "/preview").content.startswith(b"RIFF")
            other = client.post("/api/v1/projects", json={"name": "Other"}).json()
            assert client.get(path.replace(project["id"], other["id"]) + "/preview").status_code == 404
            excerpts.append({"upload_id": identifier, "index": 0, "text": "Support online payments"})
        body = {"source_text": "", "excerpts": excerpts}
        assert client.post(analysis, json=body).status_code == 422
        for excerpt in excerpts:
            excerpt["verified"] = True
        result = client.post(analysis, json=body)
        assert result.status_code == 200
        assert calls == [first, "Support online payments"]
        sources = client.get(base + "/sources").json()
        assert len(sources) == 2
        refs = sources[-1]["media_refs"]
        assert len(refs) == 2
        assert all(ref["edited"] and ref["start_s"] == 0.1 and ref["end_s"] == 0.8 for ref in refs)
        assert any(evidence["source_id"] == sources[-1]["id"]
                   for item in result.json()["brief"]["requirements"] for evidence in item["evidence"])
        for endpoint in ("brief", "architecture", "readiness"):
            assert client.get(base + "/" + endpoint).status_code == 200


def test_create_and_list_projects():
    with TestClient(app) as client:
        created = client.post("/api/v1/projects", json={"name": "Ceramics shop"})
        assert created.status_code == 201
        project = created.json()
        assert project["name"] == "Ceramics shop"

        listed = client.get("/api/v1/projects")
        assert listed.status_code == 200
        assert any(item["id"] == project["id"] for item in listed.json())


def test_capability_review_persists_project_decisions_and_refreshes_questionnaire():
    with TestClient(app) as client:
        created = client.post("/api/v1/projects", json={"name": "Shared workspaces"})
        assert created.status_code == 201
        project_id = created.json()["id"]
        with TestingSession() as db:
            project = db.get(Project, project_id)
            assert project is not None
            parent = Requirement(
                project_id=project_id,
                identity_key="shared workspace request",
                title="Teams can create shared workspaces",
                description="Team members collaborate in a shared area.",
                category="collaboration",
                status="confirmed",
                decision_owner="client",
                evidence=[],
                origin="client",
                disposition="included",
                review_state="clear",
            )
            db.add(parent)
            db.flush()
            capability = ProjectCapability(
                project_id=project_id,
                capability_key="project_team_workspaces_test",
                label="Team workspaces",
                description="Shared work areas.",
                evidence=[],
                requirement_ids=[parent.id],
                decision_proposals=["Who can invite members?"],
                provenance="ai_inferred",
                review_state="required",
                active=True,
            )
            draft = QuestionnaireDraft(project_id=project_id, project_revision=0, revision=0)
            db.add_all([capability, draft])
            db.commit()
            capability_id = capability.id

        reviewed = client.patch(
            f"/api/v1/capabilities/{capability_id}",
            json={"review_state": "approved"},
        )
        assert reviewed.status_code == 200, reviewed.text
        assert any(
            node["id"] == capability_id
            and node["review_status"] == "approved"
            and node["decision_proposals"] == ["Who can invite members?"]
            for node in reviewed.json()["nodes"]
        )
        with TestingSession() as db:
            decisions = db.scalars(
                select(Requirement).where(
                    Requirement.project_id == project_id,
                    Requirement.identity_key.like("semantic_capability_decision_%"),
                )
            ).all()
            active_questions = db.scalars(
                select(ClarificationQuestion).where(
                    ClarificationQuestion.draft_id == db.scalar(
                        select(QuestionnaireDraft.id).where(QuestionnaireDraft.project_id == project_id)
                    ),
                    ClarificationQuestion.active.is_(True),
                )
            ).all()
            assert len(decisions) == 1
            assert decisions[0].status == "missing"
            assert len(active_questions) == 1
            assert active_questions[0].text == "Who can invite members?"
            assert decisions[0].id in active_questions[0].related_requirement_ids


def test_local_auth_bypass_reuses_existing_workspace_user(monkeypatch):
    monkeypatch.setattr(
        "app.authentication.get_settings",
        lambda: SimpleNamespace(local_auth_bypass=True, app_env="development"),
    )
    with TestingSession() as db:
        user = get_current_user(authorization=None, db=db)
    assert user.id == TEST_USER.id


def test_local_auth_bypass_does_not_accept_malformed_authorization(monkeypatch):
    monkeypatch.setattr(
        "app.authentication.get_settings",
        lambda: SimpleNamespace(local_auth_bypass=True, app_env="development"),
    )
    with TestingSession() as db, pytest.raises(HTTPException) as error:
        get_current_user(authorization="Basic invalid", db=db)
    assert error.value.status_code == 401


def test_local_auth_bypass_is_disabled_outside_development(monkeypatch):
    monkeypatch.setattr(
        "app.authentication.get_settings",
        lambda: SimpleNamespace(local_auth_bypass=True, app_env="production"),
    )
    with TestingSession() as db, pytest.raises(HTTPException) as error:
        get_current_user(authorization=None, db=db)
    assert error.value.status_code == 401


@pytest.mark.parametrize("origin", ["http://localhost:3000", "http://127.0.0.1:3000"])
def test_cors_preflight_allows_questionnaire_idempotency_header(origin):
    with TestClient(app) as client:
        response = client.options(
            "/api/v1/public/questionnaires/example/responses",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,idempotency-key",
            },
        )
    assert response.status_code == 200
    assert "idempotency-key" in response.headers["access-control-allow-headers"].casefold()


def test_multiple_choice_answers_are_type_safe_and_preserve_uncertainty():
    question = ClarificationQuestion(
        id="payment-options",
        question_type="multiple_choice",
        options=[
            {"value": "cards", "label": "Credit or debit cards"},
            {"value": "upi", "label": "UPI"},
            {"value": "undecided", "label": "Help me decide"},
        ],
    )
    requirement = Requirement(
        id="payment-method",
        identity_key="payment method",
        title="Payment methods",
        status="missing",
    )

    selected = QuestionnaireAnswerInput(question_id=question.id, value=["cards", "upi"], note="")
    display = _display_answer(question, selected)
    mapped = _requirement_answer(requirement, question, selected, display)
    assert mapped["status"] == "confirmed"
    assert "Credit or debit cards" in mapped["description"]
    assert "UPI" in mapped["description"]

    uncertain = QuestionnaireAnswerInput(
        question_id=question.id, value=["cards", "undecided"], note=""
    )
    display = _display_answer(question, uncertain)
    mapped = _requirement_answer(requirement, question, uncertain, display)
    assert mapped["status"] == "unclear"
    assert mapped["review_state"] == "required"


def test_vague_free_text_answer_stays_unclear():
    question = ClarificationQuestion(id="design-preference", question_type="long_text", options=[])
    requirement = Requirement(
        id="design-requirement",
        identity_key="design preference",
        title="Design preferences",
        status="missing",
    )
    answer = QuestionnaireAnswerInput(
        question_id=question.id, value="Something modern and nice", note=""
    )
    display = _display_answer(question, answer)
    mapped = _requirement_answer(requirement, question, answer, display)
    assert mapped["status"] == "unclear"
    assert mapped["disposition"] == "uncertain"


def test_specific_sounding_but_nonresponsive_payment_answer_stays_unclear():
    question = ClarificationQuestion(id="payment-method", question_type="long_text", options=[])
    requirement = Requirement(
        id="payment-method-requirement",
        identity_key="payment method",
        title="Payment method",
        status="missing",
    )
    answer = QuestionnaireAnswerInput(
        question_id=question.id, value="Make it easy for everyone", note=""
    )
    display = _display_answer(question, answer)

    mapped = _requirement_answer(requirement, question, answer, display)

    assert mapped["status"] == "unclear"
    assert mapped["disposition"] == "uncertain"
    assert mapped["review_state"] == "required"


def test_unfamiliar_written_decision_answer_stays_unresolved_without_semantic_support():
    question = ClarificationQuestion(id="approval-path", question_type="long_text", options=[])
    requirement = Requirement(
        id="approval-path-requirement",
        identity_key="approval path",
        title="Approval path",
        status="missing",
        kind="decision",
    )
    answer = QuestionnaireAnswerInput(
        question_id=question.id, value="The team can review it on Mondays", note=""
    )
    mapped = _requirement_answer(requirement, question, answer, answer.value)
    assert mapped["status"] == "unclear"
    assert mapped["disposition"] == "uncertain"


def test_relevant_written_payment_answer_resolves_payment_method():
    question = ClarificationQuestion(id="payment-method", question_type="long_text", options=[])
    requirement = Requirement(
        id="payment-method-requirement",
        identity_key="payment method",
        title="Payment method",
        status="missing",
    )
    answer = QuestionnaireAnswerInput(
        question_id=question.id, value="Customers should pay cash on delivery", note=""
    )
    display = _display_answer(question, answer)

    mapped = _requirement_answer(requirement, question, answer, display)

    assert mapped["status"] == "confirmed"
    assert mapped["disposition"] == "included"


def test_auth_registration_login_project_isolation_and_logout(monkeypatch):
    monkeypatch.setattr(
        "app.authentication.get_settings",
        lambda: SimpleNamespace(local_auth_bypass=False, app_env="development"),
    )
    current_override = app.dependency_overrides.pop(get_current_user)
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/projects").status_code == 401
            first = client.post(
                "/api/v1/auth/register",
                json={"email": "Owner@Example.com", "password": "long-test-password-123"},
            )
            assert first.status_code == 201
            first_token = first.json()["access_token"]
            owner_headers = {"Authorization": f"Bearer {first_token}"}
            project = client.post(
                "/api/v1/projects", json={"name": "Private workspace"}, headers=owner_headers
            ).json()

            second = client.post(
                "/api/v1/auth/register",
                json={"email": "other@example.com", "password": "another-long-password-123"},
            )
            assert second.status_code == 201
            other_headers = {"Authorization": f"Bearer {second.json()['access_token']}"}
            assert client.get("/api/v1/projects", headers=other_headers).json() == []
            assert (
                client.get(
                f"/api/v1/projects/{project['id']}/brief", headers=other_headers
                ).status_code
                == 404
            )

            login = client.post(
                "/api/v1/auth/login",
                json={"email": "owner@example.com", "password": "long-test-password-123"},
            )
            assert login.status_code == 200
            assert (
                client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {login.json()['access_token']}"},
                ).status_code
                == 200
            )
            logged_out = client.post("/api/v1/auth/logout", headers=owner_headers)
            assert logged_out.status_code == 204
            assert client.get("/api/v1/auth/me", headers=owner_headers).status_code == 401
    finally:
        app.dependency_overrides[get_current_user] = current_override


def test_guest_sessions_are_browser_scoped_and_can_be_renewed(monkeypatch):
    import uuid

    monkeypatch.setattr(main_module.settings, "guest_sessions_enabled", True)
    current_override = app.dependency_overrides.pop(get_current_user)
    origin = {"Origin": "http://localhost:3000"}
    try:
        with TestClient(app) as first, TestClient(app) as other:
            device = str(uuid.uuid4())
            started = first.post("/api/v1/auth/guest", json={"device_id": device}, headers=origin)
            assert started.status_code == 201
            assert "access_token" not in started.json()
            project = first.post("/api/v1/projects", json={"name": "Private guest workspace"}, headers=origin)
            assert project.status_code == 201
            assert first.post("/api/v1/auth/guest", json={"device_id": device}, headers=origin).status_code == 201
            assert first.get("/api/v1/projects").json()[0]["id"] == project.json()["id"]
            assert other.post("/api/v1/auth/guest", json={"device_id": device}, headers=origin).status_code == 201
            assert other.get("/api/v1/projects").json() == []
    finally:
        app.dependency_overrides[get_current_user] = current_override


def test_guest_sessions_are_disabled_unless_explicitly_enabled(monkeypatch):
    monkeypatch.setattr(main_module.settings, "guest_sessions_enabled", False)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/guest",
            json={"device_id": "d4c53c1e-6858-4fa6-80be-a8a286b17e71"},
        )
    assert response.status_code == 404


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


@pytest.mark.parametrize("requirements", [
    [],
    [{"title": "Invented feature", "status": "confirmed",
      "evidence": [{"quote": "Text absent from the source"}]}],
])
def test_empty_or_unverified_analysis_is_not_published(monkeypatch, requirements):
    async def empty_analysis(_source):
        return AnalysisCandidate.model_validate({"requirements": requirements}), "test", 1, 1, 1

    monkeypatch.setattr(main_module, "analyze_with_gemini", empty_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Incomplete analysis"}).json()
        base = f"/api/v1/projects/{project['id']}"
        response = client.post(base + "/analyses", json={
            "source_text": "Customers should be able to browse the product catalogue."
        })
        assert response.status_code == 502
        assert "verifiable source evidence" in response.json()["detail"]
        assert client.get(base + "/brief").status_code == 409
        assert len(client.get(base + "/sources").json()) == 1
    with TestingSession() as db:
        assert not db.query(AnalysisRun).filter_by(project_id=project["id"]).count()
        assert not db.query(main_module.AnalysisCache).filter_by(project_id=project["id"]).count()


def test_failed_analysis_can_be_retried_without_publishing_empty_brief(monkeypatch):
    calls = 0

    async def analysis(_source):
        nonlocal calls
        calls += 1
        requirements = [] if calls == 1 else [{
            "title": "Browse products", "status": "confirmed",
            "evidence": [{"quote": "browse the product catalogue"}],
        }]
        return AnalysisCandidate.model_validate({"requirements": requirements}), "test", 1, 1, 1

    monkeypatch.setattr(main_module, "analyze_with_gemini", analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Retry analysis"}).json()
        base = f"/api/v1/projects/{project['id']}"
        body = {"source_text": "Customers should be able to browse the product catalogue."}
        assert client.post(base + "/analyses", json=body).status_code == 502
        response = client.post(base + "/analyses", json=body)
        assert response.status_code == 200, response.text
        assert response.json()["brief"]["requirements"]
        assert client.get(base + "/brief").json()["requirements"]
        assert len(client.get(base + "/sources").json()) == 1


def test_bakery_analysis_recovers_from_truncated_initial_response(monkeypatch):
    from app.ai import provider

    source = (
        "I want a website for my bakery where customers can browse cakes, customize their cakes "
        "and place orders online. Customers should also be able to book cake-making workshops. "
        "I want an admin dashboard to manage orders and bookings. Customers should receive "
        "notifications about their orders. The website should be mobile-friendly and easy to use."
    )
    budgets = []

    class Models:
        def generate_content(self, **kwargs):
            budgets.append(kwargs["config"].max_output_tokens)
            finish = "MAX_TOKENS" if len(budgets) == 1 else "STOP"
            payload = {
                "requirements": [{
                    "title": "Cake browsing", "status": "confirmed",
                    "evidence": [{"quote": "customers can browse cakes"}],
                }],
                "goals": [], "workflows": [], "questions": [],
                "architecture_components": [], "capabilities": [], "project_type": "website",
            }
            return SimpleNamespace(
                parsed=payload, candidates=[SimpleNamespace(finish_reason=finish)],
                usage_metadata=None,
            )

    settings = provider.get_settings().model_copy(update={
        "gemini_api_key": "test", "ai_max_retries": 1,
        "ai_max_output_tokens": 8000, "ai_recovery_output_tokens": 12000,
    })
    monkeypatch.setattr(provider, "get_settings", lambda: settings)
    monkeypatch.setattr(provider.genai, "Client", lambda **kwargs: SimpleNamespace(models=Models()))
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Bakery verification"}).json()
        response = client.post(
            f"/api/v1/projects/{project['id']}/analyses", json={"source_text": source}
        )
    assert response.status_code == 200, response.text
    assert budgets[:2] == [8000, 12000]
    assert len(budgets) == 3
    assert any(r["title"] == "Cake browsing" for r in response.json()["brief"]["requirements"])


def test_retry_discovery_preserves_initial_analysis(monkeypatch):
    from app.ai.provider import ProviderFailure

    calls = {"initial": 0, "gap": 0}

    async def initial(_source):
        calls["initial"] += 1
        return AnalysisCandidate.model_validate({"requirements": [{
            "title": "Cake browsing", "status": "confirmed",
            "evidence": [{"quote": "customers can browse cakes"}],
        }]}), "test-model", 1, 1, 1

    async def gap(*_args):
        calls["gap"] += 1
        if calls["gap"] == 1:
            raise ProviderFailure("Unavailable", category="unavailable")
        return AnalysisCandidate(), "test-model", 1, 1, 1, 1

    monkeypatch.setattr("app.main.analyze_with_gemini", initial)
    monkeypatch.setattr("app.main.investigate_gaps_with_gemini", gap)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Retry discovery"}).json()
        base = f"/api/v1/projects/{project['id']}"
        first = client.post(base + "/analyses", json={
            "source_text": "I want a bakery website where customers can browse cakes and place orders online."
        })
        assert first.status_code == 200, first.text
        assert first.json()["gap_investigation"]["status"] == "failed"
        assert any(r["title"] == "Cake browsing" for r in first.json()["brief"]["requirements"])
        retry_path = base + f"/sources/{first.json()['source_id']}/retry-discovery"
        retried = client.post(retry_path)
        assert retried.status_code == 200, retried.text
        assert retried.json()["gap_investigation"]["status"] == "completed"
        assert calls == {"initial": 1, "gap": 2}
        assert client.post(retry_path).status_code == 409


def test_long_request_recovery_verifies_evidence_from_later_section(monkeypatch):
    from app.ai import provider

    source = "Customers browse products in the shop.\n" * 180 + "Staff manage workshop bookings."
    calls = []

    async def extract(part):
        calls.append(part)
        if len(calls) == 1:
            raise provider.ProviderFailure("Truncated", attempts=2, category="truncated")
        quote = "Staff manage workshop bookings." if "Staff manage workshop bookings." in part else "Customers browse products in the shop."
        return AnalysisCandidate.model_validate({"requirements": [{
            "title": "Workshop management" if quote.startswith("Staff") else "Product browsing",
            "status": "confirmed", "evidence": [{"quote": quote}],
        }]}), "test-model", 1, 1, 1, 1

    async def gap(*_args):
        return AnalysisCandidate(), "test-model", 0, 0, 0, 1

    monkeypatch.setattr(provider, "_extract_source", extract)
    monkeypatch.setattr("app.main.investigate_gaps_with_gemini", gap)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Long source recovery"}).json()
        result = client.post(f"/api/v1/projects/{project['id']}/analyses", json={"source_text": source})
    assert result.status_code == 200, result.text
    requirements = result.json()["brief"]["requirements"]
    workshop = next(row for row in requirements if row["title"] == "Workshop management")
    assert workshop["evidence"][0]["quote"] == "Staff manage workshop bookings."
    assert workshop["evidence"][0]["start_offset"] == source.index("Staff manage workshop bookings.")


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
                            "title": "Supported mobile platforms",
                            "description": "The application will run on supported mobile platforms.",
                            "category": "platform",
                            "kind": "decision",
                            "status": "confirmed",
                            "canonical_value": "mobile_application",
                            "evidence": [{"quote": "mobile app"}],
                        },
                        {
                            "title": "Online payments",
                            "status": "confirmed",
                            "evidence": [{"quote": "pay online"}],
                        },
                        {"title": "Launch date", "status": "missing", "importance": "critical"},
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
        assert data["brief"]["discovery_coverage"]["records"]
        assert "open_gaps" in data["brief"]["discovery_coverage"]["summary"]
        assert data["brief"]["deliverables"] == ["Online store"]
        snapshot = client.get(f"/api/v1/projects/{project['id']}/intelligence").json()
        assert snapshot["project_revision"] == snapshot["graph"]["project_revision"]
        assert snapshot["project_revision"] == snapshot["readiness"]["project_revision"]
        graph = snapshot["graph"]
        exploration = graph["exploration_graph"]
        assert {node["id"] for node in exploration["nodes"] if node["type"] == "component"} == {
            node["id"] for node in graph["nodes"] if node["type"] == "component"
        }
        assert exploration == {key: value for key, value in graph.items() if key != "exploration_graph"}
        canonical = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        assert {key: value for key, value in graph.items() if key != "exploration_graph"} == canonical
        payment = next(node for node in graph["nodes"] if node["label"] == "Payment processing")
        assert any(root["state"] == "active" and payment["id"] in root["direct_component_ids"]
                   for root in graph["blocker_roots"])
        assert not any(root["title"] == "Timeline" and root["state"] == "active"
                       for root in graph["blocker_roots"])
        assert any(
            "launch" in question["text"].casefold()
            and question["internal_intent"]
            == "Capture the requested completion date as a client constraint."
            for question in data["brief"]["open_questions"]
        )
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
            item for item in data["brief"]["requirements"] if item["title"] == "Timeline"
        )
        timeline_question = next(
            question
            for question in data["brief"]["open_questions"]
            if question["related_requirement_ids"] == [launch_requirement["id"]]
        )
        question_requirement_id = timeline_question["related_requirement_ids"][0]
        assert question_requirement_id == launch_requirement["id"]
        updated_title = client.patch(
            f"/api/v1/requirements/{launch_requirement['id']}",
            json={"title": "Target launch window"},
        )
        assert updated_title.status_code == 200
        reloaded_brief = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        reloaded_timeline_question = next(
            question
            for question in reloaded_brief["open_questions"]
            if question["related_requirement_ids"] == [question_requirement_id]
        )
        assert reloaded_timeline_question["related_requirement_ids"] == [question_requirement_id]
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


def test_domain_rules_are_connected_to_the_persisted_text_analysis_workflow(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "project_type": "mobile app",
                    "overview": "A sticker app.",
                    "requirements": [
                        {
                            "title": "Sticker creation",
                            "status": "confirmed",
                            "evidence": [{"quote": "create stickers"}],
                        },
                        {
                            "title": "WhatsApp sharing",
                            "status": "confirmed",
                            "evidence": [{"quote": "share them on WhatsApp"}],
                        },
                        {
                            "title": "Ease of use",
                            "status": "unclear",
                            "evidence": [{"quote": "easy to use"}],
                            "uncertainty_reason": "The desired experience is not defined.",
                        },
                    ],
                    "questions": [
                        {
                            "text": "What would make the app easy for you to use?",
                            "related_titles": ["Ease of use"],
                        }
                    ],
                }
            ),
            "test-model",
            10,
            5,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    source_text = (
        "I want a mobile app where people can create stickers and share them on WhatsApp. "
        "It should be easy to use."
    )
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Sticker maker"}).json()
        assert project["state_revision"] == 1
        path = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(path, json={"source_text": source_text})
        assert first.status_code == 200
        brief = first.json()["brief"]
        assert first.json()["project"]["state_revision"] == 5
        assert brief["project_revision"] == 5
        assert brief["project_type"] == "mobile_application"
        by_title = {item["title"]: item for item in brief["requirements"]}
        assert by_title["Supported mobile platforms"]["status"] == "missing"
        assert by_title["Supported mobile platforms"]["canonical_value"] is None
        assert by_title["Image editing approach"]["status"] == "missing"
        assert not any("payment" in title.casefold() for title in by_title)
        assert not any("account" in title.casefold() for title in by_title)
        ease_requirement = next(
            item for item in brief["requirements"] if item["title"] == "Ease of use"
        )
        assert ease_requirement["evidence"][0]["quote"] == "easy to use"

        slot_ids = {
            title: by_title[title]["id"]
            for title in ("Supported mobile platforms", "Image editing approach")
        }
        cached = client.post(path, json={"source_text": source_text})
        assert cached.status_code == 200
        assert cached.json()["cache_hit"] is True
        assert cached.json()["project"]["state_revision"] == 5
        assert cached.json()["brief"]["project_revision"] == 5
        cached_ids = {
            item["title"]: item["id"]
            for item in cached.json()["brief"]["requirements"]
            if item["title"] in slot_ids
        }
        assert cached_ids == slot_ids

        edited_requirement = client.patch(
            f"/api/v1/requirements/{by_title['Sticker creation']['id']}",
            json={"title": "Sticker artwork"},
        )
        assert edited_requirement.status_code == 200
        updated_draft = client.patch(
            f"/api/v1/projects/{project['id']}/brief",
            json={"edited_text": "Reviewed sticker app brief."},
        )
        assert updated_draft.status_code == 200
        assert updated_draft.json()["project_revision"] == 8

        graph = client.get(f"/api/v1/projects/{project['id']}/architecture")
        assert graph.status_code == 200
        graph_data = graph.json()
        graph_node_ids = {node["id"] for node in graph_data["nodes"]}
        assert all(
            edge["source"] in graph_node_ids and edge["target"] in graph_node_ids
            for edge in graph_data["edges"]
        )
        component_labels = {
            node["label"] for node in graph_data["nodes"] if node["type"] == "component"
        }
        assert {"Mobile application", "Image editing"}.issubset(component_labels)
        assert "Sharing to other apps" in component_labels
        assert not any("payment" in label.casefold() for label in component_labels)
        assert not any("authentication" in label.casefold() for label in component_labels)
        assert any(
            "Supported mobile platforms" in item["explanation"] for item in graph_data["blockers"]
        )

        changes = client.get(f"/api/v1/projects/{project['id']}/changes")
        assert changes.status_code == 200
        assert [change["revision"] for change in changes.json()] == list(range(1, 9))
        assert [change["operation_type"] for change in changes.json()] == [
            "project_created",
            "source_added",
            "requirements_reconciled",
            "architecture_recalculated",
            "questionnaire_draft_reconciled",
            "requirement_updated",
            "questionnaire_draft_reconciled",
            "brief_draft_updated",
        ]


def test_semantic_capabilities_persist_from_evidence_to_the_project_graph(monkeypatch):
    source_text = (
        "Small teams can create shared workspaces, invite colleagues, and pay monthly "
        "for additional storage. Workspace owners can remove members."
    )

    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "collaboration platform",
                "requirements": [
                    {
                        "title": "Create shared workspaces",
                        "status": "confirmed",
                        "evidence": [{"quote": "create shared workspaces"}],
                    },
                    {
                        "title": "Invite colleagues",
                        "status": "confirmed",
                        "evidence": [{"quote": "invite colleagues"}],
                    },
                    {
                        "title": "Pay monthly for additional storage",
                        "status": "confirmed",
                        "kind": "requirement",
                        "evidence": [{"quote": "pay monthly for additional storage"}],
                    },
                    {
                        "title": "Workspace owners remove members",
                        "status": "confirmed",
                        "evidence": [{"quote": "Workspace owners can remove members"}],
                    },
                ],
                "capabilities": [
                    {
                        "key": "shared_workspace_management",
                        "label": "Shared workspace management",
                        "description": "Create and manage shared spaces for small teams.",
                        "supporting_requirement_titles": ["Create shared workspaces"],
                        "evidence": [{"quote": "create shared workspaces"}],
                        "origin": "explicit",
                    },
                    {
                        "key": "recurring_storage_entitlements",
                        "label": "Recurring storage entitlements",
                        "description": "Charge regularly for storage and apply the purchased allowance.",
                        "supporting_requirement_titles": ["Pay monthly for additional storage"],
                        "evidence": [{"quote": "pay monthly for additional storage"}],
                        "origin": "explicit",
                    },
                ],
                }
            ),
            "test-model",
            20,
            10,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Shared storage workspace"}).json()
        response = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": source_text},
        )
        assert response.status_code == 200
        graph = client.get(f"/api/v1/projects/{project['id']}/architecture")
        assert graph.status_code == 200
        capability_nodes = {
            item["label"]: item for item in graph.json()["nodes"] if item["type"] == "capability"
        }
        assert "Shared workspace management" in capability_nodes
        assert "Recurring storage entitlements" in capability_nodes
        assert capability_nodes["Shared workspace management"]["review_status"] == "required"
        node_ids = {item["id"] for item in graph.json()["nodes"]}
        assert all(
            edge["source"] in node_ids and edge["target"] in node_ids
            for edge in graph.json()["edges"]
        )


def test_verified_secondary_domain_composes_architecture_components(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "mobile app",
                    "requirements": [
                        {"title": "Mobile app", "description": "Build a mobile app.",
                         "status": "confirmed", "evidence": [{"quote": "mobile app"}]},
                        {"title": "Online store", "description": "Connect to the online store.",
                         "status": "confirmed", "evidence": [{"quote": "online store"}]},
                    ],
                    "domain_candidates": [
                        {
                    "domain_id": "e_commerce",
                    "supporting_evidence": [{"quote": "online store"}],
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Mobile store"}).json()
        analyzed = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "Build a mobile app connected to our online store."},
        )
        assert analyzed.status_code == 200
        graph = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        component_labels = {node["label"] for node in graph["nodes"] if node["type"] == "component"}
        assert "Mobile application" in component_labels
        assert "Website interface" in component_labels
        assert any(
            item["title"] == "Product catalogue"
            for item in analyzed.json()["brief"]["requirements"]
        )


def test_explicit_ai_generation_scope_updates_components_and_questions(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "mobile app",
                    "requirements": [
                        {
                    "title": "Sticker generation",
                    "status": "confirmed",
                            "evidence": [
                                {"quote": "describe a sticker and have the app create it"}
                            ],
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Generated stickers"}).json()
        analyzed = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={
                "source_text": (
                    "Build a mobile app where people can describe a sticker and have the app create it."
                )
            },
        )
        assert analyzed.status_code == 200
        requirements = analyzed.json()["brief"]["requirements"]
        assert any(item["title"] == "Generated image style" for item in requirements)
        assert any(item["title"] == "Reviewing generated images" for item in requirements)
        graph = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        labels = {node["label"] for node in graph["nodes"] if node["type"] == "component"}
        assert "Image generation service" in labels
        questions = analyzed.json()["brief"]["open_questions"]
        assert any("visual styles" in question["text"] for question in questions)


def test_appointment_booking_capability_expands_client_decisions_and_architecture(monkeypatch):
    source_text = (
        "Customers can book appointments. Help local clients arrange consultations. "
        "It is for local clients. Only appointment booking is in scope. "
        "It is complete when a client can choose a time. Budget is ₹20,000. "
        "Ready by 1 June 2027."
    )

    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "general software",
                "objective": "Help local clients arrange consultations.",
                "requirements": [
                        {
                            "title": "Appointment booking",
                            "description": "Customers can reserve an appointment.",
                            "category": "scheduling",
                            "status": "confirmed",
                            "evidence": [{"quote": "Customers can book appointments."}],
                        },
                        {
                            "title": "Target users",
                            "description": "Local clients.",
                            "category": "users",
                            "status": "confirmed",
                            "evidence": [{"quote": "It is for local clients."}],
                        },
                        {
                            "title": "Scope boundaries",
                            "description": "Appointment booking only.",
                            "category": "scope",
                            "status": "confirmed",
                            "evidence": [{"quote": "Only appointment booking is in scope."}],
                        },
                        {
                            "title": "Completion expectations",
                            "description": "A client can choose a time.",
                            "category": "acceptance",
                            "status": "confirmed",
                            "evidence": [
                                {"quote": "It is complete when a client can choose a time."}
                ],
                        },
                        {
                            "title": "Budget",
                            "description": "₹20,000.",
                            "category": "commercial",
                            "status": "confirmed",
                            "evidence": [{"quote": "Budget is ₹20,000."}],
                        },
                        {
                            "title": "Timeline",
                            "description": "1 June 2027.",
                            "category": "timeline",
                            "status": "confirmed",
                            "evidence": [{"quote": "Ready by 1 June 2027."}],
                        },
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    async def fake_gap(source_text, _candidate, gaps, _project_context):
        target = next(
            (item for item in gaps if item.get("gap_type") == "client_answer_interpretation"),
            None,
        )
        if not target:
            return AnalysisCandidate(), "test-model", 0, 0, 0, 1
        answer_quote = "Staff publish the available hours each week."
        assert answer_quote in source_text
        return AnalysisCandidate.model_validate({"requirements": [{
            "title": "Appointment availability",
            "description": answer_quote,
            "category": "scheduling",
            "kind": "decision",
            "status": "confirmed",
            "evidence": [{"quote": answer_quote}],
        }]}), "test-model", 0, 0, 0, 1

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    monkeypatch.setattr("app.main.investigate_gaps_with_gemini", fake_gap)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Appointment site"}).json()
        analyzed = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": source_text},
        )
        assert analyzed.status_code == 200, analyzed.text
        brief = analyzed.json()["brief"]
        requirements = {item["title"]: item for item in brief["requirements"]}
        assert "Appointment booking" in requirements, {
            "requirements": list(requirements),
            "review_items": brief["review_items"],
        }
        assert requirements["Appointment booking"]["status"] == "confirmed"
        assert requirements["Appointment availability"]["status"] == "missing"
        assert requirements["Changing or cancelling appointments"]["status"] == "missing"
        availability_question = next(
            item
            for item in brief["open_questions"]
            if "When should people be able to book an appointment" in item["text"]
        )
        graph = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        components = {node["label"] for node in graph["nodes"] if node["type"] == "component"}
        assert "Appointment management" in components
        share = client.post(
            f"/api/v1/projects/{project['id']}/questionnaire-links",
            json={"expires_in_days": 7},
        )
        assert share.status_code == 201, share.text
        token = share.json()["url"].rsplit("/", 1)[-1]
        submitted = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "appointment-availability-answer"},
            json={
                "client_name": "Sam",
                "answers": [
                    {
                    "question_id": availability_question["id"],
                    "value": "staff_published_times",
                    "note": "Staff publish the available hours each week.",
                    }
                ],
            },
        )
        assert submitted.status_code == 200, submitted.text
        updated = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        availability = next(
            item for item in updated["requirements"] if item["title"] == "Appointment availability"
        )
        assert availability["status"] == "confirmed"
        next_questions = {item["text"] for item in updated["open_questions"]}
        assert (
            "Should people be able to change or cancel an appointment after booking it?"
            in next_questions
        )


def test_goal_extraction_persists_traceability_across_reanalysis(monkeypatch):
    async def fake_analysis(source_text):
        quote = "help customers find our bakery"
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "website",
                    "goals": [
                        {
                    "key": "customer_discovery",
                    "description": "Help customers find our bakery.",
                    "goal_type": "business",
                    "status": "confirmed",
                    "evidence": [{"quote": quote}],
                        }
                    ],
                    "requirements": [
                        {
                    "title": "Bakery location information",
                    "description": "Show the bakery's address and directions.",
                    "status": "confirmed",
                    "evidence": [{"quote": quote}],
                    "parent_goal_key": "customer_discovery",
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Bakery discovery goals"}).json()
        path = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(
            path,
            json={"source_text": "We want a website to help customers find our bakery."},
        )
        assert first.status_code == 200, first.text
        goal = first.json()["brief"]["goals"][0]
        requirement = next(
            item
            for item in first.json()["brief"]["requirements"]
            if item["title"] == "Bakery location information"
        )
        assert goal["status"] == "confirmed"
        assert goal["evidence"][0]["quote"] == "help customers find our bakery"
        assert requirement["parent_goal_id"] == goal["id"]

        second = client.post(
            path,
            json={
                "source_text": "The goal remains to help customers find our bakery and see opening hours."
            },
        )
        assert second.status_code == 200, second.text
        goals = second.json()["brief"]["goals"]
        refreshed = next(item for item in goals if item["id"] == goal["id"])
        linked_requirement = next(
            item
            for item in second.json()["brief"]["requirements"]
            if item["title"] == "Bakery location information"
        )
        assert len(goals) == 1
        assert len(refreshed["evidence"]) == 2
        assert linked_requirement["parent_goal_id"] == goal["id"]


def test_verified_workflow_persists_with_requirement_trace_and_stable_identity(monkeypatch):
    async def fake_analysis(source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "mobile application",
                    "goals": [
                        {
                    "key": "sticker_utility",
                    "description": "Let people create and share stickers.",
                    "goal_type": "user",
                    "evidence": [{"quote": source_text}],
                        }
                    ],
                    "requirements": [
                        {
                    "title": "Sticker creation",
                    "status": "confirmed",
                    "evidence": [{"quote": "create stickers"}],
                    "parent_goal_key": "sticker_utility",
                        }
                    ],
                    "workflows": [
                        {
                    "key": "create_and_share_sticker",
                    "actor": "App user",
                    "goal": "Create and share a sticker",
                    "trigger": "The user opens the sticker editor.",
                    "steps": ["Choose a photo", "Edit and preview it", "Share the sticker"],
                    "expected_outcome": "The sticker is ready to share.",
                    "failure_scenarios": ["the selected photo cannot be opened"],
                    "related_goal_keys": ["sticker_utility"],
                    "related_requirement_titles": ["Sticker creation"],
                    "evidence": [{"quote": source_text}],
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    first_source = (
        "People create stickers by choosing a photo, editing it, previewing it, and sharing it."
    )
    second_source = "People create stickers and then save or share the finished result."
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Sticker workflow trace"}).json()
        endpoint = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(endpoint, json={"source_text": first_source})
        assert first.status_code == 200, first.text
        workflow = first.json()["brief"]["workflows"][0]
        workflow_id = workflow["id"]
        goal_id = first.json()["brief"]["goals"][0]["id"]
        requirement_id = next(
            item["id"]
            for item in first.json()["brief"]["requirements"]
            if item["title"] == "Sticker creation"
        )
        assert workflow["related_requirement_ids"] == [requirement_id]
        assert workflow["related_goal_ids"] == [goal_id]
        assert workflow["evidence"][0]["quote"] == first_source
        assert workflow["review_state"] == "required"

        second = client.post(endpoint, json={"source_text": second_source})
        assert second.status_code == 200, second.text
        workflows = second.json()["brief"]["workflows"]
        assert len(workflows) == 1
        assert workflows[0]["id"] == workflow_id
        assert workflows[0]["related_requirement_ids"] == [requirement_id]
        assert workflows[0]["related_goal_ids"] == [goal_id]
        assert {item["quote"] for item in workflows[0]["evidence"]} == {
            first_source,
            second_source,
        }
        saved_brief = client.patch(
            f"/api/v1/projects/{project['id']}/brief",
            json={"edited_text": "Reviewed sticker workflow brief."},
        )
        assert saved_brief.status_code == 200, saved_brief.text
        approval = client.post(
            f"/api/v1/projects/{project['id']}/approval-links",
            json={"expires_in_days": 7},
        )
        assert approval.status_code == 201, approval.text
        approval = approval.json()
        approval_token = approval["url"].rsplit("/", 1)[-1]
        recalculation_calls = {"capabilities": 0, "architecture": 0}
        original_expand = main_module.expand_capability_requirements
        original_resolve = main_module.resolve_project_architecture

        def expand_spy(db, project_id, **kwargs):
            recalculation_calls["capabilities"] += 1
            return original_expand(db, project_id, **kwargs)

        def resolve_spy(db, project, **kwargs):
            recalculation_calls["architecture"] += 1
            return original_resolve(db, project, **kwargs)

        monkeypatch.setattr("app.main.expand_capability_requirements", expand_spy)
        monkeypatch.setattr("app.main.resolve_project_architecture", resolve_spy)
        reviewed = client.patch(
            f"/api/v1/workflows/{workflow_id}",
            json={
                "steps": ["Choose a photo", "Edit, preview, and save it", "Share the sticker"],
                "review_state": "accepted",
            },
        )
        assert reviewed.status_code == 200, reviewed.text
        assert reviewed.json()["review_state"] == "accepted"
        assert reviewed.json()["origin"] == "manual"
        assert recalculation_calls == {"capabilities": 1, "architecture": 1}
        refreshed_brief = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        exception = next(
            item
            for item in refreshed_brief["requirements"]
            if item["category"] == "workflow_exception"
        )
        assert exception["status"] == "missing"
        assert exception["applicability"] == "applicable"
        assert exception["parent_requirement_ids"] == [requirement_id]
        with TestingSession() as db:
            canonical_requirements = main_module._canonical_data(
                db.scalars(select(Requirement).where(Requirement.project_id == project["id"])).all()
            )
        refreshed_questions = build_questions(
            AnalysisCandidate(), canonical_requirements, limit=128
        )
        assert any(
            item["text"] == "What should happen if the selected photo cannot be opened?"
            for item in refreshed_questions
        )

        excluded = client.patch(
            f"/api/v1/workflows/{workflow_id}", json={"review_state": "rejected"}
        )
        assert excluded.status_code == 200, excluded.text
        assert recalculation_calls == {"capabilities": 2, "architecture": 2}
        inactive = next(
            item
            for item in client.get(f"/api/v1/projects/{project['id']}/brief").json()["requirements"]
            if item["id"] == exception["id"]
        )
        assert inactive["applicability"] == "not_applicable"
        with TestingSession() as db:
            inactive_canonical = main_module._canonical_data([db.get(Requirement, exception["id"])])
        assert not any(
            item["text"] == "What should happen if the selected photo cannot be opened?"
            for item in build_questions(AnalysisCandidate(), inactive_canonical, limit=128)
        )
        assert client.get(f"/api/v1/public/approvals/{approval_token}").status_code == 409

        reactivated = client.patch(
            f"/api/v1/workflows/{workflow_id}", json={"review_state": "accepted"}
        )
        assert reactivated.status_code == 200, reactivated.text
        assert recalculation_calls == {"capabilities": 3, "architecture": 3}
        restored = next(
            item
            for item in client.get(f"/api/v1/projects/{project['id']}/brief").json()["requirements"]
            if item["id"] == exception["id"]
        )
        assert restored["applicability"] == "applicable"
        assert restored["status"] == "missing"

        third_source = "People create stickers by editing and saving a photo before sharing it."
        third = client.post(endpoint, json={"source_text": third_source})
        assert third.status_code == 200, third.text
        preserved = third.json()["brief"]["workflows"][0]
        assert preserved["review_state"] == "accepted"
        assert preserved["steps"][1] == "Edit, preview, and save it"
        assert len(preserved["evidence"]) == 3


def test_unresolved_goal_reference_does_not_discard_an_evidence_backed_requirement(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "website",
                    "requirements": [
                        {
                    "title": "Appointment booking",
                    "status": "confirmed",
                    "evidence": [{"quote": "book appointments"}],
                    "parent_goal_key": "book_appointment",
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Unlinked goal reference"}).json()
        result = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "Customers should be able to book appointments."},
        )
        assert result.status_code == 200, result.text
        brief = result.json()["brief"]
        requirement = next(
            item for item in brief["requirements"] if item["title"] == "Appointment booking"
        )
        assert requirement["status"] == "confirmed"
        assert requirement["parent_goal_id"] is None
        assert any(
            item["title"] == "Appointment booking"
            and "goal could not be verified" in item["reason"]
            for item in brief["review_items"]
        )


def test_architecture_review_survives_cached_reanalysis(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "project_type": "mobile app",
                    "requirements": [
                        {
                            "title": "Sticker creation",
                            "status": "confirmed",
                            "evidence": [{"quote": "create stickers"}],
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    source_text = "The app lets people create stickers on their phones."
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Reviewed architecture"}).json()
        path = f"/api/v1/projects/{project['id']}/analyses"
        analyzed = client.post(path, json={"source_text": source_text})
        assert analyzed.status_code == 200
        graph = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        component = next(node for node in graph["nodes"] if node["label"] == "Image editing")
        reviewed = client.patch(
            f"/api/v1/architecture/components/{component['id']}",
            json={"status": "approved"},
        )
        assert reviewed.status_code == 200
        cached = client.post(path, json={"source_text": source_text})
        assert cached.status_code == 200
        refreshed = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        image_component = next(node for node in refreshed["nodes"] if node["id"] == component["id"])
        assert image_component["status"] == "blocked"
        assert image_component["review_status"] == "approved"
        assert image_component["manually_reviewed"] is True


def test_question_templates_are_persisted_editable_and_stable_on_cached_reanalysis(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "project_type": "mobile app",
                    "requirements": [
                        {
                            "title": "Sticker creation",
                            "status": "confirmed",
                            "evidence": [{"quote": "create stickers"}],
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    source_text = "The mobile app lets people create stickers for mobile phones."
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Question review"}).json()
        path = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(path, json={"source_text": source_text})
        assert first.status_code == 200
        draft = client.get(f"/api/v1/projects/{project['id']}/questionnaire-draft")
        assert draft.status_code == 200
        platform = next(
            item
            for item in draft.json()["questions"]
            if item["text"] == "Should the app work on Android phones, iPhones, or both?"
        )
        assert platform["question_type"] == "single_choice"
        assert [option["value"] for option in platform["options"]] == [
            "android",
            "ios",
            "both",
            "undecided",
        ]
        edited_text = "Which phones should the first version support?"
        edited = client.patch(f"/api/v1/questions/{platform['id']}", json={"text": edited_text})
        assert edited.status_code == 200
        cached = client.post(path, json={"source_text": source_text})
        assert cached.status_code == 200 and cached.json()["cache_hit"] is True
        refreshed = client.get(f"/api/v1/projects/{project['id']}/questionnaire-draft").json()
        saved = next(item for item in refreshed["questions"] if item["id"] == platform["id"])
        assert saved["text"] == edited_text
        assert saved["manually_reviewed"] is True


def test_client_followup_reconciles_domain_slot_to_the_same_stable_requirement(monkeypatch):
    async def fake_analysis(source_text):
        requirements = [{
            "title": "Mobile application",
            "status": "confirmed",
            "evidence": [{"quote": "mobile app"}],
        }] if "mobile app" in source_text else []
        if "Android only" in source_text:
            requirements = [
                {
                    "title": "Target platform",
                    "category": "platform",
                    "status": "confirmed",
                    "evidence": [{"quote": "Android only"}],
                }
            ]
        return (
            AnalysisCandidate.model_validate(
                {"project_type": "mobile app", "requirements": requirements}
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Platform follow-up"}).json()
        path = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(
            path, json={"source_text": "We need a mobile app for outdoor guides."}
        ).json()
        platform = next(
            item
            for item in first["brief"]["requirements"]
            if item["title"] == "Supported mobile platforms"
        )

        second = client.post(path, json={"source_text": "The client says Android only."})
        assert second.status_code == 200
        matches = [
            item
            for item in second.json()["brief"]["requirements"]
            if item["title"] == "Supported mobile platforms"
        ]
        assert len(matches) == 1
        assert matches[0]["id"] == platform["id"]
        assert matches[0]["status"] == "confirmed"
        assert matches[0]["evidence"][-1]["quote"] == "Android only"
        report = second.json()["reevaluation"]
        assert any(change["id"] == platform["id"] and change["after"]["status"] == "confirmed"
                   for change in report["requirements"])
        persisted = client.get(f"/api/v1/projects/{project['id']}/reevaluation").json()
        assert persisted == report
        repeated = client.post(path, json={"source_text": "The client says Android only."})
        assert repeated.status_code == 200
        assert sum(item["id"] == platform["id"] for item in repeated.json()["brief"]["requirements"]) == 1
        graph = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        assert not any(
            "Supported mobile platforms" in blocker["explanation"] for blocker in graph["blockers"]
        )


def test_client_questionnaire_submit_preserves_provenance_and_updates_readiness(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "website",
                "overview": "A bakery website.",
                "requirements": [
                    {"title": "Launch date", "category": "timeline", "status": "missing"},
                        {
                            "title": "Online ordering",
                            "status": "confirmed",
                            "evidence": [{"quote": "online ordering"}],
                        },
                ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Bakery questionnaire"}).json()
        analyzed = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "We need a bakery website with online ordering."},
        )
        assert analyzed.status_code == 200
        draft = client.get(f"/api/v1/projects/{project['id']}/questionnaire-draft").json()
        question = next(item for item in draft["questions"] if item["question_type"] == "date")
        share = client.post(
            f"/api/v1/projects/{project['id']}/questionnaire-links", json={"expires_in_days": 7}
        )
        assert share.status_code == 201
        token = share.json()["url"].rsplit("/", 1)[-1]
        public_view = client.get(f"/api/v1/public/questionnaires/{token}")
        assert public_view.status_code == 200
        assert "internal_intent" not in str(public_view.json())
        submitted = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "client-answer-1"},
            json={
                "client_name": "Sam",
                "answers": [
                    {
                        "question_id": question["id"],
                        "value": "2027-02-15",
                        "note": "",
                    }
                ],
            },
        )
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["updated_requirement_count"] == 1
        replay = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "client-answer-1"},
            json={
                "client_name": "Sam",
                "answers": [
                    {
                        "question_id": question["id"],
                        "value": "2027-02-15",
                        "note": "",
                    }
                ],
            },
        )
        assert replay.status_code == 200
        assert replay.json()["response_id"] == submitted.json()["response_id"]
        assert client.get(f"/api/v1/public/questionnaires/{token}").status_code == 410
        refreshed = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        date_requirement = next(
            item for item in refreshed["requirements"] if item["category"] == "timeline"
        )
        assert date_requirement["status"] == "confirmed"
        assert "2027-02-15" in date_requirement["evidence"][0]["quote"]
        responses = client.get(f"/api/v1/projects/{project['id']}/questionnaire-responses").json()
        assert {item["id"] for item in responses[0]["shared_questions"]} == {
            item["id"] for item in draft["questions"]
        }
        assert [item["question_id"] for item in responses[0]["answers"]] == [question["id"]]
        assert question["id"] not in {item["id"] for item in refreshed["open_questions"]}


def test_translation_cache_is_persistent_and_project_scoped():
    class FakeProvider:
        model_version = "fake-indic-v1"

        def __init__(self):
            self.calls = 0

        def translate_batch(self, texts, source_language, target_language):
            self.calls += 1
            return [f"translated:{text}" for text in texts]

    provider = FakeProvider()
    with TestClient(app) as client:
        first = client.post("/api/v1/projects", json={"name": "Translation cache A"}).json()
        second = client.post("/api/v1/projects", json={"name": "Translation cache B"}).json()
        with TestingSession() as db:
            project_a = db.get(Project, first["id"])
            project_b = db.get(Project, second["id"])
            first_result = translate_project_texts(db, project_a, ["Use UPI"], "en", "hi", provider)
            db.commit()
            cached_result = translate_project_texts(
                db, project_a, ["Use UPI"], "en", "hi", provider
            )
            db.commit()
            isolated_result = translate_project_texts(
                db, project_b, ["Use UPI"], "en", "hi", provider
            )
            db.commit()
            first_cache = db.query(TranslationCache).filter_by(project_id=project_a.id).one()
            assert first_cache.hit_count == 1
            assert first_cache.inference_latency_ms is not None
            assert db.query(TranslationCache).filter_by(project_id=project_b.id).count() == 1
        assert first_result == cached_result == isolated_result == ["translated:Use UPI"]
        assert provider.calls == 2


def test_translation_partial_batch_keeps_good_items_and_does_not_cache_bad_item():
    class PartialProvider:
        model_version = "partial-test-model"

        def translate_batch(self, texts, source_language, target_language):
            assert len(texts) == 2
            return ["Payment is available", f"हिंदी: {texts[1]}"]

    with TestClient(app) as client:
        project_payload = client.post(
            "/api/v1/projects", json={"name": "Partial translation test"}
        ).json()
        with TestingSession() as db:
            project = db.get(Project, project_payload["id"])
            translated = translate_project_texts(
                db,
                project,
                ["Use UPI for payment.", "The screen is simple."],
                "en",
                "hi",
                PartialProvider(),
                allow_partial=True,
            )
            db.commit()
            cached = db.query(TranslationCache).filter_by(project_id=project.id).all()
            assert len(cached) == 1
        assert translated == [None, "हिंदी: The screen is simple."]


def test_multilingual_questionnaire_preserves_original_answer_and_canonical_value(monkeypatch):
    class FakeProvider:
        model_version = "fake-indic-v1"

        def __init__(self):
            self.calls = []

        def translate_batch(self, texts, source_language, target_language):
            self.calls.append((source_language, target_language, list(texts)))
            if source_language == "en":
                return [f"हिंदी: {text}" for text in texts]
            return ["2027-02-15" for _ in texts]

    provider = FakeProvider()
    monkeypatch.setattr(main_module, "configured_provider", lambda _settings: provider)

    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "project_type": "website",
                    "overview": "A bakery site.",
                    "requirements": [
                        {"title": "Launch date", "category": "timeline", "status": "missing"},
                        {
                            "title": "Supported mobile platforms",
                            "category": "platform",
                            "status": "missing",
                        },
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Marathi client test"}).json()
        analyzed = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "A website is needed."},
        )
        assert analyzed.status_code == 200, analyzed.text
        draft = client.get(f"/api/v1/projects/{project['id']}/questionnaire-draft").json()
        date_question = next(q for q in draft["questions"] if q["question_type"] == "date")
        share = client.post(
            f"/api/v1/projects/{project['id']}/questionnaire-links",
            json={"expires_in_days": 7, "preferred_language": "mr"},
        )
        assert share.status_code == 201, share.text
        # Canonical analysis, persistence, and link creation remain English;
        # the model is called only when the client requests localized display.
        assert provider.calls == []
        token = share.json()["url"].rsplit("/", 1)[-1]
        public_view = client.get(f"/api/v1/public/questionnaires/{token}?language_code=hi")
        assert public_view.status_code == 200, public_view.text
        assert public_view.json()["translation_status"] == "translated"
        assert public_view.json()["language_code"] == "hi"
        assert provider.calls and all(call[:2] == ("en", "hi") for call in provider.calls)
        option_questions = [q for q in public_view.json()["questions"] if q["options"]]
        assert option_questions
        assert all(
            translated["value"] == original["value"]
            for translated, original in zip(
                option_questions[0]["options"],
                next(q for q in draft["questions"] if q["id"] == option_questions[0]["id"])[
                    "options"
                ],
                strict=True,
            )
        )
        translated_option = option_questions[0]["options"][0]
        submitted = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "multilingual-client-response"},
            json={
                "client_name": "Asha",
                "language_code": "hi",
                "answers": [
                    {
                        "question_id": option_questions[0]["id"],
                        "value": translated_option["value"],
                        "display_text": translated_option["label"],
                        "note": "",
                    },
                    {"question_id": date_question["id"], "value": "१५ फ़रवरी २०२७", "note": ""},
                ],
            },
        )
        assert submitted.status_code == 200, submitted.text
        responses = client.get(f"/api/v1/projects/{project['id']}/questionnaire-responses")
        assert responses.status_code == 200, responses.text
        saved_answers = responses.json()[0]["answers"]
        saved_date = next(
            item for item in saved_answers if item["question_id"] == date_question["id"]
        )
        saved_option = next(
            item for item in saved_answers if item["question_id"] == option_questions[0]["id"]
        )
        assert saved_date["answer_text"] == "१५ फ़रवरी २०२७"
        assert saved_date["translated_text"] == "2027-02-15"
        assert saved_date["language_code"] == "hi"
        assert saved_option["answer_value"] == translated_option["value"]
        assert saved_option["answer_text"] == translated_option["label"]
        reverse_calls = [call for call in provider.calls if call[0] == "hi" and call[1] == "en"]
        assert reverse_calls == [("hi", "en", ["१५ फ़रवरी २०२७"])]
        corrected = client.patch(
            f"/api/v1/projects/{project['id']}/questionnaire-answers/{saved_date['id']}/translation",
            json={"translated_text": "February 15, 2027"},
        )
        assert corrected.status_code == 200, corrected.text
        corrected_answer = next(
            item for item in corrected.json()["answers"] if item["id"] == saved_date["id"]
        )
        assert corrected_answer["answer_text"] == "१५ फ़रवरी २०२७"
        assert corrected_answer["translated_text"] == "2027-02-15"
        assert corrected_answer["corrected_translation"] == "February 15, 2027"
        assert corrected_answer["translation_status"] == "corrected"


@pytest.mark.skipif(
    os.environ.get("BRIEFREADY_TRANSLATION_LIVE") != "1",
    reason="Set BRIEFREADY_TRANSLATION_LIVE=1 with pinned local checkpoints to run real inference.",
)
def test_live_indictrans_questionnaire_display_and_answer_roundtrip(monkeypatch):
    provider = main_module.configured_provider(main_module.settings)
    assert provider.availability()["available"] is True

    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "project_type": "website",
                    "overview": "A bakery site.",
                    "requirements": [
                        {"title": "Launch date", "category": "timeline", "status": "missing"},
                        {
                            "title": "Supported mobile platforms",
                            "category": "platform",
                            "status": "missing",
                        },
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    async def no_supplemental(_source_text, candidate, *_args):
        return candidate, {"status": "not_needed"}, 0, 0, 0

    monkeypatch.setattr(main_module, "analyze_with_gemini", fake_analysis)
    monkeypatch.setattr(main_module, "_run_targeted_gap_investigation", no_supplemental)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Live translation test"}).json()
        analysis = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "A bakery website is needed."},
        )
        assert analysis.status_code == 200, analysis.text
        draft = client.get(f"/api/v1/projects/{project['id']}/questionnaire-draft").json()
        date_question = next(question for question in draft["questions"] if question["question_type"] == "date")
        platform_question = next(
            question
            for question in draft["questions"]
            if question["text"] == "Should the app work on Android phones, iPhones, or both?"
        )
        share = client.post(
            f"/api/v1/projects/{project['id']}/questionnaire-links",
            json={"expires_in_days": 7, "preferred_language": "hi"},
        )
        assert share.status_code == 201, share.text
        token = share.json()["url"].rsplit("/", 1)[-1]
        localized = client.get(f"/api/v1/public/questionnaires/{token}?language_code=hi")
        assert localized.status_code == 200, localized.text
        localized_questions = localized.json()["questions"]
        localized_platform = next(q for q in localized_questions if q["id"] == platform_question["id"])
        assert localized.json()["translation_status"] in {"translated", "partial"}
        assert localized_platform["text"] != platform_question["text"]
        assert [item["value"] for item in localized_platform["options"]] == [
            item["value"] for item in platform_question["options"]
        ]
        answer = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "live-indictrans-questionnaire"},
            json={
                "language_code": "hi",
                "answers": [
                    {"question_id": platform_question["id"], "value": "android", "note": ""},
                    {
                        "question_id": date_question["id"],
                        "value": "१५ फ़रवरी २०२७",
                        "note": "",
                    },
                ],
            },
        )
        assert answer.status_code == 200, answer.text
        responses = client.get(f"/api/v1/projects/{project['id']}/questionnaire-responses")
        assert responses.status_code == 200, responses.text
        saved = responses.json()[0]["answers"]
        saved_date = next(item for item in saved if item["question_id"] == date_question["id"])
        saved_platform = next(
            item for item in saved if item["question_id"] == platform_question["id"]
        )
        assert saved_date["answer_text"] == "१५ फ़रवरी २०२७"
        assert saved_date["translated_text"]
        assert saved_platform["answer_value"] == "android"


def test_translation_failure_saves_original_answer_without_resolving_decision(monkeypatch):
    from app.translation.provider import TranslationError

    class BrokenProvider:
        model_version = "unavailable-test-model"

        def translate_batch(self, _texts, _source_language, _target_language):
            raise TranslationError("test provider failure")

    monkeypatch.setattr(main_module, "configured_provider", lambda _settings: BrokenProvider())

    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "project_type": "website",
                    "overview": "A website with a requested launch date.",
                    "requirements": [
                        {"title": "Launch date", "category": "timeline", "status": "missing"}
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Translation outage test"}).json()
        analyzed = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "Please launch the site soon."},
        )
        assert analyzed.status_code == 200, analyzed.text
        draft = client.get(f"/api/v1/projects/{project['id']}/questionnaire-draft").json()
        date_question = next(q for q in draft["questions"] if q["question_type"] == "date")
        link = client.post(
            f"/api/v1/projects/{project['id']}/questionnaire-links",
            json={"expires_in_days": 7, "preferred_language": "mr"},
        ).json()
        token = link["url"].rsplit("/", 1)[-1]
        public_view = client.get(f"/api/v1/public/questionnaires/{token}")
        assert public_view.json()["translation_status"] == "unavailable"
        submitted = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "translation-outage-answer"},
            json={
                "client_name": "Mina",
                "language_code": "mr",
                "answers": [
                    {"question_id": date_question["id"], "value": "१५ फेब्रुवारी २०२७", "note": ""}
                ],
            },
        )
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["updated_requirement_count"] == 0
        answers = client.get(f"/api/v1/projects/{project['id']}/questionnaire-responses").json()[0][
            "answers"
        ]
        answer = next(item for item in answers if item["question_id"] == date_question["id"])
        assert answer["answer_text"] == "१५ फेब्रुवारी २०२७"
        assert answer["translated_text"] is None
        assert answer["translation_status"] == "pending"
        brief = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        launch_date = next(item for item in brief["requirements"] if item["category"] == "timeline")
        assert launch_date["status"] == "missing"


def test_client_payment_answer_expands_requirements_architecture_and_followup_questions(
    monkeypatch,
):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {"project_type": "e-commerce", "overview": "A pottery shop.",
                 "requirements": [{"title": "Online pottery store", "status": "confirmed",
                                   "evidence": [{"quote": "online store that sells pottery"}]}]}
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Pottery store payments"}).json()
        analyzed = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "I want an online store that sells pottery and handmade cups."},
        )
        assert analyzed.status_code == 200
        questions = analyzed.json()["brief"]["open_questions"]
        payment_question = next(q for q in questions if "How should customers pay" in q["text"])
        share = client.post(
            f"/api/v1/projects/{project['id']}/questionnaire-links",
            json={"expires_in_days": 7},
        ).json()
        token = share["url"].rsplit("/", 1)[-1]
        response = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "online-payment-choice"},
            json={
                "client_name": "Sam",
                "answers": [{"question_id": payment_question["id"], "value": "online", "note": ""}],
            },
        )
        assert response.status_code == 200, response.text

        brief = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        payment_children = {
            item["title"]: item
            for item in brief["requirements"]
            if "online_payments" in item["parent_capability_keys"]
        }
        assert set(payment_children) == {
            "Accepted payment methods",
            "Payment failure handling",
            "Refund handling",
        }
        assert all(item["applicability"] == "applicable" for item in payment_children.values())
        assert any(
            question["text"]
            in {
                "Which ways should customers be able to pay online?",
                "If an online payment does not go through, what should customers be able to do?",
                "How should customers request a refund if an order needs to be returned?",
            }
            for question in brief["open_questions"]
        )
        graph = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        assert any(
            node["label"] == "Payment processing"
            and node["status"] == "awaiting_clarification"
            and node["review_status"] == "proposed"
            for node in graph["nodes"]
        )
        payment = next(node for node in graph["nodes"] if node["label"] == "Payment processing")
        assert any(
            root["state"] == "active"
            and root["requirement_id"] == payment_children["Accepted payment methods"]["id"]
            and payment["id"] in root["direct_component_ids"]
            for root in graph["blocker_roots"]
        )


def test_client_manual_editing_answer_activates_adaptive_sticker_questions(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "mobile application",
                    "requirements": [
                        {
                    "title": "Sticker creation",
                    "status": "confirmed",
                    "evidence": [{"quote": "create stickers"}],
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Sticker editing decisions"}).json()
        analyzed = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "I want a mobile app where people can create stickers."},
        )
        assert analyzed.status_code == 200
        editing_question = next(
            question
            for question in analyzed.json()["brief"]["open_questions"]
            if question["text"] == "How should people create or customize their images or stickers?"
        )
        link = client.post(
            f"/api/v1/projects/{project['id']}/questionnaire-links",
            json={"expires_in_days": 7},
        ).json()
        token = link["url"].rsplit("/", 1)[-1]
        answer = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "manual-sticker-editing"},
            json={
                "client_name": "Alex",
                "answers": [
                    {
                    "question_id": editing_question["id"],
                    "value": "manual_editing",
                    "note": "",
                    }
                ],
            },
        )
        assert answer.status_code == 200, answer.text
        brief = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        children = {
            item["title"]: item
            for item in brief["requirements"]
            if "manual_image_editing" in item["parent_capability_keys"]
        }
        assert set(children) == {"Sticker editing tools", "Saving created stickers"}
        assert all(item["applicability"] == "applicable" for item in children.values())
        assert any(
            question["text"] == "What should people be able to change when they edit a sticker?"
            for question in brief["open_questions"]
        ) or any(
            question["text"]
            == "After someone finishes a sticker, where should they be able to find it?"
            for question in brief["open_questions"]
        )


def test_public_scope_approval_records_client_decision_and_becomes_stale(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "overview": "A simple bakery site.",
                    "requirements": [
                        {
                            "title": "Bakery website",
                            "status": "confirmed",
                            "evidence": [{"quote": "bakery website"}],
                        }
                    ],
                "deliverables": [{"title": "Website", "evidence": [{"quote": "website"}]}],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Bakery approval"}).json()
        assert (
            client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "I need a bakery website."},
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/v1/projects/{project['id']}/brief",
                json={"edited_text": "Bakery website scope for review."},
            ).status_code
            == 200
        )
        approval_link = client.post(
            f"/api/v1/projects/{project['id']}/approval-links", json={"expires_in_days": 7}
        )
        assert approval_link.status_code == 201
        token = approval_link.json()["url"].rsplit("/", 1)[-1]
        reviewed = client.get(f"/api/v1/public/approvals/{token}")
        assert reviewed.status_code == 200
        assert reviewed.json()["requirements"][0]["title"] == "Bakery website"
        assert reviewed.json()["edited_text"] == "Bakery website scope for review."
        approved = client.post(
            f"/api/v1/public/approvals/{token}",
            headers={"Idempotency-Key": "approval-1"},
            json={"client_name": "Sam", "decision": "approved", "comment": "Looks right."},
        )
        assert approved.status_code == 201
        replay = client.post(
            f"/api/v1/public/approvals/{token}",
            headers={"Idempotency-Key": "approval-1"},
            json={"client_name": "Sam", "decision": "approved", "comment": "Looks right."},
        )
        assert replay.status_code == 201
        assert replay.json()["approval_id"] == approved.json()["approval_id"]
        readiness = client.get(f"/api/v1/projects/{project['id']}/readiness").json()
        assert readiness["current_scope_approval"] == "approved"
        client.patch(
            f"/api/v1/projects/{project['id']}/brief", json={"edited_text": "Updated scope text"}
        )
        readiness = client.get(f"/api/v1/projects/{project['id']}/readiness").json()
        assert readiness["current_scope_approval"] == "stale"


def test_end_to_end_developer_client_approval_workflow(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                "project_type": "mobile app",
                "overview": "A mobile app for making and sharing stickers.",
                "objective": "Create and share stickers.",
                "requirements": [
                        {
                            "title": "Sticker creation",
                            "status": "confirmed",
                            "evidence": [{"quote": "creating stickers"}],
                        },
                        {
                            "title": "Share stickers on WhatsApp",
                            "status": "confirmed",
                            "evidence": [{"quote": "sharing them on WhatsApp"}],
                        },
                ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Sticker creator"}).json()
        analysis = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={
                "source_text": "I want a mobile app for creating stickers and sharing them on WhatsApp."
            },
        )
        assert analysis.status_code == 200
        assert all(
            item["evidence"]
            for item in analysis.json()["brief"]["requirements"]
            if item["status"] == "confirmed"
        )
        graph = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        labels = [
            node["label"].casefold() for node in graph["nodes"] if node["type"] == "component"
        ]
        assert any("mobile" in label or "image" in label or "sharing" in label for label in labels)
        assert not any("payment" in label or "authentication" in label for label in labels)

        questions = client.get(f"/api/v1/projects/{project['id']}/questionnaire-draft").json()[
            "questions"
        ]
        platform = next(item for item in questions if "Android phones" in str(item["options"]))
        questionnaire_link = client.post(
            f"/api/v1/projects/{project['id']}/questionnaire-links", json={"expires_in_days": 7}
        ).json()
        questionnaire_token = questionnaire_link["url"].rsplit("/", 1)[-1]
        public_questions = client.get(f"/api/v1/public/questionnaires/{questionnaire_token}").json()
        assert all("internal_intent" not in question for question in public_questions["questions"])
        answers = client.post(
            f"/api/v1/public/questionnaires/{questionnaire_token}/responses",
            headers={"Idempotency-Key": "sticker-platform-answer"},
            json={
                "client_name": "Alex",
                "answers": [
                    {
                        "question_id": platform["id"],
                        "value": "android",
                        "display_text": "Android phones",
                        "note": "",
                    }
                ],
            },
        )
        assert answers.status_code == 200
        graph_after_answer = client.get(f"/api/v1/projects/{project['id']}/architecture").json()
        assert graph_after_answer["nodes"]
        current_brief = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        platform_requirement = next(
            item
            for item in current_brief["requirements"]
            if item["title"] == "Supported mobile platforms"
        )
        assert platform_requirement["status"] == "confirmed"
        assert platform_requirement["evidence"][-1]["quote"] == "Android phones"

        edited_brief = client.patch(
            f"/api/v1/projects/{project['id']}/brief",
            json={
                "edited_text": "# Sticker creator\n\nAndroid app; manual sticker creation and WhatsApp sharing."
            },
        )
        assert edited_brief.status_code == 200
        approval_link = client.post(
            f"/api/v1/projects/{project['id']}/approval-links", json={"expires_in_days": 7}
        ).json()
        approval_token = approval_link["url"].rsplit("/", 1)[-1]
        review = client.get(f"/api/v1/public/approvals/{approval_token}").json()
        assert review["project_name"] == "Sticker creator"
        assert any(item["title"] == "Supported mobile platforms" for item in review["requirements"])
        decision = client.post(
            f"/api/v1/public/approvals/{approval_token}",
            headers={"Idempotency-Key": "sticker-scope-approved"},
            json={
                "client_name": "Alex",
                "decision": "approved",
                "comment": "Approved for the first version.",
            },
        )
        assert decision.status_code == 201
        readiness = client.get(f"/api/v1/projects/{project['id']}/readiness").json()
        assert readiness["current_scope_approval"] == "approved"
        assert readiness["category_readiness"]
        assert (
            client.get(f"/api/v1/projects/{project['id']}/brief")
            .json()["edited_text"]
            .startswith("# Sticker creator")
        )


def test_registry_normalization_preserves_a_legacy_requirement_identity(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "project_type": "ecommerce",
                    "requirements": [
                        {
                            "title": "Online payments",
                            "category": "payments",
                            "status": "confirmed",
                            "evidence": [{"quote": "online payments"}],
                        }
                    ],
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Legacy payment identity"}).json()
        db = TestingSession()
        legacy = Requirement(
            project_id=project["id"],
            identity_key="online payments",
            title="Online payments",
            category="payments",
            status="unclear",
        )
        db.add(legacy)
        db.commit()
        legacy_id = legacy.id
        db.close()

        response = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "The client needs online payments at launch."},
        )
        assert response.status_code == 200
        matches = [
            item
            for item in response.json()["brief"]["requirements"]
            if item["title"] == "Online payments"
        ]
        assert len(matches) == 1
        assert matches[0]["id"] == legacy_id


def test_reanalysis_preserves_manual_state_evidence_and_cache_draft_isolation(monkeypatch):
    async def fake_analysis(source_text):
        if "initial" in source_text:
            data = {
                "overview": "Initial",
                "requirements": [
                    {
                        "title": "Online payments",
                        "status": "confirmed",
                        "evidence": [{"quote": "online payments"}],
                    }
                ],
            }
        else:
            data = {
                "overview": "Follow-up",
                "requirements": [
                    {
                        "title": "Online payments",
                        "status": "confirmed",
                        "evidence": [{"quote": "payment processing"}],
                    },
                    {"title": "Launch date", "status": "missing"},
                ],
                "questions": [{"text": "When will it launch?", "related_titles": ["Launch date"]}],
            }
        return AnalysisCandidate.model_validate(data), "test-model", 10, 5, 1

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "State integrity"}).json()
        path = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(
            path, json={"source_text": "The initial request includes online payments."}
        ).json()
        payment = first["brief"]["requirements"][0]
        req_id = payment["id"]
        assert (
            client.patch(
                f"/api/v1/requirements/{req_id}",
                json={"title": "Client-approved payments", "status": "confirmed"},
            ).status_code
            == 200
        )
        second = client.post(
            path, json={"source_text": "A follow-up now specifies payment processing."}
        )
        assert second.status_code == 200
        requirements = second.json()["brief"]["requirements"]
        payment = next(item for item in requirements if item["id"] == req_id)
        assert payment["title"] == "Client-approved payments"
        assert len(payment["evidence"]) == 2
        launch = next(item for item in requirements if item["title"] == "Timeline")
        assert any(
            question["related_requirement_ids"] == [launch["id"]]
            for question in second.json()["brief"]["open_questions"]
        )

        from app.models import AnalysisCache

        cache_db = TestingSession()
        cache_before = [
            row.result.copy()
            for row in cache_db.query(AnalysisCache).filter_by(project_id=project["id"]).all()
        ]
        cache_db.close()
        saved = client.patch(
            f"/api/v1/projects/{project['id']}/brief", json={"edited_text": "My independent draft"}
        )
        assert saved.status_code == 200
        assert saved.json()["draft_revision"] == 1
        brief = client.get(f"/api/v1/projects/{project['id']}/brief").json()
        assert brief["edited_text"] == "My independent draft"
        assert (
            brief["requirements"]
            == client.post(
                path, json={"source_text": "A follow-up now specifies payment processing."}
            ).json()["brief"]["requirements"]
        )
        assert (
            client.post(
                path, json={"source_text": "A follow-up now specifies payment processing."}
            ).json()["cache_hit"]
            is True
        )
        cache_db = TestingSession()
        cache_after = [
            row.result.copy()
            for row in cache_db.query(AnalysisCache).filter_by(project_id=project["id"]).all()
        ]
        cache_db.close()
        assert cache_before == cache_after


def test_unsupported_candidate_is_reviewed_and_negation_is_preserved(monkeypatch):
    async def fake_analysis(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "requirements": [
                        {
                            "title": "Stripe payments",
                            "status": "confirmed",
                            "evidence": [{"quote": "not present in source"}],
                        },
                        {
                            "title": "Online payments",
                            "status": "confirmed",
                            "evidence": [{"quote": "do not want online payments"}],
                        },
                    ]
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Negation review"}).json()
        response = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "We do not want online payments in the first release."},
        )
        assert response.status_code == 200
        brief = response.json()["brief"]
        assert all(item["title"] != "Stripe payments" for item in brief["requirements"])
        assert any(item["title"] == "Stripe payments" for item in brief["review_items"])
        payment = brief["requirements"][0]
        assert payment["disposition"] == "excluded"


def test_analysis_provider_failure_does_not_change_existing_requirements(monkeypatch):
    async def successful(_source_text):
        return (
            AnalysisCandidate.model_validate(
                {
                    "requirements": [
                        {
                            "title": "User accounts",
                            "status": "confirmed",
                            "evidence": [{"quote": "user accounts"}],
                        }
                    ]
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", successful)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Rollback preservation"}).json()
        path = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(
            path, json={"source_text": "The system needs user accounts for customers."}
        ).json()
        before = first["brief"]["requirements"]

        async def failure(_source_text):
            from app.ai.provider import ProviderFailure

            raise ProviderFailure(
                "provider returned 403", public_detail="Gemini access needs attention."
            )

        monkeypatch.setattr("app.main.analyze_with_gemini", failure)
        failed = client.post(path, json={"source_text": "A new source says the app needs reports."})
        assert failed.status_code == 502
        assert failed.json()["detail"] == "Gemini access needs attention."
        after = client.get(f"/api/v1/projects/{project['id']}/brief").json()["requirements"]
        assert after == before


def test_analysis_deadline_returns_clear_504_and_preserves_source(monkeypatch):
    import asyncio

    from app.models import Source

    async def delayed_analysis(_source_text):
        await asyncio.sleep(0.2)

    monkeypatch.setattr(main_module, "ANALYSIS_REQUEST_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(main_module, "analyze_with_gemini", delayed_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Timed analysis"}).json()
        response = client.post(
            f"/api/v1/projects/{project['id']}/analyses",
            json={"source_text": "A small website for a local repair shop."},
        )
        assert response.status_code == 504
        assert "60-second limit" in response.json()["detail"]
        with TestingSession() as db:
            saved = db.scalar(select(Source).where(Source.project_id == project["id"]))
            assert saved is not None
            assert saved.original_text == "A small website for a local repair shop."


def test_cross_source_conflict_requires_review_until_a_person_resolves_it(monkeypatch):
    async def fake_analysis(source_text):
        quote = "subscriptions" if "first" in source_text else "do not include subscriptions"
        return (
            AnalysisCandidate.model_validate(
                {
                    "requirements": [
                        {
                            "title": "Subscriptions",
                            "status": "confirmed",
                            "decision_owner": "developer",
                            "evidence": [{"quote": quote}],
                        }
                    ]
                }
            ),
            "test-model",
            1,
            1,
            1,
        )

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Scope conflict"}).json()
        path = f"/api/v1/projects/{project['id']}/analyses"
        first = client.post(
            path, json={"source_text": "The first message includes subscriptions."}
        ).json()
        requirement_id = next(
            item["id"]
            for item in first["brief"]["requirements"]
            if item["title"] == "Subscriptions"
        )
        conflict_brief = client.post(
            path, json={"source_text": "The follow-up says do not include subscriptions."}
        ).json()["brief"]
        conflict = next(
            item for item in conflict_brief["requirements"] if item["title"] == "Subscriptions"
        )
        assert conflict["id"] == requirement_id
        assert conflict["status"] == "unclear"
        assert conflict["review_state"] == "required"
        assert conflict["conflicts"]
        still_open_brief = client.post(
            path, json={"source_text": "The follow-up says do not include subscriptions."}
        ).json()["brief"]
        still_open = next(
            item for item in still_open_brief["requirements"] if item["id"] == requirement_id
        )
        assert still_open["review_state"] == "required"
        review = client.get(f"/api/v1/projects/{project['id']}/decision-conflicts").json()
        conflict_id = next(c["id"] for c in review["conflicts"] if c["requirement_id"] == requirement_id)
        response = client.post(
            f"/api/v1/projects/{project['id']}/decision-conflicts/{conflict_id}/review",
            json={"revision": review["revision"], "action": "previous"},
        )
        assert response.status_code == 200, response.text
        resolved = next(r for r in client.get(f"/api/v1/projects/{project['id']}/brief").json()["requirements"]
                        if r["id"] == requirement_id)
        assert resolved["review_state"] == "clear"
        assert resolved["disposition"] == "included"


def test_equivalent_questions_for_one_decision_are_not_published_twice(monkeypatch):
    async def fake_analysis(_source_text):
        return AnalysisCandidate.model_validate({
            "requirements": [{"title": "Invitation responsibility", "kind": "decision", "status": "missing", "decision_owner": "client"}],
            "questions": [
                {"text": "Who should be allowed to invite colleagues?", "related_titles": ["Invitation responsibility"]},
                {"text": "Which people may add someone to the workspace?", "related_titles": ["Invitation responsibility"]},
            ],
        }), "test-model", 0, 0, 0

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Invitation deduplication"}).json()
        result = client.post(f"/api/v1/projects/{project['id']}/analyses", json={"source_text": "Researchers collect shared notes and invite colleagues."})
        assert result.status_code == 200
        questions = client.get(f"/api/v1/projects/{project['id']}/questionnaire-draft").json()["questions"]
        standard = [q for q in questions if "budget" in q["text"].casefold() or "ready for" in q["text"].casefold()]
        project_questions = [q for q in questions if q not in standard]
        assert len(project_questions) == 1
        assert len(project_questions[0]["related_requirement_ids"]) == 1
        assert len(standard) == 2


def test_answered_platform_stays_resolved_after_cached_and_new_source_analysis(monkeypatch):
    async def fake_analysis(_source_text):
        return AnalysisCandidate.model_validate({"project_type": "mobile app", "requirements": [{
            "title": "Sticker creation", "status": "confirmed", "evidence": [{"quote": "create stickers"}],
        }]}), "test-model", 0, 0, 0

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Resolved platform lifecycle"}).json()
        base = f"/api/v1/projects/{project['id']}"
        source = "People create stickers in a mobile app."
        assert client.post(base + "/analyses", json={"source_text": source}).status_code == 200
        draft = client.get(base + "/questionnaire-draft").json()
        question = next(q for q in draft["questions"] if "Android" in q["text"])
        requirement_id = question["related_requirement_ids"][0]
        link = client.post(base + "/questionnaire-links", json={"expires_in_days": 1})
        assert link.status_code == 201
        token = link.json()["url"].rstrip("/").split("/")[-1]
        submitted = client.post(f"/api/v1/public/questionnaires/{token}/responses", headers={"Idempotency-Key": "platform-lifecycle"}, json={"answers": [{"question_id": question["id"], "value": "android"}]})
        assert submitted.status_code == 200
        for text in (source, "People create stickers in a mobile app. Add more editing tools."):
            analyzed = client.post(base + "/analyses", json={"source_text": text})
            assert analyzed.status_code == 200
            requirement = next(r for r in analyzed.json()["brief"]["requirements"] if r["id"] == requirement_id)
            assert requirement["status"] == "confirmed"
            assert requirement["canonical_value"] == "android"
            questions = client.get(base + "/questionnaire-draft").json()["questions"]
            assert not any(requirement_id in q["related_requirement_ids"] for q in questions)


def test_answer_refill_keeps_questionnaire_bounded_and_avoids_duplicate_rows(monkeypatch):
    titles = [
        "Invitation permission", "Export formats", "Cancellation policy", "Retention duration",
        "Brand assets", "Content owner", "Approval responsibility", "Recovery behavior",
        "Data deletion", "Import formats", "Member removal", "Search behavior",
        "Booking capacity", "Confirmation process", "Failed operation behavior",
    ]
    async def fake_analysis(_source_text):
        return AnalysisCandidate.model_validate({
            "requirements": [{"title": title, "kind": "decision", "status": "missing"} for title in titles],
            "questions": [{"text": f"What should we establish about {title.lower()}?", "related_titles": [title]} for title in titles],
        }), "test-model", 0, 0, 0

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Bounded question refill"}).json()
        base = f"/api/v1/projects/{project['id']}"
        result = client.post(base + "/analyses", json={"source_text": "We need to clarify several independent product decisions."})
        assert result.status_code == 200
        initial = client.get(base + "/questionnaire-draft").json()["questions"]
        standard = [q for q in initial if "budget" in q["text"].casefold() or "ready for" in q["text"].casefold()]
        project_specific = [q for q in initial if q not in standard]
        assert len(project_specific) == len(titles)
        assert project_specific
        assert len(standard) == 2
        with TestingSession() as db:
            analysis = db.scalar(
                select(AnalysisRun)
                .where(AnalysisRun.project_id == project["id"])
                .order_by(AnalysisRun.created_at.desc())
            )
            assert len(analysis.result["question_backlog"]) == len(titles) + 2
        req_id = initial[0]["related_requirement_ids"][0]
        backlog = next(r for r in result.json()["brief"]["requirements"] if r["title"] == "Recovery behavior")
        promoted = client.patch(f"/api/v1/requirements/{backlog["id"]}", json={"importance": "critical"})
        assert promoted.status_code == 200
        assert len(client.get(base + "/questionnaire-draft").json()["questions"]) <= 22
        changed = client.patch(f"/api/v1/requirements/{req_id}", json={"disposition": "excluded"})
        assert changed.status_code == 200
        refreshed = client.get(base + "/questionnaire-draft").json()["questions"]
        assert len(refreshed) <= 22
        assert not any(req_id in q["related_requirement_ids"] for q in refreshed)
        assert len({tuple(q["related_requirement_ids"]) for q in refreshed}) == len(refreshed)


def test_question_rewording_keeps_identity_for_the_same_decision(monkeypatch):
    async def fake_analysis(source_text):
        wording = (
            "Who should maintain the public catalogue?"
            if "first" in source_text
            else "Who will keep the public catalogue up to date?"
        )
        return AnalysisCandidate.model_validate({
            "requirements": [{
                "title": "Catalogue maintenance responsibility",
                "status": "missing",
                "kind": "decision",
                "importance": "high",
            }],
            "questions": [{
                "text": wording,
                "related_titles": ["Catalogue maintenance responsibility"],
                "internal_intent": "Who maintains the catalogue?" if "first" in source_text else "Who updates catalogue content?",
                "question_type": "short_text",
            }],
        }), "test-model", 0, 0, 0

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    async def fake_gap(*_args):
        return AnalysisCandidate(), "test-model", 0, 0, 0, 1

    monkeypatch.setattr("app.main.investigate_gaps_with_gemini", fake_gap)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Question decision identity"}).json()
        base = f"/api/v1/projects/{project['id']}"
        first = client.post(base + "/analyses", json={"source_text": "The first note is incomplete."})
        assert first.status_code == 200, first.text
        first_questions = client.get(base + "/questionnaire-draft").json()["questions"]
        first_question = next(q for q in first_questions if "catalogue" in q["text"].casefold())
        second = client.post(base + "/analyses", json={"source_text": "A second source adds detail."})
        assert second.status_code == 200, second.text
        questions = client.get(base + "/questionnaire-draft").json()["questions"]
        catalogue_question = next(q for q in questions if "catalogue" in q["text"].casefold())
        assert catalogue_question["id"] == first_question["id"]
        assert catalogue_question["text"] == "Who will keep the public catalogue up to date?"


@pytest.mark.parametrize(('answer', 'expected_title', 'forbidden_title'), [
    ('existing_materials', 'Brand asset usage', 'Identity design deliverable'),
    ('new_identity', 'Identity design deliverable', 'Brand asset usage'),
    ('simple_design', None, 'Brand asset usage'),
    ('undecided', None, 'Brand asset usage'),
])
def test_design_direction_answers_activate_only_the_relevant_followup(monkeypatch, answer, expected_title, forbidden_title):
    async def fake_analysis(_source_text):
        return AnalysisCandidate.model_validate({'requirements': [{
            'title': 'Brand direction', 'kind': 'decision', 'status': 'missing',
            'description': 'Clarify whether the public website follows existing materials or needs separate identity work.',
            'category': 'brand', 'importance': 'high',
        }]}), 'test-model', 0, 0, 0

    monkeypatch.setattr('app.main.analyze_with_gemini', fake_analysis)
    with TestClient(app) as client:
        project = client.post('/api/v1/projects', json={'name': 'Design direction branches'}).json()
        base = f"/api/v1/projects/{project['id']}"
        analyzed = client.post(base + '/analyses', json={'source_text': 'We need a public website for our small business.'})
        assert analyzed.status_code == 200, analyzed.text
        draft = client.get(base + '/questionnaire-draft').json()
        brief = client.get(base + '/brief').json()
        brand_direction = next(r for r in brief['requirements'] if r['title'] == 'Brand direction')
        question = next(q for q in draft['questions']
                        if brand_direction['id'] in q['related_requirement_ids'])
        req_id = brand_direction['id']
        link = client.post(base + '/questionnaire-links', json={'expires_in_days': 1})
        assert link.status_code == 201
        token = link.json()['url'].rstrip('/').split('/')[-1]
        submitted = client.post(f'/api/v1/public/questionnaires/{token}/responses', headers={'Idempotency-Key': 'brand-' + answer}, json={'answers': [{'question_id': question['id'], 'value': answer}]})
        assert submitted.status_code == 200
        brief = client.get(base + '/brief').json()
        active = [r for r in brief['requirements'] if r['applicability'] == 'applicable']
        assert forbidden_title not in {r['title'] for r in active}
        if expected_title:
            assert expected_title in {r['title'] for r in active}
        questions = client.get(base + '/questionnaire-draft').json()['questions']
        assert len(questions) <= 12
        if answer == 'undecided':
            assert next(r for r in active if r['id'] == req_id)['status'] == 'unclear'
        else:
            assert not any(req_id in q['related_requirement_ids'] for q in questions)
        # Reanalysis of the original incomplete source must preserve the choice.
        repeated = client.post(base + '/analyses', json={'source_text': 'We need a public website for our small business.'})
        assert repeated.status_code == 200
        resolved = next(r for r in repeated.json()['brief']['requirements'] if r['id'] == req_id)
        assert resolved['canonical_value'] == (None if answer == 'undecided' else answer)
        assert resolved['status'] == ('unclear' if answer == 'undecided' else 'confirmed')


def test_generic_mobile_app_publishes_visual_direction_when_unspecified(monkeypatch):
    async def fake_analysis(_source_text):
        return AnalysisCandidate.model_validate({
            'project_type': 'mobile application',
            'requirements': [{
                'title': 'Manage grooming visits',
                'description': 'Manage home visits and customer notes.',
                'status': 'confirmed',
                'kind': 'requirement',
                'evidence': [{'quote': 'manage home visits and customer notes.'}],
            }],
        }), 'test-model', 0, 0, 0

    async def no_supplemental(_source_text, candidate, _context):
        return candidate, {'status': 'test-disabled', 'target_count': 0, 'provider_requests': 0}, 0, 0, 0

    monkeypatch.setattr('app.main.analyze_with_gemini', fake_analysis)
    monkeypatch.setattr('app.main._run_targeted_gap_investigation', no_supplemental)
    with TestClient(app) as client:
        project = client.post('/api/v1/projects', json={'name': 'Grooming scheduler'}).json()
        base = f"/api/v1/projects/{project['id']}"
        analyzed = client.post(base + '/analyses', json={
            'source_text': 'I need a mobile app for pet groomers to manage home visits and customer notes.'
        })
        assert analyzed.status_code == 200, analyzed.text
        draft = client.get(base + '/questionnaire-draft').json()
        direction = next(q for q in draft['questions'] if q['internal_intent'] == 'brand direction')
        assert direction['question_type'] == 'single_choice'
        link = client.post(base + '/questionnaire-links', json={'expires_in_days': 1})
        assert link.status_code == 201
        token = link.json()['url'].rstrip('/').split('/')[-1]
        public = client.get(f'/api/v1/public/questionnaires/{token}')
        assert public.status_code == 200
        assert any(q['id'] == direction['id'] for q in public.json()['questions'])
        submitted = client.post(
            f'/api/v1/public/questionnaires/{token}/responses',
            headers={'Idempotency-Key': 'mobile-app-design-direction'},
            json={'answers': [{'question_id': direction['id'], 'value': 'simple_design'}]},
        )
        assert submitted.status_code == 200
        brief = client.get(base + '/brief').json()
        resolved = next(r for r in brief['requirements'] if r['title'] == 'Brand direction')
        assert resolved['status'] == 'confirmed'
        assert resolved['canonical_value'] == 'simple_design'


def test_written_client_answer_resolves_target_and_creates_contextual_followup(monkeypatch):
    from app.services.answer_intelligence import AnswerAnalysis, AnswerDecision
    async def fake_analysis(_source_text):
        return AnalysisCandidate.model_validate({"requirements": [{
            "title": "Brand direction",
            "description": "Clarify whether to use supplied brand assets, include identity work, or keep the design simple.",
            "category": "design",
            "status": "missing",
            "kind": "decision",
            "importance": "high",
        }]}), "test-model", 0, 0, 0

    async def fake_gap(source_text, _candidate, gaps, _project_context):
        if not any(item.get("gap_type") == "client_answer_interpretation" for item in gaps):
            return AnalysisCandidate(), "test-model", 0, 0, 0, 1
        assert source_text == "We have a mascot and logo."
        return AnalysisCandidate.model_validate({
            "requirements": [
                {
                    "title": "Brand direction",
                    "description": "Use the bakery's existing mascot and logo.",
                    "category": "design",
                    "status": "confirmed",
                    "kind": "decision",
                    "canonical_value": "existing_materials",
                    "evidence": [{"quote": "We have a mascot and logo."}],
                },
                {
                    "title": "Brand asset usage",
                    "description": "Which supplied identity assets should appear on the website and where.",
                    "category": "design",
                    "status": "missing",
                    "kind": "decision",
                    "importance": "high",
                    "decision_owner": "client",
                },
            ],
            "questions": [{
                "text": "Which logo and mascot files should we use, and where should each appear?",
                "why_it_matters": "This tells the designer which supplied materials to follow on the site.",
                "priority": "high",
                "related_titles": ["Brand asset usage"],
                "internal_intent": "brand_asset_usage",
                "question_type": "long_text",
            }],
        }), "test-model", 0, 0, 0, 1

    monkeypatch.setattr("app.main.analyze_with_gemini", fake_analysis)
    monkeypatch.setattr("app.main.investigate_gaps_with_gemini", fake_gap)
    async def interpret(targets):
        target = targets[0]
        candidate, *_ = await fake_gap(target["answer"], None, [{"gap_type": "client_answer_interpretation"}], {})
        return AnswerAnalysis(
            decisions=[AnswerDecision(question_id=target["question_id"],
                requirement_id=target["requirement_id"], status="resolved",
                answer_quote=target["answer"], description="Use the existing mascot and logo.")],
            new_requirements=candidate.requirements[1:], new_questions=candidate.questions,
        )
    monkeypatch.setattr("app.services.answer_intelligence.interpret_answers", interpret)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Written brand clarification"}).json()
        base = f"/api/v1/projects/{project['id']}"
        analyzed = client.post(base + "/analyses", json={"source_text": "We need a bakery website."})
        assert analyzed.status_code == 200, analyzed.text
        draft = client.get(base + "/questionnaire-draft").json()
        direction_id = next(
            item["id"] for item in analyzed.json()["brief"]["requirements"]
            if item["title"] == "Brand direction"
        )
        question = next(
            item for item in draft["questions"]
            if direction_id in item["related_requirement_ids"]
        )
        link = client.post(base + "/questionnaire-links", json={"expires_in_days": 7})
        token = link.json()["url"].rstrip("/").split("/")[-1]
        submitted = client.post(
            f"/api/v1/public/questionnaires/{token}/responses",
            headers={"Idempotency-Key": "written-brand-followup"},
            json={"answers": [{"question_id": question["id"], "value": None, "note": "We have a mascot and logo."}]},
        )
        assert submitted.status_code == 200, submitted.text
        brief = client.get(base + "/brief").json()
        direction = next(item for item in brief["requirements"] if item["id"] == direction_id)
        assert direction["status"] == "confirmed"
        assert direction["canonical_value"] is None
        assert any(item["title"] == "Brand asset usage" for item in brief["requirements"])
        next_draft = client.get(base + "/questionnaire-draft").json()
        asset = next(r for r in brief["requirements"] if r["title"] == "Brand asset usage")
        if asset["applicability"] == "applicable":
            assert any(item["text"] == "Which logo and mascot files should we use, and where should each appear?"
                       for item in next_draft["questions"])
        else:
            assert not any(asset["id"] in item["related_requirement_ids"] for item in next_draft["questions"])


def test_adaptive_submission_persists_answer_validation(monkeypatch):
    async def analyze(_source_text):
        return AnalysisCandidate.model_validate({
            "project_type": "website",
            "requirements": [{"title": "Bakery website", "status": "confirmed",
                              "evidence": [{"quote": "bakery website"}]}],
        }), "test-model", 1, 1, 1

    monkeypatch.setattr(main_module, "analyze_with_gemini", analyze)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Adaptive submission"}).json()
        base = f"/api/v1/projects/{project['id']}"
        analyzed = client.post(base + "/analyses", json={"source_text": "I need a bakery website."})
        assert analyzed.status_code == 200, analyzed.text
        link = client.post(base + "/questionnaire-links", json={"expires_in_days": 7})
        assert link.status_code == 201, link.text
        token = link.json()["url"].rstrip("/").split("/")[-1]
        endpoint = f"/api/v1/public/questionnaires/{token}/adaptive-session"
        response = client.get(endpoint)
        assert response.status_code == 200, response.text
        session = response.json()
        for iteration in range(12):
            for question in session["questions"]:
                if question["id"] not in session["unanswered_ids"]:
                    continue
                options = question.get("options", [])
                value = options[0]["value"] if options else "The client will provide the details."
                if question["question_type"] == "multiple_choice" and options:
                    value = [value]
                elif question["question_type"] == "number":
                    value = "100"
                elif question["question_type"] == "date":
                    value = "2027-01-01"
                saved = client.post(endpoint + "/answers", json={
                    "revision": session["revision"], "mutation_id": f"test-{iteration}-{question['id']}",
                    "question_id": question["id"], "value": value, "note": "",
                })
                assert saved.status_code == 200, saved.text
                session = saved.json()
            checked = client.post(endpoint + "/check", json={"revision": session["revision"]})
            assert checked.status_code == 200, checked.text
            session = checked.json()
            if session["clarification_check"]["status"] == "ready":
                break
        assert session["clarification_check"]["status"] == "ready"
        submitted = client.post(endpoint + "/submit", headers={"Idempotency-Key": "adaptive-validation-test"},
                                json={"revision": session["revision"], "client_name": "Test"})
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["submitted"] is True
        responses = client.get(base + "/questionnaire-responses")
        assert responses.status_code == 200
        assert responses.json()[0]["answers"]
        assert all("validation_result" in answer for answer in responses.json()[0]["answers"])


def test_adaptive_session_localizes_all_questions_in_selected_language(monkeypatch):
    from app.services.adaptive_questioning import routes as adaptive_routes

    async def analyze(_source_text):
        return AnalysisCandidate.model_validate({
            "project_type": "website",
            "requirements": [{"title": "Online cake orders", "status": "missing"}],
        }), "test-model", 1, 1, 1

    localization_calls = []

    async def localize(_db, _project_id, questions, language):
        localization_calls.append((language, [q["id"] for q in questions]))

    def cached(_db, _project_id, questions, language):
        assert language == "hi"
        result = {}
        for question in questions:
            for field in ("text", "help_text", "validation_hint"):
                if question.get(field):
                    result[(question["id"], field)] = "हिंदी: " + question[field]
            for index, option in enumerate(question.get("options", [])):
                result[(question["id"], f"option:{index}")] = "हिंदी: " + option["label"]
        return result

    monkeypatch.setattr(main_module, "analyze_with_gemini", analyze)
    monkeypatch.setattr(adaptive_routes, "localize_reevaluation", localize)
    monkeypatch.setattr(adaptive_routes, "cached_localizations", cached)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "Hindi adaptive session"}).json()
        base = f"/api/v1/projects/{project['id']}"
        assert client.post(base + "/analyses", json={
            "source_text": "I need a website for my bakery.",
        }).status_code == 200
        link = client.post(base + "/questionnaire-links", json={
            "expires_in_days": 7, "preferred_language": "hi",
        })
        assert link.status_code == 201, link.text
        token = link.json()["url"].rstrip("/").split("/")[-1]
        response = client.get(
            f"/api/v1/public/questionnaires/{token}/adaptive-session?language_code=hi"
        )
        assert response.status_code == 200, response.text
        session = response.json()
        assert localization_calls and localization_calls[0][0] == "hi"
        assert set(localization_calls[0][1]) == {q["id"] for q in session["questions"]}
        assert session["translation_status"] == "translated"
        assert all(q["text"].startswith("हिंदी: ") for q in session["questions"])
        assert all(
            option["value"] == original["value"]
            for q in session["questions"] for option, original in zip(
                q.get("options", []),
                next(item for item in client.get(base + "/questionnaire-draft").json()["questions"]
                     if item["id"] == q["id"]).get("options", []),
                strict=True,
            )
        )

from fastapi.testclient import TestClient

from translation import api as translation_api


def test_translation_api_requires_service_key(monkeypatch):
    monkeypatch.setenv("TRANSLATION_SERVICE_API_KEY", "test-secret")
    monkeypatch.setattr(
        translation_api.provider, "availability", lambda: {"available": True}
    )
    client = TestClient(translation_api.app)

    assert client.get("/health").status_code == 401
    response = client.get("/health", headers={"Authorization": "Bearer test-secret"})
    assert response.status_code == 200
    assert response.json()["model_version"] == translation_api.MODEL_VERSION


def test_translation_api_passes_batch_to_the_pinned_provider(monkeypatch):
    monkeypatch.setenv("TRANSLATION_SERVICE_API_KEY", "test-secret")
    calls = []
    monkeypatch.setattr(
        translation_api.provider,
        "translate_batch",
        lambda texts, source, target: calls.append((texts, source, target)) or [
            "नमस्ते", "धन्यवाद"
        ],
    )
    client = TestClient(translation_api.app)

    response = client.post(
        "/v1/translate",
        headers={"Authorization": "Bearer test-secret"},
        json={
            "texts": ["Hello", "Thank you"],
            "source_language": "en",
            "target_language": "hi",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "translations": ["नमस्ते", "धन्यवाद"],
        "model_version": translation_api.MODEL_VERSION,
    }
    assert calls == [(["Hello", "Thank you"], "en", "hi")]


def test_translation_api_rejects_oversized_batch_before_inference(monkeypatch):
    monkeypatch.setenv("TRANSLATION_SERVICE_API_KEY", "test-secret")
    client = TestClient(translation_api.app)
    response = client.post(
        "/v1/translate",
        headers={"Authorization": "Bearer test-secret"},
        json={
            "texts": ["question"] * 129,
            "source_language": "en",
            "target_language": "hi",
        },
    )
    assert response.status_code == 422

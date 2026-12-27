from fastapi.testclient import TestClient

from translation import api as translation_api


def test_cpu_service_keeps_questionnaire_model_batches_isolated():
    assert translation_api.provider.max_batch_items == 1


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
            "नमस्ते" if texts[0] == "Hello" else "धन्यवाद"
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
    assert calls == [(["Hello"], "en", "hi"), (["Thank you"], "en", "hi")]


def test_translation_api_isolates_item_failures_in_a_partial_batch(monkeypatch):
    monkeypatch.setenv("TRANSLATION_SERVICE_API_KEY", "test-secret")
    calls = []

    def translate_one(texts, source, target):
        calls.append((texts, source, target))
        if texts[0] == "bad item":
            raise translation_api.TranslationError("Model output was withheld.")
        return [f"translated:{texts[0]}"]

    monkeypatch.setattr(translation_api.provider, "translate_batch", translate_one)
    response = TestClient(translation_api.app).post(
        "/v1/translate",
        headers={"Authorization": "Bearer test-secret"},
        json={
            "texts": ["first", "bad item", "last"],
            "source_language": "en",
            "target_language": "hi",
        },
    )

    assert response.status_code == 200
    assert response.json()["translations"] == ["translated:first", None, "translated:last"]
    assert [call[0] for call in calls] == [["first"], ["bad item"], ["last"]]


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

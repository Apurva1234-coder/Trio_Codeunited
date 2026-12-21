import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.main as main_module
from app.ai import provider as ai_provider
from app.translation.languages import LANGUAGES, normalize_language_code
from app.translation.provider import TranslationUnavailable
from app.translation.service import _protect_terms, _restore_terms


def test_initial_language_registry_and_normalization():
    assert set(LANGUAGES) == {"en", "hi", "mr", "bn", "ta", "te"}
    assert LANGUAGES["mr"].model_code == "mar_Deva"
    assert normalize_language_code("te-IN") == "te"
    try:
        normalize_language_code("fr")
    except ValueError as error:
        assert "Unsupported" in str(error)
    else:
        raise AssertionError("Unsupported language was accepted")


def test_protected_brand_and_project_terms_can_repeat():
    original = "BriefReady uses UPI, then UPI again; the BriefReady name stays unchanged."
    masked, protected = _protect_terms(original, "BriefReady")
    assert "UPI" not in masked
    assert "BriefReady" not in masked
    assert len(protected) == 4
    assert _restore_terms(masked, protected) == original


def test_public_translation_requests_have_a_bounded_process_limit():
    request = SimpleNamespace(client=SimpleNamespace(host="translation-rate-test"))
    for _ in range(10):
        main_module._enforce_translation_request_limit(request, "answer")
    with pytest.raises(HTTPException) as error:
        main_module._enforce_translation_request_limit(request, "answer")
    assert error.value.status_code == 429
    assert error.value.headers["Retry-After"] == "60"


def test_indic_provider_fails_explicitly_without_optional_runtime(monkeypatch):
    import builtins

    original_import = builtins.__import__

    def missing_translation_import(name, *args, **kwargs):
        if name == "torch" or name.startswith(("IndicTransToolkit", "transformers")):
            raise ImportError("optional package missing")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_translation_import)
    from app.translation.provider import IndicTrans2Provider

    provider = IndicTrans2Provider("/missing/en-indic", "/missing/indic-en", "test-revision")
    assert provider.supports_direction("en", "te")
    assert provider.supports_direction("mr", "en")
    assert not provider.supports_direction("hi", "ta")
    assert provider.availability()["available"] is False
    try:
        provider.translate_batch(["hello"], "en", "hi")
    except TranslationUnavailable as error:
        assert "optional IndicTrans2 CPU runtime" in str(error)
    else:
        raise AssertionError("Missing translation dependencies did not fail safely")


def test_structured_output_validation_gets_one_bounded_retry(monkeypatch):
    calls = []

    class Models:
        def generate_content(self, **_kwargs):
            calls.append(1)
            valid = {
                "requirements": [], "goals": [], "workflows": [], "questions": [],
                "architecture_components": [], "capabilities": [],
            }
            candidate = (
                {**valid, "requirements": [{"title": "Launch date", "status": "not-a-valid-status"}]}
                if len(calls) == 1
                else {**valid, "overview": "A useful product."}
            )
            return SimpleNamespace(
                parsed=candidate,
                text="{}",
                usage_metadata=SimpleNamespace(prompt_token_count=2, candidates_token_count=3),
            )

    monkeypatch.setattr(
        ai_provider.genai, "Client", lambda **_kwargs: SimpleNamespace(models=Models())
    )
    monkeypatch.setattr(
        ai_provider,
        "get_settings",
        lambda: SimpleNamespace(
            gemini_api_key="test-key",
            gemini_default_model="test-lite",
            ai_request_timeout_ms=1000,
            ai_max_output_tokens=200,
            ai_max_retries=1,
        ),
    )

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(ai_provider.asyncio, "sleep", no_wait)
    result = asyncio.run(ai_provider.analyze_with_gemini_detailed("A synthetic request"))
    assert len(calls) == 2
    assert result[0].overview == "A useful product."
    assert result[1:4] == ("test-lite", 2, 3)
    assert result[5] == 2

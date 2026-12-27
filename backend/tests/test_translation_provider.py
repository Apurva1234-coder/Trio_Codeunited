import asyncio
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.main as main_module
from app.ai import provider as ai_provider
from app.translation.languages import LANGUAGES, normalize_language_code
from app.translation.provider import (
    RemoteIndicTrans2Provider,
    TranslationError,
    TranslationUnavailable,
)
from app.translation.service import (
    _protect_terms,
    _restore_terms,
    _standard_option_translation,
)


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


def test_protected_term_restoration_accepts_model_spacing_around_placeholder():
    from app.translation.service import _restore_terms

    assert _restore_terms("Initially only support [[ 9 0 0 ]] phones.", {"[[900]]": "Android"}) == (
        "Initially only support Android phones."
    )


def test_protected_term_restoration_still_rejects_missing_or_duplicate_placeholder():
    from app.translation.service import _restore_terms

    with pytest.raises(TranslationError, match="did not preserve"):
        _restore_terms("Initially only support phones.", {"[[900]]": "Android"})
    with pytest.raises(TranslationError, match="did not preserve"):
        _restore_terms("[[900]] and [[ 9 0 0 ]]", {"[[900]]": "Android"})


@pytest.mark.parametrize(
    ("label", "language", "expected"),
    [
        ("iOS only", "hi", "केवल iOS"),
        ("iOS only", "mr", "फक्त iOS"),
        ("iOS only", "bn", "শুধুমাত্র iOS"),
        ("iOS only", "ta", "iOS மட்டும்"),
        ("iOS only", "te", "iOS మాత్రమే"),
        ("Android only", "hi", "केवल Android"),
        ("Android only", "mr", "फक्त Android"),
        ("Android only", "bn", "শুধুমাত্র Android"),
        ("Android only", "ta", "Android மட்டும்"),
        ("Android only", "te", "Android మాత్రమే"),
        ("Both iOS and Android", "hi", "iOS और Android दोनों"),
        ("Both iOS and Android", "mr", "iOS आणि Android दोन्ही"),
        ("Both iOS and Android", "bn", "iOS এবং Android উভয়ই"),
        ("Both iOS and Android", "ta", "iOS மற்றும் Android இரண்டும்"),
        ("Both iOS and Android", "te", "iOS మరియు Android రెండూ"),
        ("Other", "hi", "अन्य"),
        ("Not sure yet", "mr", "अजून ठरलेले नाही"),
        ("I am not sure yet", "bn", "এখনও নিশ্চিত নই"),
        ("I'm not sure yet", "ta", "இன்னும் உறுதியாகத் தெரியவில்லை"),
        ("Something else", "te", "మరేదైనా"),
    ],
)
def test_standard_questionnaire_option_labels_keep_their_intent(label, language, expected):
    assert _standard_option_translation(label, language) == expected


def test_standard_option_translation_does_not_call_model_or_change_scope():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.database import Base
    from app.models import Project
    from app.translation.service import translate_project_texts

    class UnusedProvider:
        model_version = "test"

        def translate_batch(self, *_args):
            raise AssertionError("Canonical labels must use the deterministic locale map.")

    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        project = Project(name="Canonical options")
        db.add(project)
        db.flush()
        translated = translate_project_texts(
            db, project, ["Other", "Not sure yet"], "en", "hi", UnusedProvider()
        )
    engine.dispose()

    assert translated == ["अन्य", "अभी तय नहीं है"]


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


def test_indic_provider_uses_small_batches_and_never_silently_truncates():
    from app.translation.provider import IndicTrans2Provider, TranslationError

    class Inputs(dict):
        def __getitem__(self, key):
            if key == "input_ids":
                return SimpleNamespace(
                    shape=(len(super().__getitem__("input_ids_data")), super().__getitem__("token_count"))
                )
            return super().__getitem__(key)

    class Processor:
        def __init__(self):
            self.batch_sizes = []

        def preprocess_batch(self, texts, **_kwargs):
            self.batch_sizes.append(len(texts))
            return texts

        def postprocess_batch(self, texts, **_kwargs):
            return texts

    class Tokenizer:
        def __call__(self, texts, **kwargs):
            assert kwargs["truncation"] is False
            return Inputs(
                input_ids_data=texts,
                token_count=257 if any("long" in text for text in texts) else 8,
            )

        def batch_decode(self, generated, **_kwargs):
            return [f"translated-{row[1]}" for row in generated]

    class Model:
        generation_config = SimpleNamespace(eos_token_id=1)

        def generate(self, input_ids_data, **kwargs):
            assert kwargs["use_cache"] is True
            return [[0, index, 1] for index, _text in enumerate(input_ids_data)]

    provider = IndicTrans2Provider("unused-en-indic", "unused-indic-en", "test-pinned")
    processor = Processor()
    provider._processor = processor
    provider._tokenizer = Tokenizer()
    provider._model = Model()
    provider._torch = SimpleNamespace(inference_mode=nullcontext)
    provider._load = lambda *_args: None

    result = provider.translate_batch([f"q-{index}" for index in range(9)], "en", "hi")
    assert processor.batch_sizes == [4, 4, 1]
    assert len(result) == 9

    with pytest.raises(TranslationError, match="not truncated"):
        provider.translate_batch(["long question"], "en", "hi")


def test_empty_batch_does_not_load_translation_model():
    from app.translation.provider import IndicTrans2Provider

    provider = IndicTrans2Provider("unused-en-indic", "unused-indic-en", "test-pinned")
    provider._load = lambda *_args: (_ for _ in ()).throw(AssertionError("model should stay idle"))
    assert provider.translate_batch([], "en", "hi") == []


def test_provider_reuses_each_loaded_direction_without_eviction():
    from app.translation.provider import IndicTrans2Provider

    provider = IndicTrans2Provider("unused-en-indic", "unused-indic-en", "test-pinned")
    indic_en = (object(), object(), object(), object())
    en_indic = (object(), object(), object(), object())
    provider._loaded_models = {"indic-en": indic_en, "en-indic": en_indic}

    provider._load("mr", "en")
    assert provider._loaded_checkpoint == "indic-en"
    assert (provider._tokenizer, provider._model, provider._processor, provider._torch) == indic_en
    provider._load("en", "mr")
    assert provider._loaded_checkpoint == "en-indic"
    assert (provider._tokenizer, provider._model, provider._processor, provider._torch) == en_indic
    assert set(provider._loaded_models) == {"en-indic", "indic-en"}


def test_indic_provider_rejects_malformed_unicode_output():
    from app.translation.provider import IndicTrans2Provider, TranslationError

    class Inputs(dict):
        def __getitem__(self, key):
            if key == "input_ids":
                return SimpleNamespace(shape=(1, 4))
            return super().__getitem__(key)

    class Processor:
        def preprocess_batch(self, texts, **_kwargs):
            return texts

        def postprocess_batch(self, texts, **_kwargs):
            return texts

    class Tokenizer:
        def __call__(self, _texts, **_kwargs):
            return Inputs(input_ids=[[0, 1]])

        def batch_decode(self, _tokens, **_kwargs):
            return [r"work \ u093C"]

    class Model:
        generation_config = SimpleNamespace(eos_token_id=1)

        def generate(self, **_kwargs):
            return [[1]]

    provider = IndicTrans2Provider("unused-en-indic", "unused-indic-en", "test-pinned")
    provider._processor = Processor()
    provider._tokenizer = Tokenizer()
    provider._model = Model()
    provider._torch = SimpleNamespace(inference_mode=nullcontext)
    provider._load = lambda *_args: None

    with pytest.raises(TranslationError, match="malformed or repetitive"):
        provider.translate_batch(["question"], "mr", "en")


def test_provider_output_guard_rejects_repeated_punctuation():
    from app.translation.provider import _MALFORMED_OUTPUT

    assert _MALFORMED_OUTPUT.search("Other" + "." * 24)


def test_remote_provider_batches_authenticated_calls_and_checks_model_version(monkeypatch):
    import httpx

    requests = []

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def post(url, *, headers, json, timeout):
        requests.append((url, headers, json, timeout))
        return Response(
            {
                "translations": [f"translated:{text}" for text in json["texts"]],
                "model_version": "pinned-checkpoints-v1",
            }
        )

    monkeypatch.setattr(httpx, "post", post)
    remote = RemoteIndicTrans2Provider(
        "https://translation.example", "test-secret", "pinned-checkpoints-v1", max_batch_items=2
    )
    result = remote.translate_batch(["one", "two", "three"], "en", "hi")

    assert result == ["translated:one", "translated:two", "translated:three"]
    assert [call[2]["texts"] for call in requests] == [["one", "two"], ["three"]]
    assert all(call[1]["Authorization"] == "Bearer test-secret" for call in requests)
    assert all(call[3] == 180 for call in requests)


def test_remote_provider_preserves_partial_item_failures(monkeypatch):
    import httpx

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "translations": ["प्रश्न", None, "दोनों"],
                "model_version": "pinned-checkpoints-v1",
            }

    class ItemResponse(Response):
        def __init__(self, texts):
            self.texts = texts

        def json(self):
            values = {"question": "प्रश्न", "uncertain": None, "both": "दोनों"}
            return {
                "translations": [values[text] for text in self.texts],
                "model_version": "pinned-checkpoints-v1",
            }

    monkeypatch.setattr(
        httpx, "post", lambda _url, *, json, **_kwargs: ItemResponse(json["texts"])
    )
    remote = RemoteIndicTrans2Provider(
        "https://translation.example", "test-secret", "pinned-checkpoints-v1"
    )

    assert remote.translate_batch(["question", "uncertain", "both"], "en", "hi") == [
        "प्रश्न", None, "दोनों"
    ]
    with pytest.raises(TranslationError, match="could not translate"):
        remote.translate("uncertain", "en", "hi")


def test_remote_provider_rejects_model_version_mismatch(monkeypatch):
    import httpx

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"translations": ["bonjour"], "model_version": "different-model"}

    monkeypatch.setattr(httpx, "post", lambda *_args, **_kwargs: Response())
    remote = RemoteIndicTrans2Provider(
        "https://translation.example", "test-secret", "pinned-checkpoints-v1"
    )
    with pytest.raises(TranslationError, match="version did not match"):
        remote.translate_batch(["hello"], "en", "hi")


def test_remote_configuration_uses_no_local_model_runtime():
    import importlib.util
    import sys

    from app.translation.provider import configured_provider

    remote = configured_provider(
        SimpleNamespace(
            translation_provider="remote_indictrans2",
            translation_model_version="pinned-checkpoints-v1",
            translation_service_url="https://translation.example",
            translation_service_api_key="test-secret",
            translation_request_timeout_seconds=180,
        )
    )

    assert isinstance(remote, RemoteIndicTrans2Provider)
    assert remote.supports_direction("en", "te")
    assert remote.supports_direction("mr", "en")
    assert not remote.supports_direction("hi", "ta")
    if importlib.util.find_spec("torch") is None:
        assert "torch" not in sys.modules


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

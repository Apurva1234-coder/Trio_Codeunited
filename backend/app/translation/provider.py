from __future__ import annotations

import importlib.util
import re
from functools import lru_cache
from pathlib import Path
from threading import RLock
from typing import Protocol

import httpx

from app.translation.languages import LANGUAGES, normalize_language_code

_MALFORMED_OUTPUT = re.compile(r"\\\s*u[0-9a-fA-F]{4}|\.{12,}|…{6,}")


class TranslationError(RuntimeError):
    """Translation failed or returned output that cannot be trusted."""


class TranslationUnavailable(TranslationError):
    """No usable translation model is configured or available."""


class TranslationProvider(Protocol):
    @property
    def model_version(self) -> str: ...

    def translate_batch(
        self, texts: list[str], source_language: str, target_language: str
    ) -> list[str | None]: ...

    def translate(self, text: str, source_language: str, target_language: str) -> str: ...

    def supports_direction(self, source_language: str, target_language: str) -> bool: ...

    def availability(self) -> dict[str, str | bool | None]: ...


class IdentityProvider:
    model_version = "identity-v1"

    def translate_batch(
        self, texts: list[str], source_language: str, target_language: str
    ) -> list[str]:
        if source_language != target_language:
            raise TranslationUnavailable("The identity provider only supports same-language text.")
        return list(texts)

    def translate(self, text: str, source_language: str, target_language: str) -> str:
        return self.translate_batch([text], source_language, target_language)[0]

    def supports_direction(self, source_language: str, target_language: str) -> bool:
        return source_language == target_language

    def availability(self) -> dict[str, str | bool | None]:
        return {
            "available": True,
            "provider": "identity",
            "model_version": self.model_version,
            "reason": None,
        }


class UnavailableProvider:
    model_version = "disabled"

    def translate_batch(
        self, texts: list[str], source_language: str, target_language: str
    ) -> list[str]:
        raise TranslationUnavailable("The questionnaire translation model is unavailable.")

    def translate(self, text: str, source_language: str, target_language: str) -> str:
        return self.translate_batch([text], source_language, target_language)[0]

    def supports_direction(self, source_language: str, target_language: str) -> bool:
        return False

    def availability(self) -> dict[str, str | bool | None]:
        return {
            "available": False,
            "provider": "disabled",
            "model_version": self.model_version,
            "reason": "Translation is disabled.",
        }


class IndicTrans2Provider:
    """Lazy, CPU-first HF adapter for locally provisioned IndicTrans2 checkpoints.

    Model files must be downloaded and reviewed during image preparation. Runtime
    downloads are disabled; this avoids unpinned code or checkpoint changes.
    """

    def __init__(
        self,
        en_indic_path: str,
        indic_en_path: str,
        model_version: str,
        max_sequence_length: int = 256,
        max_batch_items: int = 4,
    ):
        self.en_indic_path = en_indic_path
        self.indic_en_path = indic_en_path
        self._model_version = model_version
        self.max_sequence_length = max_sequence_length
        self.max_batch_items = max_batch_items
        self._lock = RLock()
        self._loaded_checkpoint: str | None = None
        self._loaded_models: dict[str, tuple[object, object, object, object]] = {}
        self._tokenizer = None
        self._model = None
        self._processor = None
        self._torch = None

    @property
    def model_version(self) -> str:
        return self._model_version

    def supports_direction(self, source_language: str, target_language: str) -> bool:
        try:
            source = normalize_language_code(source_language)
            target = normalize_language_code(target_language)
        except ValueError:
            return False
        return source != target and (source == "en" or target == "en")

    def availability(self) -> dict[str, str | bool | None]:
        runtime_available = all(
            importlib.util.find_spec(module) is not None
            for module in ("torch", "transformers", "IndicTransToolkit")
        )
        checkpoints_available = bool(
            self.en_indic_path
            and self.indic_en_path
            and Path(self.en_indic_path).is_dir()
            and Path(self.indic_en_path).is_dir()
        )
        return {
            "available": runtime_available and checkpoints_available,
            "provider": "indictrans2",
            "model_version": self.model_version,
            "reason": None
            if runtime_available and checkpoints_available
            else "Optional runtime or pinned local checkpoints are unavailable.",
        }

    def _load(self, source_language: str, target_language: str) -> None:
        checkpoint = "en-indic" if source_language == "en" else "indic-en"
        if checkpoint in self._loaded_models:
            self._tokenizer, self._model, self._processor, self._torch = self._loaded_models[
                checkpoint
            ]
            self._loaded_checkpoint = checkpoint
            return

        try:
            import torch
            try:
                from IndicTransToolkit import IndicProcessor
            except ImportError:
                from IndicTransToolkit.IndicTransToolkit import IndicProcessor
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
        except ImportError as exc:
            raise TranslationUnavailable(
                "Install the optional IndicTrans2 CPU runtime to enable translations."
            ) from exc

        model_path = self.en_indic_path if source_language == "en" else self.indic_en_path
        if not model_path:
            raise TranslationUnavailable(
                "The required IndicTrans2 checkpoint path is not configured."
            )
        try:
            self._tokenizer = AutoTokenizer.from_pretrained(
                model_path, trust_remote_code=True, local_files_only=True
            )
            self._model = AutoModelForSeq2SeqLM.from_pretrained(
                model_path, trust_remote_code=True, local_files_only=True
            ).to("cpu")
            self._model.eval()
            self._processor = IndicProcessor(inference=True)
            self._torch = torch
            self._loaded_checkpoint = checkpoint
            self._loaded_models[checkpoint] = (
                self._tokenizer,
                self._model,
                self._processor,
                self._torch,
            )
        except Exception as exc:  # model-loading details may include private mounted paths
            self._model = None
            self._tokenizer = None
            self._processor = None
            self._loaded_checkpoint = None
            raise TranslationUnavailable(
                "The configured IndicTrans2 checkpoint could not be loaded."
            ) from exc

    def translate_batch(
        self, texts: list[str], source_language: str, target_language: str
    ) -> list[str]:
        source_language = normalize_language_code(source_language)
        target_language = normalize_language_code(target_language)
        if source_language == target_language:
            return list(texts)
        if not texts:
            return []
        if source_language != "en" and target_language != "en":
            raise TranslationUnavailable(
                "IndicTrans2 translation uses English as its pivot language."
            )
        source_code = LANGUAGES[source_language].model_code
        target_code = LANGUAGES[target_language].model_code
        with self._lock:
            self._load(source_language, target_language)
            try:
                if self.max_batch_items < 1:
                    raise TranslationError("The configured translation batch size must be positive.")
                outputs: list[str] = []
                for offset in range(0, len(texts), self.max_batch_items):
                    chunk = texts[offset : offset + self.max_batch_items]
                    processed = self._processor.preprocess_batch(
                        chunk,
                        src_lang=source_code,
                        tgt_lang=target_code,
                        visualize=False,
                    )
                    inputs = self._tokenizer(
                        processed,
                        truncation=False,
                        padding="longest",
                        return_tensors="pt",
                        return_attention_mask=True,
                    )
                    input_length = int(inputs["input_ids"].shape[1])
                    if input_length > self.max_sequence_length:
                        raise TranslationError(
                            "A question exceeds the IndicTrans2 input limit; it was not truncated."
                        )
                    with self._torch.inference_mode():
                        generated = self._model.generate(
                            **inputs,
                            use_cache=True,
                            min_length=0,
                            max_length=self.max_sequence_length,
                            num_beams=5,
                            num_return_sequences=1,
                        )
                    eos_ids = self._model.generation_config.eos_token_id
                    if eos_ids is not None:
                        eos_set = {eos_ids} if isinstance(eos_ids, int) else set(eos_ids)
                        if any(not any(int(token) in eos_set for token in row) for row in generated):
                            raise TranslationError(
                                "IndicTrans2 reached its output limit before finishing a translation."
                            )
                    decoded = self._tokenizer.batch_decode(
                        generated,
                        skip_special_tokens=True,
                        clean_up_tokenization_spaces=True,
                    )
                    translated = self._processor.postprocess_batch(decoded, lang=target_code)
                    if len(translated) != len(chunk) or any(not item.strip() for item in translated):
                        raise TranslationError(
                            "IndicTrans2 returned an empty or incomplete translation batch."
                        )
                    if any(_MALFORMED_OUTPUT.search(item) for item in translated):
                        raise TranslationError(
                            "IndicTrans2 returned malformed or repetitive text; the translation was withheld."
                        )
                    outputs.extend(translated)
                return outputs
            except TranslationError:
                raise
            except Exception as exc:
                raise TranslationError("IndicTrans2 could not translate this batch.") from exc

    def translate(self, text: str, source_language: str, target_language: str) -> str:
        return self.translate_batch([text], source_language, target_language)[0]


class RemoteIndicTrans2Provider:
    """Authenticated adapter for a separately hosted IndicTrans2 service."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_version: str,
        timeout_seconds: int = 180,
        max_batch_items: int = 64,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._model_version = model_version
        self.timeout_seconds = timeout_seconds
        self.max_batch_items = max_batch_items

    @property
    def model_version(self) -> str:
        return self._model_version

    def supports_direction(self, source_language: str, target_language: str) -> bool:
        try:
            source = normalize_language_code(source_language)
            target = normalize_language_code(target_language)
        except ValueError:
            return False
        return source != target and (source == "en" or target == "en")

    def availability(self) -> dict[str, str | bool | None]:
        try:
            response = httpx.get(
                f"{self.base_url}/health",
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=min(self.timeout_seconds, 10),
            )
            response.raise_for_status()
            health = response.json()
            available = (
                health.get("status") == "ok"
                and health.get("model_version") == self.model_version
            )
            reason = None if available else "The remote translation service is not ready."
        except (httpx.HTTPError, ValueError):
            available = False
            reason = "The remote translation service could not be reached."
        return {
            "available": available,
            "provider": "remote_indictrans2",
            "model_version": self.model_version,
            "reason": reason,
        }

    def translate_batch(
        self, texts: list[str], source_language: str, target_language: str
    ) -> list[str | None]:
        source = normalize_language_code(source_language)
        target = normalize_language_code(target_language)
        if source == target:
            return list(texts)
        if not self.supports_direction(source, target):
            raise TranslationUnavailable(
                "IndicTrans2 translation uses English as its pivot language."
            )
        if not texts:
            return []
        if self.max_batch_items < 1:
            raise TranslationError("The configured translation batch size must be positive.")

        translations: list[str] = []
        for offset in range(0, len(texts), self.max_batch_items):
            chunk = texts[offset : offset + self.max_batch_items]
            try:
                response = httpx.post(
                    f"{self.base_url}/v1/translate",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "texts": chunk,
                        "source_language": source,
                        "target_language": target,
                    },
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise TranslationError(
                    "The remote translation service could not complete the request."
                ) from exc

            if not isinstance(payload, dict) or payload.get("model_version") != self.model_version:
                raise TranslationError("The remote translation model version did not match.")
            output = payload.get("translations")
            if (
                not isinstance(output, list)
                or len(output) != len(chunk)
                or any(
                    item is not None and (not isinstance(item, str) or not item.strip())
                    for item in output
                )
            ):
                raise TranslationError("The remote translation service returned an incomplete batch.")
            translations.extend(output)
        return translations

    def translate(self, text: str, source_language: str, target_language: str) -> str:
        translated = self.translate_batch([text], source_language, target_language)[0]
        if translated is None:
            raise TranslationError("The remote translation service could not translate this text.")
        return translated


def configured_provider(settings) -> TranslationProvider:
    if settings.translation_provider == "indictrans2":
        if not settings.translation_model_version:
            raise TranslationUnavailable(
                "Set TRANSLATION_MODEL_VERSION to the pinned checkpoint revision."
            )
        return _cached_indic_provider(
            en_indic_path=settings.translation_en_indic_model_path,
            indic_en_path=settings.translation_indic_en_model_path,
            model_version=settings.translation_model_version,
        )
    if settings.translation_provider == "remote_indictrans2":
        if not settings.translation_model_version:
            raise TranslationUnavailable("Set TRANSLATION_MODEL_VERSION for the remote provider.")
        if not settings.translation_service_url or not settings.translation_service_api_key:
            raise TranslationUnavailable(
                "Set TRANSLATION_SERVICE_URL and TRANSLATION_SERVICE_API_KEY."
            )
        return RemoteIndicTrans2Provider(
            base_url=settings.translation_service_url,
            api_key=settings.translation_service_api_key,
            model_version=settings.translation_model_version,
            timeout_seconds=settings.translation_request_timeout_seconds,
        )
    if settings.translation_provider == "identity":
        return IdentityProvider()
    return UnavailableProvider()


@lru_cache(maxsize=1)
def _cached_indic_provider(
    en_indic_path: str | None,
    indic_en_path: str | None,
    model_version: str,
) -> IndicTrans2Provider:
    return IndicTrans2Provider(
        en_indic_path=en_indic_path or "",
        indic_en_path=indic_en_path or "",
        model_version=model_version,
    )

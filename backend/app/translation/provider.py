from __future__ import annotations

import gc
import importlib.util
from functools import lru_cache
from pathlib import Path
from threading import RLock
from typing import Protocol

from app.translation.languages import LANGUAGES, normalize_language_code


class TranslationError(RuntimeError):
    """Translation failed or returned output that cannot be trusted."""


class TranslationUnavailable(TranslationError):
    """No usable translation model is configured or available."""


class TranslationProvider(Protocol):
    @property
    def model_version(self) -> str: ...

    def translate_batch(
        self, texts: list[str], source_language: str, target_language: str
    ) -> list[str]: ...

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
        max_output_tokens: int = 256,
    ):
        self.en_indic_path = en_indic_path
        self.indic_en_path = indic_en_path
        self._model_version = model_version
        self.max_output_tokens = max_output_tokens
        self._lock = RLock()
        self._loaded_checkpoint: str | None = None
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
        if checkpoint == self._loaded_checkpoint:
            return
        if self._loaded_checkpoint is not None:
            self._model = None
            self._tokenizer = None
            self._processor = None
            gc.collect()

        try:
            import torch
            from IndicTransToolkit import IndicProcessor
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
        if source_language != "en" and target_language != "en":
            raise TranslationUnavailable(
                "IndicTrans2 translation uses English as its pivot language."
            )
        source_code = LANGUAGES[source_language].model_code
        target_code = LANGUAGES[target_language].model_code
        with self._lock:
            self._load(source_language, target_language)
            try:
                processed = self._processor.preprocess_batch(
                    texts, src_lang=source_code, tgt_lang=target_code
                )
                inputs = self._tokenizer(
                    processed,
                    truncation=True,
                    padding="longest",
                    return_tensors="pt",
                    return_attention_mask=True,
                )
                with self._torch.inference_mode():
                    generated = self._model.generate(
                        **inputs,
                        use_cache=True,
                        min_length=0,
                        max_new_tokens=self.max_output_tokens,
                        num_beams=5,
                        num_return_sequences=1,
                    )
                decoded = self._tokenizer.batch_decode(
                    generated,
                    skip_special_tokens=True,
                    clean_up_tokenization_spaces=True,
                )
                return self._processor.postprocess_batch(decoded, lang=target_code)
            except TranslationError:
                raise
            except Exception as exc:
                raise TranslationError("IndicTrans2 could not translate this batch.") from exc

    def translate(self, text: str, source_language: str, target_language: str) -> str:
        return self.translate_batch([text], source_language, target_language)[0]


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

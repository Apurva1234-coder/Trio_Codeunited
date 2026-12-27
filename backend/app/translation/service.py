from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import perf_counter

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Project, TranslationCache
from app.translation.languages import normalize_language_code
from app.translation.provider import TranslationError, TranslationProvider

PREPROCESSING_VERSION = "protect-terms-v2"
TERMINOLOGY_VERSION = "briefready-v1"
MAX_TEXT_CHARACTERS = 2_000
# Public questionnaire output is submitted as one logical batch. The provider
# splits this into much smaller inference batches to bound CPU/RAM use.
MAX_BATCH_ITEMS = 512
PROJECT_CACHE_LIMIT = 2_000
CACHE_TTL_DAYS = 180

_PROTECTED_TERMS = ("WhatsApp", "PayPal", "Google", "Android", "UPI", "Visa", "iOS")
_STANDARD_OPTION_LABELS = {
    "ios only": {
        "hi": "केवल iOS",
        "mr": "फक्त iOS",
        "bn": "শুধুমাত্র iOS",
        "ta": "iOS மட்டும்",
        "te": "iOS మాత్రమే",
    },
    "android only": {
        "hi": "केवल Android",
        "mr": "फक्त Android",
        "bn": "শুধুমাত্র Android",
        "ta": "Android மட்டும்",
        "te": "Android మాత్రమే",
    },
    "both ios and android": {
        "hi": "iOS और Android दोनों",
        "mr": "iOS आणि Android दोन्ही",
        "bn": "iOS এবং Android উভয়ই",
        "ta": "iOS மற்றும் Android இரண்டும்",
        "te": "iOS మరియు Android రెండూ",
    },
    "other": {
        "hi": "अन्य",
        "mr": "इतर",
        "bn": "অন্যান্য",
        "ta": "மற்றவை",
        "te": "ఇతర",
    },
    "something else": {
        "hi": "कुछ और",
        "mr": "काहीतरी वेगळे",
        "bn": "অন্য কিছু",
        "ta": "வேறு ஏதாவது",
        "te": "మరేదైనా",
    },
    "not sure yet": {
        "hi": "अभी तय नहीं है",
        "mr": "अजून ठरलेले नाही",
        "bn": "এখনও নিশ্চিত নই",
        "ta": "இன்னும் உறுதியாகத் தெரியவில்லை",
        "te": "ఇంకా ఖచ్చితంగా తెలియదు",
    },
    "i am not sure yet": {
        "hi": "अभी तय नहीं है",
        "mr": "अजून ठरलेले नाही",
        "bn": "এখনও নিশ্চিত নই",
        "ta": "இன்னும் உறுதியாகத் தெரியவில்லை",
        "te": "ఇంకా ఖచ్చితంగా తెలియదు",
    },
    "i'm not sure yet": {
        "hi": "अभी तय नहीं है",
        "mr": "अजून ठरलेले नाही",
        "bn": "এখনও নিশ্চিত নই",
        "ta": "இன்னும் உறுதியாகத் தெரியவில்லை",
        "te": "ఇంకా ఖచ్చితంగా తెలియదు",
    },
}
_PROTECTED_PATTERN = re.compile(
    r"https?://[^\s]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|"
    r"(?:\+?\d[\d .()-]{7,}\d)|"
    r"(?:₹|\$|€|£)\s?\d[\d,.]*|"
    r"\b\d{1,4}[/-]\d{1,2}[/-]\d{1,4}\b|"
    + "|".join(r"(?<!\w)" + re.escape(term) + r"(?!\w)" for term in _PROTECTED_TERMS),
    re.IGNORECASE,
)


def _standard_option_translation(text: str, target_language: str) -> str | None:
    """Translate a few canonical questionnaire labels without model inference."""
    return _STANDARD_OPTION_LABELS.get(_normalise_text(text).casefold(), {}).get(target_language)


def _normalise_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()


def _protect_terms(text: str, project_name: str) -> tuple[str, dict[str, str]]:
    pattern = _PROTECTED_PATTERN
    name = project_name.strip()
    if len(name) >= 2 and re.search(re.escape(name), text, flags=re.IGNORECASE):
        pattern = re.compile(
            f"(?:{re.escape(name)})|(?:{_PROTECTED_PATTERN.pattern})", _PROTECTED_PATTERN.flags
        )
    replacements: dict[str, str] = {}
    sequence = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal sequence
        # Numeric bracket markers survive IndicTrans2's translation of token
        # text; alphabetic placeholders such as <ID900> can be transliterated.
        placeholder = f"[[{900 + sequence}]]"
        while placeholder in text or placeholder in replacements:
            sequence += 1
            placeholder = f"[[{900 + sequence}]]"
        sequence += 1
        replacements[placeholder] = match.group(0)
        return placeholder

    output = pattern.sub(replace, text)
    if not replacements:
        return text, {}
    return output, replacements


def _restore_terms(text: str, replacements: dict[str, str]) -> str:
    result = text
    for placeholder, original in replacements.items():
        if placeholder.startswith("[[") and placeholder.endswith("]]" ):
            marker_body = placeholder[2:-2]
            marker = re.compile(
                r"\[\[\s*"
                + r"\s*".join(re.escape(character) for character in marker_body)
                + r"\s*\]\]",
                re.IGNORECASE,
            )
        else:
            marker_body = placeholder[1:-1]
            marker = re.compile(
                r"<\s*"
                + r"\s*".join(re.escape(character) for character in marker_body)
                + r"\s*>",
                re.IGNORECASE,
            )
        if len(marker.findall(result)) != 1:
            raise TranslationError("The translation did not preserve a protected term.")
        result = marker.sub(lambda _match, term=original: term, result, count=1)
    return result


def _cache_key(
    text: str,
    source_language: str,
    target_language: str,
    model_version: str,
    project_name: str,
) -> tuple[str, str, str]:
    normalised = _normalise_text(text)
    source_hash = sha256(normalised.encode("utf-8")).hexdigest()
    terminology_hash = sha256(f"{TERMINOLOGY_VERSION}\0{project_name.strip()}".encode()).hexdigest()
    full_key = f"{source_hash}\0{source_language}\0{target_language}\0{model_version}\0{PREPROCESSING_VERSION}\0{terminology_hash}"
    return sha256(full_key.encode("utf-8")).hexdigest(), source_hash, terminology_hash


def translate_project_texts(
    db: Session,
    project: Project,
    texts: list[str],
    source_language: str,
    target_language: str,
    provider: TranslationProvider,
    *,
    allow_partial: bool = False,
    max_text_characters: int = MAX_TEXT_CHARACTERS,
) -> list[str] | list[str | None]:
    source_language = normalize_language_code(source_language)
    target_language = normalize_language_code(target_language)
    if len(texts) > MAX_BATCH_ITEMS:
        raise TranslationError("The translation batch is too large.")
    normalised_texts = [_normalise_text(text) for text in texts]
    if any(len(text) > max_text_characters for text in normalised_texts):
        raise TranslationError("A translation text exceeds the supported length.")
    if source_language == target_language:
        return normalised_texts

    standard_labels = {
        index: translated
        for index, text in enumerate(normalised_texts)
        if (translated := _standard_option_translation(text, target_language)) is not None
    } if source_language == "en" else {}

    keys = [
        _cache_key(text, source_language, target_language, provider.model_version, project.name)
        for text in normalised_texts
    ]
    cached: dict[str, str] = {}
    now = datetime.now(UTC)
    for cache_key, _, _ in {
        keys[index] for index in range(len(keys)) if index not in standard_labels
    }:
        row = db.scalar(
            select(TranslationCache).where(
                TranslationCache.project_id == project.id,
                TranslationCache.cache_key == cache_key,
                TranslationCache.created_at >= datetime.now(UTC) - timedelta(days=CACHE_TTL_DAYS),
            )
        )
        if row:
            cached[cache_key] = row.translated_text
            row.hit_count += 1
            row.last_used_at = now

    missing_indices = [
        index
        for index, (key, _, _) in enumerate(keys)
        if index not in standard_labels and key not in cached
    ]
    unique_missing: dict[str, int] = {}
    for index in missing_indices:
        unique_missing.setdefault(keys[index][0], index)
    if unique_missing:
        masked_texts: list[str] = []
        term_maps: list[dict[str, str]] = []
        for key, index in unique_missing.items():
            del key
            masked, term_map = _protect_terms(normalised_texts[index], project.name)
            masked_texts.append(masked)
            term_maps.append(term_map)
        started = perf_counter()
        try:
            outputs = provider.translate_batch(masked_texts, source_language, target_language)
        except TranslationError:
            if not allow_partial:
                raise
            outputs = [None] * len(masked_texts)
        inference_latency_ms = round((perf_counter() - started) * 1000)
        if len(outputs) != len(masked_texts):
            if not allow_partial:
                raise TranslationError("The translation provider returned an incomplete batch.")
            outputs = [
                *outputs[: len(masked_texts)],
                *([None] * max(0, len(masked_texts) - len(outputs))),
            ]
        now = datetime.now(UTC)
        for (cache_key, source_hash, terminology_hash), output, term_map in zip(
            (keys[index] for index in unique_missing.values()), outputs, term_maps, strict=True
        ):
            if output is None:
                if not allow_partial:
                    raise TranslationError("The translation provider could not translate every text.")
                continue
            try:
                translated = _restore_terms(_normalise_text(output), term_map)
            except TranslationError:
                if allow_partial:
                    continue
                raise
            if not translated:
                raise TranslationError("The translation provider returned empty text.")
            row = TranslationCache(
                project_id=project.id,
                cache_key=cache_key,
                source_hash=source_hash,
                source_language=source_language,
                target_language=target_language,
                model_version=provider.model_version,
                preprocessing_version=PREPROCESSING_VERSION,
                terminology_version=f"{TERMINOLOGY_VERSION}:{terminology_hash}",
                translated_text=translated,
                inference_latency_ms=inference_latency_ms,
                created_at=now,
                last_used_at=now,
            )
            try:
                with db.begin_nested():
                    db.add(row)
                    db.flush()
            except IntegrityError:
                existing = db.scalar(
                    select(TranslationCache).where(
                        TranslationCache.project_id == project.id,
                        TranslationCache.cache_key == cache_key,
                    )
                )
                if not existing:
                    raise
                translated = existing.translated_text
            cached[cache_key] = translated
        _prune_project_cache(db, project.id)
    if allow_partial:
        return [
            standard_labels.get(index, cached.get(key[0]))
            for index, key in enumerate(keys)
        ]
    return [
        standard_labels[index] if index in standard_labels else cached[key[0]]
        for index, key in enumerate(keys)
    ]


def _prune_project_cache(db: Session, project_id: str) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=CACHE_TTL_DAYS)
    db.execute(
        delete(TranslationCache).where(
            TranslationCache.project_id == project_id,
            TranslationCache.created_at < cutoff,
        )
    )
    excess_ids = db.scalars(
        select(TranslationCache.id)
        .where(TranslationCache.project_id == project_id)
        .order_by(TranslationCache.last_used_at.desc())
        .offset(PROJECT_CACHE_LIMIT)
    ).all()
    if excess_ids:
        db.execute(delete(TranslationCache).where(TranslationCache.id.in_(excess_ids)))

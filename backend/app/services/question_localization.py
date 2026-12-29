"""Generate client-facing reevaluation wording in the selected language.

Canonical question text and option values remain unchanged for reconciliation.
Localized display strings are cached per project, source text and language.
"""
import hashlib
import re
from datetime import UTC, datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.ai.provider import ProviderFailure, ProviderNotConfigured, generate_intelligence_json
from app.models import TranslationCache
from app.translation.languages import LANGUAGES, normalize_language_code

VERSION = "gemini-question-localization-v1"
LANGUAGE_NAMES = {
    "hi": "Hindi", "mr": "Marathi", "bn": "Bengali",
    "ta": "Tamil", "te": "Telugu",
}
SCRIPT = {
    "hi": r"[\u0900-\u097f]", "mr": r"[\u0900-\u097f]",
    "bn": r"[\u0980-\u09ff]", "ta": r"[\u0b80-\u0bff]",
    "te": r"[\u0c00-\u0c7f]",
}


class LocalizedItem(BaseModel):
    id: str
    text: str = Field(min_length=1, max_length=4000)


class LocalizedBatch(BaseModel):
    items: list[LocalizedItem] = Field(max_length=48)


def _key(text: str, language: str) -> str:
    return hashlib.sha256(f"{VERSION}\0{language}\0{text}".encode()).hexdigest()


def _fields(questions):
    for q in questions:
        for field in ("text", "help_text", "validation_hint"):
            if q.get(field):
                yield (q["id"], field), q[field]
        for index, option in enumerate(q.get("options", [])):
            if option.get("label"):
                yield (q["id"], f"option:{index}"), option["label"]


def cached_localizations(db, project_id, questions, language):
    fields = list(_fields(questions))
    keys = {_key(text, language) for _, text in fields}
    if not keys:
        return {}
    rows = db.scalars(select(TranslationCache).where(
        TranslationCache.project_id == project_id, TranslationCache.cache_key.in_(keys)
    )).all()
    values = {row.cache_key: row.translated_text for row in rows}
    return {field: values[_key(text, language)] for field, text in fields
            if _key(text, language) in values}


async def localize_reevaluation(db, project_id, questions, language):
    """Ask Gemini for display wording only. Never change IDs or option values."""
    language = normalize_language_code(language)
    if language == "en" or not questions:
        return
    fields = list(_fields(questions))
    existing = cached_localizations(db, project_id, questions, language)
    missing = {}
    for field, text in fields:
        if field not in existing:
            missing.setdefault(text, f"item_{len(missing)}")
    items = list(missing.items())
    for start in range(0, len(items), 48):
        batch = items[start:start + 48]
        expected = {item_id: text for text, item_id in batch}
        instruction = (
            f"Write the client-facing question wording and answer labels in {LANGUAGE_NAMES[language]} only. "
            "Use natural language suitable for a client questionnaire. Preserve meaning, numbers, "
            "product names, URLs and technical identifiers. Do not add questions or options. "
            "Return exactly one item for each supplied id, preserving ids. "
            "Use the selected language even if the source is in another language."
        )
        result = await generate_intelligence_json(instruction, {
            "language_code": language, "items": [{"id": i, "text": t} for i, t in expected.items()]
        }, LocalizedBatch)
        actual = {item.id: item.text.strip() for item in result.items}
        if len(result.items) != len(expected) or set(actual) != set(expected) or not all(actual.values()):
            raise ProviderFailure("Localized question response has invalid identities.", category="invalid_response")
        for item_id, text in actual.items():
            # Brand names, URLs and identifiers may remain unchanged. Sentences
            # must contain the selected script before they can be displayed.
            identifier = (text == expected[item_id] and
                          bool(re.fullmatch(r"(?:https?://\S+|[A-Za-z0-9.+#/_-]*[A-Z]{2}[A-Za-z0-9.+#/_-]*)", text)))
            if not re.search(SCRIPT[language], text) and not identifier:
                raise ProviderFailure("Localized question response has the wrong language.",
                                      category="invalid_response")
        for item_id, source in expected.items():
            key = _key(source, language)
            row = TranslationCache(
                project_id=project_id, cache_key=key,
                source_hash=hashlib.sha256(source.encode()).hexdigest(),
                source_language="en", target_language=language, model_version=VERSION,
                preprocessing_version=VERSION, terminology_version=VERSION,
                translated_text=actual[item_id], created_at=datetime.now(UTC),
                last_used_at=datetime.now(UTC),
            )
            try:
                with db.begin_nested():
                    db.add(row)
                    db.flush()
            except IntegrityError:
                if not db.scalar(select(TranslationCache.id).where(
                    TranslationCache.project_id == project_id, TranslationCache.cache_key == key
                )):
                    raise

"""Minimal authenticated HTTP wrapper for the two pinned IndicTrans2 models.

Run as ``uvicorn translation.api:app`` with ``PYTHONPATH=backend`` from the
repository root. This module intentionally does not import the main FastAPI
application or its Gemini, database, or project-intelligence services.
"""

from __future__ import annotations

import hmac
import os
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app.translation.provider import IndicTrans2Provider, TranslationError

MODEL_VERSION = os.getenv("TRANSLATION_MODEL_VERSION", "unconfigured")
provider = IndicTrans2Provider(
    en_indic_path=os.getenv("TRANSLATION_EN_INDIC_MODEL_PATH", ""),
    indic_en_path=os.getenv("TRANSLATION_INDIC_EN_MODEL_PATH", ""),
    model_version=MODEL_VERSION,
    max_batch_items=4,
)

app = FastAPI(title="BriefReady IndicTrans2", docs_url=None, redoc_url=None)


class TranslationRequest(BaseModel):
    texts: list[Annotated[str, Field(min_length=1, max_length=2_000)]] = Field(
        min_length=1, max_length=128
    )
    source_language: str = Field(min_length=2, max_length=16)
    target_language: str = Field(min_length=2, max_length=16)


class TranslationResponse(BaseModel):
    translations: list[str]
    model_version: str


def _authorize(authorization: str | None) -> None:
    expected = os.getenv("TRANSLATION_SERVICE_API_KEY", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Translation service is not configured.")
    scheme, separator, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not separator or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Unauthorized.")


@app.get("/health")
def health(authorization: Annotated[str | None, Header()] = None) -> dict[str, str]:
    _authorize(authorization)
    if not provider.availability()["available"]:
        raise HTTPException(status_code=503, detail="Translation model runtime is not ready.")
    return {"status": "ok", "model_version": MODEL_VERSION}


@app.post("/v1/translate", response_model=TranslationResponse)
def translate(
    request: TranslationRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> TranslationResponse:
    _authorize(authorization)
    try:
        translated = provider.translate_batch(
            request.texts, request.source_language, request.target_language
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Unsupported translation language.") from exc
    except TranslationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if len(translated) != len(request.texts):
        raise HTTPException(status_code=503, detail="Translation output was incomplete.")
    return TranslationResponse(translations=translated, model_version=MODEL_VERSION)

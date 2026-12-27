"""Measure local IndicTrans2 CPU load, storage, latency and RSS when weights exist."""

from __future__ import annotations

import json
import os
import resource
import time
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base
from app.models import Project
from app.translation.languages import LANGUAGES
from app.translation.provider import IndicTrans2Provider, TranslationError
from app.translation.service import translate_project_texts


def directory_bytes(path: str | None) -> int | None:
    if not path or not Path(path).is_dir():
        return None
    return sum(item.stat().st_size for item in Path(path).rglob("*") if item.is_file())


def peak_rss_bytes() -> int:
    # Linux reports KiB, macOS reports bytes.
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value * 1024 if os.name == "posix" and Path("/proc/self").exists() else value)


def current_rss_bytes() -> int | None:
    status = Path("/proc/self/status")
    if not status.exists():
        return None
    for line in status.read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) * 1024
    return None


def system_memory() -> dict[str, int | None]:
    result: dict[str, int | None] = {"host_total_bytes": None, "host_available_bytes": None}
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        values = {}
        for line in meminfo.read_text().splitlines():
            key, _, value = line.partition(":")
            if key in {"MemTotal", "MemAvailable"}:
                values[key] = int(value.strip().split()[0]) * 1024
        result["host_total_bytes"] = values.get("MemTotal")
        result["host_available_bytes"] = values.get("MemAvailable")
    for cgroup_path in (Path("/sys/fs/cgroup/memory.max"), Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")):
        if cgroup_path.exists():
            try:
                value = cgroup_path.read_text().strip()
                result["cgroup_limit_bytes"] = None if value == "max" else int(value)
                break
            except ValueError:
                continue
    return result


def benchmark_direction(
    provider: IndicTrans2Provider,
    source: str,
    target: str,
    sample: str,
) -> dict:
    started = time.perf_counter()
    try:
        translated = provider.translate_batch([sample], source, target)
    except TranslationError as exc:
        return {
            "source": source,
            "target": target,
            "status": "failed",
            "error": str(exc),
            "first_request_ms": round((time.perf_counter() - started) * 1000, 1),
            "warm_request_ms": [],
            "sample_output": None,
        }
    first_request_ms = round((time.perf_counter() - started) * 1000, 1)
    warm_times = []
    for _ in range(3):
        started = time.perf_counter()
        provider.translate_batch([sample], source, target)
        warm_times.append(round((time.perf_counter() - started) * 1000, 1))
    return {
        "source": source,
        "target": target,
        "first_request_ms": first_request_ms,
        "warm_request_ms": warm_times,
        "sample_output": translated[0],
    }


def main() -> None:
    settings = get_settings()
    if settings.translation_provider != "indictrans2":
        raise SystemExit("Set TRANSLATION_PROVIDER=indictrans2 before running this benchmark.")
    provider = IndicTrans2Provider(
        settings.translation_en_indic_model_path or "",
        settings.translation_indic_en_model_path or "",
        settings.translation_model_version or "unversioned-local-model",
    )
    english = "Should users be able to recover their saved work on another phone?"
    indic_samples = {
        "hi": "क्या उपयोगकर्ता दूसरे फ़ोन पर अपना सहेजा हुआ काम वापस पा सकें?",
        "mr": "वापरकर्त्यांना दुसऱ्या फोनवर त्यांचे जतन केलेले काम परत मिळावे का?",
        "bn": "ব্যবহারকারীরা কি অন্য ফোনে তাদের সংরক্ষিত কাজ ফিরে পাবে?",
        "ta": "பயனர்கள் மற்றொரு தொலைபேசியில் சேமித்த பணியை மீட்டெடுக்க வேண்டுமா?",
        "te": "వినియోగదారులు మరో ఫోన్‌లో సేవ్ చేసిన పనిని తిరిగి పొందాలా?",
    }
    questionnaire = [
        "Who should be able to access private projects?",
        "Should customers pay online or at the shop?",
        "Can customers change or cancel a booking after it is confirmed?",
        "What should happen if the requested item is unavailable?",
        "Should staff review a request before it is confirmed?",
        "Do not publish a review until a staff member approves it.",
        "Which payment methods should customers be able to use?",
        "Should the first version be ready by 15 February 2027?",
        "Use UPI or Visa to pay ₹12,500 by 15 February 2027.",
        "Do not share the customer's phone number 9876543210.",
        "Would you like to add anything else?",
        "I am not sure yet.",
        "Other",
        "Keep using the existing spreadsheet during the transition.",
    ]
    results = {
        "model_version": settings.translation_model_version,
        "runtime": "CPU",
        "provider_batch_size": provider.max_batch_items,
        "checkpoints": {
            "en_indic_path": settings.translation_en_indic_model_path,
            "en_indic_bytes": directory_bytes(settings.translation_en_indic_model_path),
            "indic_en_path": settings.translation_indic_en_model_path,
            "indic_en_bytes": directory_bytes(settings.translation_indic_en_model_path),
        },
        "directions": [],
        "full_questionnaire": [],
        "memory_samples": [{"stage": "startup", "rss_bytes": current_rss_bytes()}],
        "system_memory": system_memory(),
    }
    for language in indic_samples:
        result = benchmark_direction(provider, "en", language, english)
        result["cold_checkpoint_request"] = language == "hi"
        results["directions"].append(result)
        results["memory_samples"].append(
            {"stage": f"{result['source']}-{result['target']}-warm", "rss_bytes": current_rss_bytes()}
        )
    for language, sample in indic_samples.items():
        result = benchmark_direction(provider, language, "en", sample)
        result["cold_checkpoint_request"] = language == "hi"
        results["directions"].append(result)
        results["memory_samples"].append(
            {"stage": f"{result['source']}-{result['target']}-warm", "rss_bytes": current_rss_bytes()}
        )

    # A deliberate direction switch reports the additional checkpoint-load and
    # first-generation cost after the reverse model has been active.
    started = time.perf_counter()
    try:
        provider.translate_batch([english], "en", "hi")
        results["direction_switch_ms"] = round((time.perf_counter() - started) * 1000, 1)
    except TranslationError as exc:
        results["direction_switch_error"] = str(exc)
    results["memory_samples"].append(
        {"stage": "switched-back-to-en-indic", "rss_bytes": current_rss_bytes()}
    )

    memory_stability = []
    for source, target, text in (
        ("en", "hi", english),
        ("hi", "en", indic_samples["hi"]),
    ):
        values = []
        for iteration in range(6):
            started = time.perf_counter()
            try:
                provider.translate_batch([text], source, target)
                values.append(
                    {
                        "iteration": iteration + 1,
                        "status": "translated",
                        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
                        "rss_bytes": current_rss_bytes(),
                    }
                )
            except TranslationError as exc:
                values.append(
                    {
                        "iteration": iteration + 1,
                        "status": "failed",
                        "error": str(exc),
                        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
                        "rss_bytes": current_rss_bytes(),
                    }
                )
        memory_stability.append({"source": source, "target": target, "iterations": values})
    results["memory_stability"] = memory_stability
    for language in indic_samples:
        started = time.perf_counter()
        try:
            translated = provider.translate_batch(questionnaire, "en", language)
            results["full_questionnaire"].append(
                {
                    "target_language": language,
                    "status": "translated",
                    "text_items": len(questionnaire),
                    "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
                    "translations": translated,
                }
            )
        except TranslationError as exc:
            results["full_questionnaire"].append(
                {
                    "target_language": language,
                    "status": "failed",
                    "text_items": len(questionnaire),
                    "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
                    "error": str(exc),
                }
            )
        results["memory_samples"].append(
            {"stage": f"questionnaire-{language}", "rss_bytes": current_rss_bytes()}
        )

    # Exercise the real persistent translation-cache service in a disposable
    # in-memory SQLite database. This does not touch the developer database.
    cache_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(cache_engine)
    with Session(cache_engine) as db:
        project = Project(name="BriefReady translation benchmark")
        db.add(project)
        db.flush()
        cache_texts = ["Should the project owner approve this change before it is published?"]
        started = time.perf_counter()
        cache_miss = translate_project_texts(
            db, project, cache_texts, "en", "te", provider
        )
        db.commit()
        miss_ms = round((time.perf_counter() - started) * 1000, 1)
        started = time.perf_counter()
        cache_hit = translate_project_texts(
            db, project, cache_texts, "en", "te", provider
        )
        db.commit()
        hit_ms = round((time.perf_counter() - started) * 1000, 1)
        results["persistent_cache"] = {
            "database": "disposable in-memory SQLite",
            "cache_miss_ms": miss_ms,
            "cache_hit_ms": hit_ms,
            "same_result": cache_miss == cache_hit,
            "translated_text": cache_hit[0],
        }
    cache_engine.dispose()
    results["peak_rss_bytes"] = peak_rss_bytes()
    results["final_rss_bytes"] = current_rss_bytes()
    results["languages"] = {code: item.model_code for code, item in LANGUAGES.items()}
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Measure local IndicTrans2 CPU load, storage, latency and RSS when weights exist."""

from __future__ import annotations

import json
import os
import resource
import time
from pathlib import Path

from app.config import get_settings
from app.translation.languages import LANGUAGES
from app.translation.provider import IndicTrans2Provider


def directory_bytes(path: str | None) -> int | None:
    if not path or not Path(path).is_dir():
        return None
    return sum(item.stat().st_size for item in Path(path).rglob("*") if item.is_file())


def peak_rss_bytes() -> int:
    # Linux reports KiB, macOS reports bytes.
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value * 1024 if os.name == "posix" and Path("/proc/self").exists() else value)


def benchmark_direction(
    provider: IndicTrans2Provider,
    source: str,
    target: str,
    sample: str,
) -> dict:
    started = time.perf_counter()
    translated = provider.translate_batch([sample], source, target)
    cold_ms = round((time.perf_counter() - started) * 1000, 1)
    warm_times = []
    for _ in range(3):
        started = time.perf_counter()
        provider.translate_batch([sample], source, target)
        warm_times.append(round((time.perf_counter() - started) * 1000, 1))
    return {
        "source": source,
        "target": target,
        "cold_first_request_ms": cold_ms,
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
    results = {
        "model_version": settings.translation_model_version,
        "runtime": "CPU",
        "checkpoints": {
            "en_indic_path": settings.translation_en_indic_model_path,
            "en_indic_bytes": directory_bytes(settings.translation_en_indic_model_path),
            "indic_en_path": settings.translation_indic_en_model_path,
            "indic_en_bytes": directory_bytes(settings.translation_indic_en_model_path),
        },
        "directions": [],
    }
    for language, sample in indic_samples.items():
        results["directions"].append(benchmark_direction(provider, "en", language, english))
    for language, sample in indic_samples.items():
        results["directions"].append(benchmark_direction(provider, language, "en", sample))
    results["peak_rss_bytes"] = peak_rss_bytes()
    results["languages"] = {code: item.model_code for code, item in LANGUAGES.items()}
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

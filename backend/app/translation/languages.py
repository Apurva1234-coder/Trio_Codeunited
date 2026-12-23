from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str
    native_name: str
    model_code: str


LANGUAGES: dict[str, Language] = {
    "en": Language("en", "English", "eng_Latn"),
    "hi": Language("hi", "हिन्दी", "hin_Deva"),
    "mr": Language("mr", "मराठी", "mar_Deva"),
    "bn": Language("bn", "বাংলা", "ben_Beng"),
    "ta": Language("ta", "தமிழ்", "tam_Taml"),
    "te": Language("te", "తెలుగు", "tel_Telu"),
}


def normalize_language_code(value: str | None) -> str:
    if value is None:
        return "en"
    code = value.strip().replace("_", "-").split("-", maxsplit=1)[0].lower()
    if code not in LANGUAGES:
        raise ValueError(f"Unsupported questionnaire language: {value}")
    return code

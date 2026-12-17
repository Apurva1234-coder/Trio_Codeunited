from pathlib import Path

HARNESS_VERSION = "0.4.0"
PROMPT_DIR = Path(__file__).parent / "harness"


def initial_extraction_instructions() -> str:
    parts = ["You analyze client project communications for a requirements platform."]
    for relative in (
        "core/constraints.md",
        "core/security.md",
        "tasks/extraction.md",
        "tasks/questions.md",
        "domains/general.md",
    ):
        parts.append((PROMPT_DIR / relative).read_text(encoding="utf-8"))
    return "\n\n".join(parts)

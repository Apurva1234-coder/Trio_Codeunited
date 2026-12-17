from pathlib import Path

HARNESS_VERSION = "0.8.0"
PROMPT_DIR = Path(__file__).parent / "harness"


def initial_extraction_instructions() -> str:
    parts = ["You analyze client project communications for a requirements platform."]
    for relative in (
        "core/constraints.md",
        "core/security.md",
        "tasks/extraction.md",
        "tasks/questions.md",
        "tasks/architecture_components.md",
        "domains/general.md",
    ):
        parts.append((PROMPT_DIR / relative).read_text(encoding="utf-8"))
    from app.registries.service import COMPONENT_REGISTRY

    known = "\n".join(
        f"- {item.key}: {item.label} — {item.description}"
        for item in COMPONENT_REGISTRY.components
    )
    parts.append(
        "Known component registry (avoid proposing duplicates; the backend resolves these):\n"
        + known
    )
    return "\n\n".join(parts)

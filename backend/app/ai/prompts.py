from pathlib import Path

HARNESS_VERSION = "0.23.0"
PROMPT_DIR = Path(__file__).parent / "harness"


def initial_extraction_instructions() -> str:
    parts = ["You analyze client project communications for a requirements platform."]
    for relative in (
        "core/constraints.md",
        "core/security.md",
        "tasks/extraction.md",
        "tasks/semantic_discovery.md",
        "tasks/workflow_analysis.md",
        "tasks/capabilities.md",
        "tasks/questions.md",
        "tasks/architecture_components.md",
        "domains/general.md",
    ):
        parts.append((PROMPT_DIR / relative).read_text(encoding="utf-8"))
    from app.registries.service import CAPABILITY_REGISTRY, COMPONENT_REGISTRY, DOMAIN_REGISTRY

    domains = "\n".join(
        f"- {item.key}: {item.description}" for item in DOMAIN_REGISTRY.domains
    )
    parts.append(
        "Propose every applicable domain with exact source evidence. Product format and "
        "functional domains may coexist. Shared capabilities alone do not establish a domain.\n"
        + domains
    )

    known = "\n".join(
        f"- {item.key}: {item.label} — {item.description}"
        for item in COMPONENT_REGISTRY.components
    )
    parts.append(
        "Known component registry (avoid proposing duplicates; the backend resolves these):\n"
        + known
    )
    capabilities = "\n".join(
        f"- {item.key}: {item.label} — {item.description}"
        for item in CAPABILITY_REGISTRY.capabilities
    )
    parts.append(
        "Known semantic capability registry. Set registry_key only for a genuine meaning match; "
        "otherwise propose a project-scoped capability:\n" + capabilities
    )
    return "\n\n".join(parts)


def gap_investigation_instructions() -> str:
    return "\n\n".join(
        [
            "You perform one bounded, evidence-constrained follow-up analysis for a requirements platform.",
            (PROMPT_DIR / "core/constraints.md").read_text(encoding="utf-8"),
            (PROMPT_DIR / "core/security.md").read_text(encoding="utf-8"),
            (PROMPT_DIR / "tasks/gap_investigation.md").read_text(encoding="utf-8"),
            (PROMPT_DIR / "tasks/semantic_discovery.md").read_text(encoding="utf-8"),
        ]
    )

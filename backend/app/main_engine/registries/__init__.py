"""Validated, versioned domain and capability registries."""

from app.main_engine.registries.service import (
    CAPABILITY_REGISTRY,
    COMPONENT_REGISTRY,
    DOMAIN_REGISTRY,
    QUESTION_TEMPLATE_REGISTRY,
    RegistryBundle,
    augment_analysis_candidate,
    canonical_domain_key,
    capabilities_for_requirements,
)

__all__ = [
    "CAPABILITY_REGISTRY",
    "COMPONENT_REGISTRY",
    "DOMAIN_REGISTRY",
    "QUESTION_TEMPLATE_REGISTRY",
    "RegistryBundle",
    "augment_analysis_candidate",
    "canonical_domain_key",
    "capabilities_for_requirements",
]

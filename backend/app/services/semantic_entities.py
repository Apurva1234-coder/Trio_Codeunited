"""Classify canonical requirements for architecture discovery without changing their evidence."""

import re
from typing import Literal

EntityRole = Literal[
    "business_goal", "functional_requirement", "nonfunctional_requirement",
    "client_responsibility", "developer_responsibility", "external_dependency",
    "project_constraint", "unresolved_decision", "resolved_decision",
]

GENERIC_COMPONENTS = {
    "application service", "application server", "backend service", "general functionality",
    "general component", "business logic", "software system", "system functionality",
}


def entity_role(item: dict) -> EntityRole:
    title = str(item.get("title", "")).casefold().replace("_", " ")
    category = str(item.get("category", "")).casefold().replace("_", " ")
    description = str(item.get("description", "")).casefold()
    if item.get("kind") == "decision":
        return "unresolved_decision" if item.get("status") in {"missing", "unclear", "conflicting"} else "resolved_decision"
    if "kind" not in item and item.get("status") in {"missing", "unclear", "conflicting"}:
        return "unresolved_decision"
    if re.search(r"\b(client|customer|owner)\b.{0,35}\b(provides?|supplies|supplied|will provide|will supply|is responsible)\b", title) or re.search(
        r"\b(client|customer|owner)[ -](provided|supplied|responsibilit)", title
    ):
        return "client_responsibility"
    if re.search(r"\b(developer|development team)\b.{0,35}\b(responsib|deliver|provide|supply)", title):
        return "developer_responsibility"
    if re.search(r"\b(deadline|launch date|budget|launch before|timeline|schedule constraint)\b", title) or category in {"constraint", "constraints", "project constraint"}:
        return "project_constraint"
    if category in {"goal", "goals", "objective", "business goal", "business objective"}:
        return "business_goal"
    if category in {"nonfunctional", "non functional", "nonfunctional requirement", "quality", "performance", "accessibility"}:
        return "nonfunctional_requirement"
    if category in {"external dependency", "external dependencies"}:
        return "external_dependency"
    # Titles usually carry the atomic claim. Consult the description only for
    # ambiguous asset provision, avoiding whole-source quotations with several claims.
    if re.search(r"\b(?:client|customer|owner) (?:will |must |is to )?(?:provide|supply|supply us with)\b", description) and re.search(
        r"\b(photos?|images?|assets?|content|materials?|documents?)\b", title
    ) and not re.search(r"\b(display|upload|manage|store|browse|edit|view)\b", title):
        return "client_responsibility"
    return "functional_requirement"


def valid_component_label(label: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", " ", label.casefold()).strip()
    return normalized not in GENERIC_COMPONENTS and not re.search(
        r"\b(?:deadline|budget|client responsibility|photo provision|asset provision)\b", normalized
    )

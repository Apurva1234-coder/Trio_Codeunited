from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ANALYSIS_DIMENSIONS = {
    "purpose",
    "actor_responsibility",
    "trigger",
    "preconditions",
    "inputs",
    "main_behavior",
    "alternatives",
    "exceptions",
    "state_transitions",
    "business_rules",
    "data_lifecycle",
    "permissions",
    "integrations",
    "operational_constraints",
    "quality_expectations",
    "acceptance_criteria",
    "dependencies",
    "completion",
    "recovery",
}


class RegistryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ActivationCondition(RegistryModel):
    decision_identity: str = Field(min_length=2, max_length=240)
    operator: Literal[
        "equals", "not_equals", "contains", "any_of", "all_of", "exists",
        "known", "unknown", "included", "excluded",
    ]
    value: str | list[str] | None = None

    @model_validator(mode="after")
    def validate_operator_value(self):
        value_required = self.operator in {
            "equals", "not_equals", "contains", "any_of", "all_of"
        }
        if value_required and self.value is None:
            raise ValueError(f"Applicability operator {self.operator} requires a value.")
        if self.operator in {"any_of", "all_of"} and not isinstance(self.value, list):
            raise ValueError(f"Applicability operator {self.operator} requires a list value.")
        return self


class CapabilityRequirementSlot(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    identity: str = Field(min_length=2, max_length=240)
    title: str = Field(min_length=2, max_length=160)
    kind: Literal["requirement", "decision"] = "decision"
    description: str = Field(default="", max_length=500)
    category: str = Field(default="general", min_length=1, max_length=80)
    importance: Literal["low", "medium", "high", "critical"] = "medium"
    decision_owner: Literal["client", "developer", "joint", "external_stakeholder"] = "client"
    blocking_activity: str | None = Field(default=None, min_length=5, max_length=240)
    blocker_category: Literal["client_decision", "dependency", "external", "content", "conflict", "technical"] = "client_decision"

    @model_validator(mode="after")
    def identity_matches_display_title(self):
        # Requirement identities are normalized separately by the application; keep the
        # registry's declared identity stable and explicit instead of deriving it at runtime.
        if not self.identity.strip():
            raise ValueError("Capability requirement identities cannot be blank.")
        return self


class CapabilityDefinition(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=2, max_length=120)
    aliases: list[str] = Field(min_length=1)
    description: str = Field(default="", max_length=800)
    supported_domains: list[str] = Field(default_factory=list)
    activation_mode: Literal["all", "any"] = "all"
    activation_conditions: list[ActivationCondition] = Field(default_factory=list)
    generated_requirement_slots: list[CapabilityRequirementSlot] = Field(default_factory=list)
    related_capabilities: list[str] = Field(default_factory=list)
    incompatible_capabilities: list[str] = Field(default_factory=list)
    proposed_components: list[str] = Field(default_factory=list)
    workflow_templates: list[str] = Field(default_factory=list)
    quality_checks: list[str] = Field(default_factory=list)
    analysis_dimensions: list[str] = Field(default_factory=list)
    dimension_decisions: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("aliases")
    @classmethod
    def normalize_aliases(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value for value in cleaned):
            raise ValueError("Capability aliases cannot be blank.")
        if len({value.casefold() for value in cleaned}) != len(cleaned):
            raise ValueError("Capability aliases must be unique within a definition.")
        return cleaned

    @model_validator(mode="after")
    def validate_analysis_dimensions(self):
        dimensions = set(self.analysis_dimensions)
        if len(dimensions) != len(self.analysis_dimensions):
            raise ValueError("Analysis dimensions must be unique within a capability.")
        unknown = dimensions - ANALYSIS_DIMENSIONS
        if unknown:
            raise ValueError(f"Unknown analysis dimensions: {', '.join(sorted(unknown))}.")
        if set(self.dimension_decisions) - dimensions:
            raise ValueError("Decision mappings must refer to declared analysis dimensions.")
        if any(not identity.strip() for values in self.dimension_decisions.values() for identity in values):
            raise ValueError("Dimension decision identities cannot be blank.")
        return self


class ComplexityNode(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    capability_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    decision: CapabilityRequirementSlot
    question: str = Field(min_length=5, max_length=500)
    children: list[str] = Field(default_factory=list)
    conditions: list[ActivationCondition] = Field(default_factory=list)
    required_context: list[str] = Field(default_factory=list)
    any_context_capabilities: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    blocking_components: list[str] = Field(default_factory=list)
    origin: Literal["registry"] = "registry"


class CapabilityRegistry(RegistryModel):
    registry_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    capabilities: list[CapabilityDefinition]
    complexity_nodes: list[ComplexityNode] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_keys(self):
        keys = [item.key for item in self.capabilities]
        if len(keys) != len(set(keys)):
            raise ValueError("Capability keys must be unique.")
        known = set(keys)
        nodes = {node.key: node for node in self.complexity_nodes}
        if len(nodes) != len(self.complexity_nodes):
            raise ValueError("Complexity node keys must be unique.")
        for node in nodes.values():
            if node.capability_key not in known:
                raise ValueError(f"Unknown complexity capability: {node.capability_key}.")
            if set(node.any_context_capabilities) - known:
                raise ValueError(f"Unknown complexity context capability: {node.key}.")
            for child in (*node.children, *node.dependencies):
                if child not in nodes:
                    raise ValueError(f"Unknown complexity reference: {child}.")
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(key: str) -> None:
            if key in visiting:
                raise ValueError("Complexity references contain a cycle.")
            if key in visited:
                return
            visiting.add(key)
            for child in (*nodes[key].children, *nodes[key].dependencies):
                visit(child)
            visiting.remove(key)
            visited.add(key)

        for key in nodes:
            visit(key)
        slots_by_identity: dict[str, CapabilityRequirementSlot] = {}
        for capability in self.capabilities:
            for related in (*capability.related_capabilities, *capability.incompatible_capabilities):
                if related not in known:
                    raise ValueError(f"Capability {capability.key} refers to unknown capability {related}.")
            for slot in capability.generated_requirement_slots:
                existing = slots_by_identity.get(slot.identity)
                if existing and existing != slot:
                    raise ValueError(
                        f"Capabilities sharing requirement identity {slot.identity} "
                        "must use the same reviewed requirement definition."
                    )
                slots_by_identity[slot.identity] = slot
        return self


class RequirementSlot(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    kind: Literal["requirement", "decision"] = "decision"
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)
    category: str = Field(default="general", min_length=1, max_length=80)
    importance: Literal["low", "medium", "high", "critical"] = "medium"
    aliases: list[str] = Field(default_factory=list)
    requires_any_capability: list[str] = Field(default_factory=list)
    decision_value_aliases: dict[str, list[str]] = Field(default_factory=dict)
    question: str = Field(min_length=5, max_length=500)
    why_it_matters: str = Field(default="", max_length=500)

    @field_validator("aliases")
    @classmethod
    def valid_aliases(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value for value in cleaned):
            raise ValueError("Requirement slot aliases cannot be blank.")
        return cleaned

    @field_validator("decision_value_aliases")
    @classmethod
    def valid_decision_values(cls, values: dict[str, list[str]]) -> dict[str, list[str]]:
        if any(not key.strip() or not aliases or any(not alias.strip() for alias in aliases)
               for key, aliases in values.items()):
            raise ValueError("Decision values and their evidence aliases cannot be blank.")
        return values


class DomainDefinition(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=2, max_length=120)
    aliases: list[str] = Field(default_factory=list)
    description: str = Field(default="", max_length=800)
    semantic_signals: list[str] = Field(default_factory=list)
    associated_capabilities: list[str] = Field(default_factory=list)
    common_requirements: list[str] = Field(default_factory=list)
    common_workflows: list[str] = Field(default_factory=list)
    common_decisions: list[str] = Field(default_factory=list)
    hidden_complexity_refs: list[str] = Field(default_factory=list)
    applicability_conditions: list[str] = Field(default_factory=list)
    slots: list[RequirementSlot]

    @model_validator(mode="after")
    def unique_slot_keys(self):
        keys = [slot.key for slot in self.slots]
        if len(keys) != len(set(keys)):
            raise ValueError(f"Requirement slot keys must be unique in domain {self.key}.")
        return self


class DomainRegistry(RegistryModel):
    registry_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    fallback_domain: str = "general"
    domains: list[DomainDefinition]

    @model_validator(mode="after")
    def validate_domain_keys(self):
        keys = [domain.key for domain in self.domains]
        if len(keys) != len(set(keys)):
            raise ValueError("Domain keys must be unique.")
        if self.fallback_domain not in keys:
            raise ValueError("The fallback domain must exist in the domain registry.")
        return self


class RegistryBundle(RegistryModel):
    domains: DomainRegistry
    capabilities: CapabilityRegistry

    @model_validator(mode="after")
    def validate_slot_capabilities(self):
        capability_keys = {item.key for item in self.capabilities.capabilities}
        for domain in self.domains.domains:
            for slot in domain.slots:
                unknown = set(slot.requires_any_capability) - capability_keys
                if unknown:
                    raise ValueError(
                        f"Domain {domain.key} slot {slot.key} uses unknown capabilities: "
                        f"{', '.join(sorted(unknown))}."
                    )
        return self


class ComponentConnection(RegistryModel):
    target: str
    relationship: Literal["communicates_with", "reads_from", "writes_to", "integrates_with", "requires"]
    explanation: str = Field(min_length=8, max_length=500)


class DependencyPort(RegistryModel):
    subject: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    operation: Literal["provide_data", "read", "write", "provide_service", "call",
                       "provide_external", "integrate", "require"]
    capabilities: list[str] = Field(default_factory=list)
    conditional: bool = False


class ComponentDefinition(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=2, max_length=160)
    description: str = Field(min_length=2, max_length=1000)
    category: Literal[
        "client_interface", "application_service", "data", "integration",
        "processing", "infrastructure", "security", "payments", "mobile",
        "storage", "other",
    ] = "other"
    trigger_capabilities: list[str] = Field(default_factory=list)
    trigger_domains: list[str] = Field(default_factory=list)
    inferred_from_all: list[str] = Field(default_factory=list)
    context_terms: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    depends_on_when_present: list[str] = Field(default_factory=list)
    connections: list[ComponentConnection] = Field(default_factory=list)
    dependency_ports: list[DependencyPort] = Field(default_factory=list)
    blocked_by_requirement_identities: list[str] = Field(default_factory=list)
    related_decision_identities: list[str] = Field(default_factory=list)


class ComponentRegistry(RegistryModel):
    registry_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    components: list[ComponentDefinition]

    @model_validator(mode="after")
    def validate_references(self):
        keys = {item.key for item in self.components}
        if len(keys) != len(self.components):
            raise ValueError("Component keys must be unique.")
        for component in self.components:
            unknown = (set(component.depends_on) | set(component.depends_on_when_present)
                       | {edge.target for edge in component.connections}) - keys
            if unknown:
                raise ValueError(f"Component {component.key} uses unknown dependencies: {', '.join(sorted(unknown))}.")
            if any(edge.target == component.key for edge in component.connections):
                raise ValueError(f"Component {component.key} cannot connect to itself.")
        dependencies = {
            item.key: [*item.depends_on, *item.depends_on_when_present] for item in self.components
        }
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(key: str) -> None:
            if key in visiting:
                raise ValueError(f"Component dependencies contain a cycle through {key}.")
            if key in visited:
                return
            visiting.add(key)
            for prerequisite in dependencies[key]:
                visit(prerequisite)
            visiting.remove(key)
            visited.add(key)

        for key in keys:
            visit(key)
        return self


class QuestionOptionDefinition(RegistryModel):
    value: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=1, max_length=200)


class QuestionTemplate(RegistryModel):
    requirement_identity: str = Field(min_length=2, max_length=240)
    internal_intent: str = Field(min_length=2, max_length=500)
    text: str = Field(min_length=5, max_length=500)
    why_it_matters: str = Field(default="", max_length=500)
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    question_type: Literal["single_choice", "multiple_choice", "short_text", "long_text", "number", "date", "budget", "yes_no"] = "short_text"
    help_text: str = Field(default="", max_length=500)
    options: list[QuestionOptionDefinition] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_choice_options(self):
        values = [option.value for option in self.options]
        if len(values) != len(set(values)):
            raise ValueError("Question option values must be unique.")
        if self.question_type in {"single_choice", "multiple_choice", "yes_no"} and len(values) < 2:
            raise ValueError("Choice questions must define at least two canonical options.")
        return self


class QuestionTemplateRegistry(RegistryModel):
    registry_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    templates: list[QuestionTemplate]

    @model_validator(mode="after")
    def validate_identities(self):
        identities = [item.requirement_identity for item in self.templates]
        if len(identities) != len(set(identities)):
            raise ValueError("Question template requirement identities must be unique.")
        return self

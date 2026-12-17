from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RegistryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CapabilityDefinition(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=2, max_length=120)
    aliases: list[str] = Field(min_length=1)

    @field_validator("aliases")
    @classmethod
    def normalize_aliases(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value for value in cleaned):
            raise ValueError("Capability aliases cannot be blank.")
        if len({value.casefold() for value in cleaned}) != len(cleaned):
            raise ValueError("Capability aliases must be unique within a definition.")
        return cleaned


class CapabilityRegistry(RegistryModel):
    registry_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    capabilities: list[CapabilityDefinition]

    @model_validator(mode="after")
    def unique_keys(self):
        keys = [item.key for item in self.capabilities]
        if len(keys) != len(set(keys)):
            raise ValueError("Capability keys must be unique.")
        return self


class RequirementSlot(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)
    category: str = Field(default="general", min_length=1, max_length=80)
    importance: Literal["low", "medium", "high", "critical"] = "medium"
    aliases: list[str] = Field(default_factory=list)
    requires_any_capability: list[str] = Field(default_factory=list)
    question: str = Field(min_length=5, max_length=500)
    why_it_matters: str = Field(default="", max_length=500)

    @field_validator("aliases")
    @classmethod
    def valid_aliases(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value for value in cleaned):
            raise ValueError("Requirement slot aliases cannot be blank.")
        return cleaned


class DomainDefinition(RegistryModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=2, max_length=120)
    aliases: list[str] = Field(default_factory=list)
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

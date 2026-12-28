import re
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import UUID4, BaseModel, EmailStr, Field, field_validator


class RequirementStatus(StrEnum):
    confirmed = "confirmed"
    unclear = "unclear"
    missing = "missing"


class RequirementApplicability(StrEnum):
    applicable = "applicable"
    conditional = "conditional"
    not_applicable = "not_applicable"
    undecided = "undecided"


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class GuestSessionCreate(BaseModel):
    device_id: UUID4


class UserRead(BaseModel):
    id: str
    email: EmailStr


class SessionRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserRead


class GuestSessionRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class ShareCreate(BaseModel):
    expires_in_days: int = Field(default=14, ge=1, le=90)
    preferred_language: str = "en"


class QuestionnaireShareRead(BaseModel):
    id: str
    url: str
    expires_at: datetime


class PublicQuestion(BaseModel):
    id: str
    text: str
    question_type: str
    options: list[dict]
    help_text: str
    required: bool = False
    translation_status: str = "not_needed"


class PublicQuestionnaireRead(BaseModel):
    project_name: str
    introduction: str
    questionnaire_revision: int
    language_code: str = "en"
    translation_status: str = "not_needed"
    questions: list[PublicQuestion]


class QuestionnaireAnswerInput(BaseModel):
    question_id: str
    value: str | list[str] | int | float | bool | None
    note: str = Field(default="", max_length=2000)
    display_text: str | None = Field(default=None, max_length=2000)


class QuestionnaireSubmit(BaseModel):
    answers: list[QuestionnaireAnswerInput] = Field(min_length=1, max_length=50)
    client_name: str = Field(default="", max_length=160)
    language_code: str = "en"


class QuestionnaireSubmitRead(BaseModel):
    submitted: bool
    response_id: str
    project_revision: int
    updated_requirement_count: int


class QuestionnaireResponseAnswerRead(BaseModel):
    id: str
    question_id: str
    question_text: str
    answer_value: object | None
    answer_text: str
    validation_result: dict | None = None
    language_code: str
    translated_text: str | None
    corrected_translation: str | None
    translation_status: str
    translation_model: str | None
    source_id: str


class QuestionnaireResponseRead(BaseModel):
    id: str
    client_name: str
    submitted_at: datetime
    answers: list[QuestionnaireResponseAnswerRead]
    shared_questions: list[dict[str, str]] = Field(default_factory=list)
    question_progress: dict[str, int] = Field(default_factory=dict)
    question_lifecycle: list[dict[str, str]] = Field(default_factory=list)
    repeated_question_answers: list[dict[str, str]] = Field(default_factory=list)
    removed_repetitive_questions: list[dict[str, str]] = Field(default_factory=list)


class TranslationCorrection(BaseModel):
    translated_text: str = Field(min_length=1, max_length=2000)


class ModuleReadinessScore(BaseModel):
    id: str
    label: str
    status: str
    score: float | None
    resolved_weight: int
    total_weight: int
    approved: bool
    reasons: list[str]


class ReadinessScores(BaseModel):
    overall: float | None
    assessed_count: int
    module_count: int
    modules: list[ModuleReadinessScore]


class ReadinessRead(BaseModel):
    scores: ReadinessScores | None = None
    project_id: str
    project_revision: int
    requirement_completeness: float
    category_readiness: list[dict]
    architecture_readiness: float | None
    workflow_coverage: float | None = None
    workflow_count: int = 0
    reviewed_workflow_count: int = 0
    architecture_component_states: dict[str, int]
    development_ready: bool
    confirmed_count: int
    unclear_count: int
    missing_count: int
    critical_blockers: list[dict]
    unresolved_decisions: list[dict]
    current_scope_approval: str


class ApprovalLinkRead(BaseModel):
    id: str
    url: str
    expires_at: datetime


class PublicApprovalRead(BaseModel):
    project_name: str
    project_revision: int
    brief_draft_revision: int | None
    overview: str
    edited_text: str
    requirements: list[dict]
    deliverables: list[str]
    proposed_components: list[dict]
    unresolved_decisions: list[str]


class PublicApprovalSubmit(BaseModel):
    client_name: str = Field(min_length=1, max_length=160)
    decision: Literal["approved", "changes_requested"]
    comment: str = Field(default="", max_length=4000)


class EvidenceCandidate(BaseModel):
    quote: str = Field(min_length=1, max_length=1000)
    source_id: str | None = None


class RequirementCandidate(BaseModel):
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=2000)
    category: str = Field(default="general", max_length=80)
    status: RequirementStatus
    kind: Literal["requirement", "decision"] = "requirement"
    canonical_value: str | list[str] | int | float | bool | None = None
    importance: str = "medium"
    decision_owner: str = "client"
    evidence: list[EvidenceCandidate] = Field(default_factory=list)
    uncertainty_reason: str | None = None
    disposition: Literal["included", "excluded", "uncertain", "conflicting"] = "included"
    parent_goal_key: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*$")


class GoalCandidate(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    description: str = Field(min_length=5, max_length=1000)
    goal_type: Literal["business", "user"] = "business"
    status: RequirementStatus = RequirementStatus.confirmed
    evidence: list[EvidenceCandidate] = Field(default_factory=list)
    uncertainty_reason: str | None = None


class WorkflowCandidate(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    actor: str = Field(min_length=2, max_length=160)
    goal: str = Field(min_length=3, max_length=500)
    trigger: str = Field(default="", max_length=500)
    preconditions: list[str] = Field(default_factory=list, max_length=12)
    required_information: list[str] = Field(default_factory=list, max_length=16)
    steps: list[str] = Field(min_length=1, max_length=16)
    expected_outcome: str = Field(default="", max_length=500)
    alternatives: list[str] = Field(default_factory=list, max_length=12)
    failure_scenarios: list[str] = Field(default_factory=list, max_length=12)
    business_rules: list[str] = Field(default_factory=list, max_length=16)
    state_transitions: list[str] = Field(default_factory=list, max_length=16)
    recovery_paths: list[str] = Field(default_factory=list, max_length=12)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=12)
    related_goal_keys: list[str] = Field(default_factory=list, max_length=12)
    related_requirement_titles: list[str] = Field(default_factory=list, max_length=16)
    evidence: list[EvidenceCandidate] = Field(default_factory=list)
    uncertainty_reason: str | None = None


class QuestionCandidate(BaseModel):
    text: str = Field(min_length=5, max_length=500)
    why_it_matters: str = Field(default="", max_length=500)
    priority: str = "medium"
    related_titles: list[str] = Field(default_factory=list)
    internal_intent: str = Field(default="", max_length=500)
    question_type: Literal[
        "single_choice",
        "multiple_choice",
        "short_text",
        "long_text",
        "number",
        "date",
        "budget",
        "yes_no",
    ] = "short_text"
    options: list[dict] = Field(default_factory=list)
    help_text: str = Field(default="", max_length=500)

    @field_validator("options")
    @classmethod
    def require_stable_option_values(cls, values: list[dict]) -> list[dict]:
        normalized = []
        seen: set[str] = set()
        for index, item in enumerate(values):
            label = str(item.get("label") or item.get("text") or item.get("value") or "").strip()
            value = str(item.get("value") or "").strip()
            if not label:
                raise ValueError("Question options need a human-readable label.")
            if not value:
                value = (
                    re.sub(r"[^a-z0-9]+", "_", label.casefold()).strip("_") or f"option_{index + 1}"
                )
            if value in seen:
                raise ValueError("Question option values must be unique.")
            seen.add(value)
            normalized.append({**item, "value": value, "label": label})
        return normalized


class DeliverableCandidate(BaseModel):
    title: str = Field(min_length=2, max_length=240)
    evidence: list[EvidenceCandidate] = Field(default_factory=list)


class DomainCandidate(BaseModel):
    domain_id: str = Field(min_length=2, max_length=80)
    supporting_evidence: list[EvidenceCandidate] = Field(default_factory=list)


class ArchitectureDependencyCandidate(BaseModel):
    component_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    relationship_type: Literal[
        "depends_on", "optional_depends_on", "conditional_on", "integrates_with",
        "communicates_with", "reads_from", "writes_to", "requires"
    ]
    explanation: str = Field(min_length=8, max_length=500)


class ArchitectureComponentCandidate(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    label: str = Field(min_length=2, max_length=160)
    description: str = Field(min_length=8, max_length=1000)
    category: Literal[
        "client_interface",
        "application_service",
        "data",
        "integration",
        "processing",
        "infrastructure",
        "other",
    ] = "other"
    supporting_requirement_titles: list[str] = Field(default_factory=list)
    required_decision_titles: list[str] = Field(default_factory=list)
    dependencies: list[ArchitectureDependencyCandidate] = Field(default_factory=list)
    evidence: list[EvidenceCandidate] = Field(default_factory=list)


class CapabilityCandidate(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    label: str = Field(min_length=2, max_length=160)
    description: str = Field(min_length=8, max_length=1000)
    registry_key: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    supporting_requirement_titles: list[str] = Field(default_factory=list, max_length=12)
    related_user_activities: list[str] = Field(default_factory=list, max_length=12)
    unresolved_decisions: list[str] = Field(default_factory=list, max_length=12)
    evidence: list[EvidenceCandidate] = Field(default_factory=list, max_length=8)
    origin: Literal["explicit", "inferred"] = "inferred"


class DecisionAlias(BaseModel):
    duplicate_title: str
    keep_title: str


class InvestigationAssessment(BaseModel):
    activity: str = Field(min_length=2, max_length=240)
    concern: str = Field(min_length=2, max_length=240)
    status: Literal["answered", "unresolved", "not_applicable", "dependent"]
    unknown: str = Field(default="", max_length=500)
    impact: str = Field(default="", max_length=500)
    prerequisite_decision: str | None = Field(default=None, max_length=240)
    decision_title: str | None = Field(default=None, max_length=240)
    question: str | None = Field(default=None, max_length=500)


class ComplexityAssessment(BaseModel):
    node_id: str = Field(min_length=2, max_length=80)
    status: Literal[
        "relevant_unresolved", "relevant_answered", "not_applicable",
        "conditional", "developer_owned", "insufficient_information",
    ]
    explanation: str = Field(min_length=5, max_length=500)
    evidence: list[EvidenceCandidate] = Field(default_factory=list, max_length=4)
    decision_title: str | None = Field(default=None, max_length=240)


class AnalysisCandidate(BaseModel):
    unsupported_claim_titles: list[str] = Field(default_factory=list, max_length=32)
    decision_aliases: list[DecisionAlias] = Field(default_factory=list, max_length=24)
    investigation_assessments: list[InvestigationAssessment] = Field(default_factory=list, max_length=48)
    complexity_assessments: list[ComplexityAssessment] = Field(default_factory=list, max_length=48)
    project_type: str = "general"
    domain_candidates: list[DomainCandidate] = Field(default_factory=list)
    goals: list[GoalCandidate] = Field(default_factory=list)
    workflows: list[WorkflowCandidate] = Field(default_factory=list)
    overview: str = ""
    objective: str = ""
    requirements: list[RequirementCandidate] = Field(default_factory=list)
    architecture_components: list[ArchitectureComponentCandidate] = Field(default_factory=list)
    capabilities: list[CapabilityCandidate] = Field(default_factory=list)
    deliverables: list[DeliverableCandidate] = Field(default_factory=list)
    questions: list[QuestionCandidate] = Field(default_factory=list)

    @field_validator("goals")
    @classmethod
    def goal_keys_are_unique(cls, values: list[GoalCandidate]) -> list[GoalCandidate]:
        keys = [goal.key for goal in values]
        if len(keys) != len(set(keys)):
            raise ValueError("Goal keys must be unique within an analysis.")
        return values

    @field_validator("workflows")
    @classmethod
    def workflow_keys_are_unique(cls, values: list[WorkflowCandidate]) -> list[WorkflowCandidate]:
        keys = [workflow.key for workflow in values]
        if len(keys) != len(set(keys)):
            raise ValueError("Workflow keys must be unique within an analysis.")
        return values

    @field_validator("architecture_components")
    @classmethod
    def architecture_component_keys_are_unique(
        cls, values: list[ArchitectureComponentCandidate]
    ) -> list[ArchitectureComponentCandidate]:
        keys = [item.key for item in values]
        if len(keys) != len(set(keys)):
            raise ValueError("Architecture component keys must be unique within an analysis.")
        return values

    @field_validator("capabilities")
    @classmethod
    def capability_keys_are_unique(
        cls, values: list[CapabilityCandidate]
    ) -> list[CapabilityCandidate]:
        keys = [item.key for item in values]
        if len(keys) != len(set(keys)):
            raise ValueError("Capability keys must be unique within an analysis.")
        return values


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)


class ProjectRead(BaseModel):
    id: str
    name: str
    created_at: datetime
    state_revision: int = 0


class ProjectChangeRead(BaseModel):
    id: str
    revision: int
    origin: str
    operation_type: str
    actor_id: str | None = None
    affected_ids: list[str]
    summary: str
    created_at: datetime


class SourceRead(BaseModel):
    media_refs: list[dict] | None = None
    id: str
    source_type: str
    original_text: str
    content_hash: str
    created_at: datetime


class ReviewedExcerpt(BaseModel):
    verified: bool = False
    upload_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    index: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=30000)


class AnalysisRequest(BaseModel):
    excerpts: list[ReviewedExcerpt] = Field(default_factory=list, max_length=500)
    source_text: str = Field(max_length=30000)
    source_type: str = "text"

    @field_validator("source_text")
    @classmethod
    def require_non_whitespace_source(cls, value: str, info) -> str:
        if not info.data.get("excerpts") and len(value.strip()) < 20:
            raise ValueError(
                "The client request must contain at least 20 non-whitespace characters."
            )
        return value


class EvidenceRead(BaseModel):
    source_id: str
    quote: str
    start_offset: int
    end_offset: int
    verified: bool = True


class RequirementRead(BaseModel):
    id: str
    title: str
    description: str
    category: str
    status: RequirementStatus
    kind: Literal["requirement", "decision"] = "requirement"
    applicability: RequirementApplicability = RequirementApplicability.applicable
    activation_reason: str = ""
    parent_requirement_ids: list[str] = Field(default_factory=list)
    parent_capability_keys: list[str] = Field(default_factory=list)
    active_parent_capability_keys: list[str] = Field(default_factory=list)
    canonical_value: str | list[str] | int | float | bool | None = None
    parent_goal_id: str | None = None
    importance: str
    decision_owner: str
    evidence: list[EvidenceRead]
    uncertainty_reason: str | None = None
    origin: str
    disposition: str = "included"
    review_state: str = "clear"
    conflicts: list[str] = Field(default_factory=list)


class GoalRead(BaseModel):
    id: str
    identity_key: str
    goal_type: Literal["business", "user"]
    description: str
    status: RequirementStatus
    evidence: list[EvidenceRead] = Field(default_factory=list)
    uncertainty_reason: str | None = None
    origin: str
    review_state: str


class WorkflowRead(BaseModel):
    id: str
    identity_key: str
    actor: str
    goal: str
    trigger: str
    preconditions: list[str]
    required_information: list[str] = Field(default_factory=list)
    steps: list[str]
    expected_outcome: str
    alternatives: list[str]
    failure_scenarios: list[str]
    business_rules: list[str] = Field(default_factory=list)
    state_transitions: list[str] = Field(default_factory=list)
    recovery_paths: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    related_goal_ids: list[str]
    related_requirement_ids: list[str]
    evidence: list[EvidenceRead]
    origin: str
    review_state: str
    uncertainty_reason: str | None = None


class WorkflowUpdate(BaseModel):
    actor: str | None = Field(default=None, min_length=2, max_length=160)
    goal: str | None = Field(default=None, min_length=3, max_length=500)
    trigger: str | None = Field(default=None, max_length=500)
    preconditions: list[str] | None = Field(default=None, max_length=12)
    required_information: list[str] | None = Field(default=None, max_length=16)
    steps: list[str] | None = Field(default=None, min_length=1, max_length=16)
    expected_outcome: str | None = Field(default=None, max_length=500)
    alternatives: list[str] | None = Field(default=None, max_length=12)
    failure_scenarios: list[str] | None = Field(default=None, max_length=12)
    business_rules: list[str] | None = Field(default=None, max_length=16)
    state_transitions: list[str] | None = Field(default=None, max_length=16)
    recovery_paths: list[str] | None = Field(default=None, max_length=12)
    acceptance_criteria: list[str] | None = Field(default=None, max_length=12)
    review_state: Literal["required", "accepted", "rejected"] | None = None


class ReviewItem(BaseModel):
    title: str
    reason: str


class QuestionRead(BaseModel):
    id: str
    text: str
    why_it_matters: str
    priority: str
    related_requirement_ids: list[str]
    internal_intent: str = ""
    question_type: Literal[
        "single_choice",
        "multiple_choice",
        "short_text",
        "long_text",
        "number",
        "date",
        "budget",
        "yes_no",
    ] = "short_text"
    options: list[dict] = Field(default_factory=list)
    help_text: str = ""
    manually_reviewed: bool = False


class QuestionnaireDraftRead(BaseModel):
    project_id: str
    project_revision: int
    revision: int
    questions: list[QuestionRead]


class QuestionUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=5, max_length=500)
    why_it_matters: str | None = Field(default=None, max_length=500)
    priority: Literal["low", "medium", "high", "critical"] | None = None
    internal_intent: str | None = Field(default=None, max_length=500)
    question_type: (
        Literal[
            "single_choice",
            "multiple_choice",
            "short_text",
            "long_text",
            "number",
            "date",
            "budget",
            "yes_no",
        ]
        | None
    ) = None
    options: list[dict] | None = None
    help_text: str | None = Field(default=None, max_length=500)
    active: bool | None = None
    position: int | None = Field(default=None, ge=0, le=100)


class BriefRead(BaseModel):
    overview: str
    objective: str
    project_type: str
    goals: list[GoalRead] = Field(default_factory=list)
    workflows: list[WorkflowRead] = Field(default_factory=list)
    deliverables: list[str]
    requirements: list[RequirementRead]
    open_questions: list[QuestionRead]
    completion_note: str
    edited_text: str | None = None
    draft_revision: int | None = None
    review_items: list[ReviewItem] = Field(default_factory=list)
    project_revision: int | None = None
    discovery_coverage: "DiscoveryCoverageRead" = Field(
        default_factory=lambda: DiscoveryCoverageRead()
    )


class DiscoveryCoverageRecord(BaseModel):
    id: str
    capability_id: str
    capability_key: str
    capability_label: str
    dimension: str
    dimension_label: str
    applicability: Literal["applicable", "conditional", "not_applicable", "undecided"]
    state: Literal[
        "understood", "partially_understood", "unclear", "unexplored",
        "conditional", "not_applicable", "awaiting_review",
    ]
    requirement_ids: list[str] = Field(default_factory=list)
    rationale: str
    impact: Literal["low", "medium", "high", "critical"]
    review_state: str


class DiscoveryGapRead(BaseModel):
    id: str
    capability_id: str
    capability_key: str
    capability_label: str
    dimension: str
    dimension_label: str
    state: str
    reason: str
    requirement_ids: list[str] = Field(default_factory=list)
    owner: Literal["client", "developer", "joint", "external_stakeholder"]
    recommended_action: Literal["ask_client", "developer_review", "review_capability"]
    impact: Literal["low", "medium", "high", "critical"]


class DiscoveryCoverageRead(BaseModel):
    records: list[DiscoveryCoverageRecord] = Field(default_factory=list)
    gaps: list[DiscoveryGapRead] = Field(default_factory=list)
    summary: dict[str, int] = Field(default_factory=dict)


class AnalysisResponse(BaseModel):
    reevaluation: dict | None = None
    project: ProjectRead
    source_id: str
    cache_hit: bool
    model_id: str
    brief: BriefRead
    gap_investigation: dict = Field(default_factory=dict)


class RequirementUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    description: str | None = Field(default=None, max_length=2000)
    status: RequirementStatus | None = None
    importance: str | None = None
    disposition: Literal["included", "excluded", "uncertain"] | None = None


class BriefUpdate(BaseModel):
    edited_text: str = Field(max_length=60000)


class ProjectGraphRead(BaseModel):
    nodes: list[dict]
    edges: list[dict]
    blockers: list[dict]
    dependency_view: dict = Field(default_factory=dict)
    blocker_roots: list[dict] = Field(default_factory=list)
    project_revision: int = 0
    blocker_calculation_state: Literal["evaluated", "not_analyzed"] = "not_analyzed"


class ArchitectureComponentUpdate(BaseModel):
    status: Literal["proposed", "approved", "rejected"] | None = None
    applicability: Literal["applicable", "conditional", "not_applicable", "undecided"] | None = None
    label: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, min_length=2, max_length=1000)
    acknowledge_issue_keys: list[str] = Field(default_factory=list, max_length=20)


class ProjectCapabilityUpdate(BaseModel):
    review_state: Literal["approved", "rejected"]

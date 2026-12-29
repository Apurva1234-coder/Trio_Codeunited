from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.database import Base


def now_utc() -> datetime:
    return datetime.now(UTC)


class SecurityCounter(Base):
    __tablename__ = "security_counters"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ProcessingConsent(Base):
    __tablename__ = "processing_consents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    actor_key: Mapped[str] = mapped_column(String(64), index=True)
    scope_key: Mapped[str] = mapped_column(String(64))
    notice_version: Mapped[str] = mapped_column(String(32))
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ProcessingLease(Base):
    __tablename__ = "processing_leases"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str] = mapped_column(String(36))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


json_type = JSON().with_variant(JSONB, "postgresql")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    state_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scope_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )
    sources: Mapped[list["Source"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    requirements: Mapped[list["Requirement"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    analyses: Mapped[list["AnalysisRun"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    brief_draft: Mapped["BriefDraft | None"] = relationship(
        back_populates="project", cascade="all, delete-orphan", uselist=False
    )
    changes: Mapped[list["ProjectChange"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="ProjectChange.revision"
    )
    memberships: Mapped[list["ProjectMembership"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    goals: Mapped[list["ProjectGoal"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    workflows: Mapped[list["ProjectWorkflow"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    memberships: Mapped[list["ProjectMembership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UploadArtifact(Base):
    """Durable processing metadata for an uploaded file stored in object storage."""

    __tablename__ = "upload_artifacts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    details: Mapped[dict] = mapped_column(json_type, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )


class ProjectMembership(Base):
    __tablename__ = "project_memberships"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_membership"),
        CheckConstraint("role IN ('owner', 'editor', 'viewer')", name="ck_project_membership_role"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(24), default="owner", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    project: Mapped[Project] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(back_populates="memberships")


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ProjectChange(Base):
    __tablename__ = "project_changes"
    __table_args__ = (
        UniqueConstraint("project_id", "revision", name="uq_project_change_revision"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    origin: Mapped[str] = mapped_column(String(24), nullable=False)
    operation_type: Mapped[str] = mapped_column(String(48), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    affected_ids: Mapped[list] = mapped_column(json_type, default=list)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    project: Mapped[Project] = relationship(back_populates="changes")


class Source(Base):
    __tablename__ = "sources"
    media_refs: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(32), default="text")
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    project: Mapped[Project] = relationship(back_populates="sources")


class ProjectGoal(Base):
    __tablename__ = "project_goals"
    __table_args__ = (
        UniqueConstraint("project_id", "identity_key", name="uq_project_goal_identity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    identity_key: Mapped[str] = mapped_column(String(240), nullable=False)
    goal_type: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    evidence: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    uncertainty_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    origin: Mapped[str] = mapped_column(String(24), default="ai", nullable=False)
    manual_fields: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    review_state: Mapped[str] = mapped_column(String(24), default="clear", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )
    project: Mapped[Project] = relationship(back_populates="goals")


class ProjectWorkflow(Base):
    __tablename__ = "project_workflows"
    __table_args__ = (
        UniqueConstraint("project_id", "identity_key", name="uq_project_workflow_identity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    identity_key: Mapped[str] = mapped_column(String(240), nullable=False)
    actor: Mapped[str] = mapped_column(String(160), nullable=False)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    trigger: Mapped[str] = mapped_column(Text, default="", nullable=False)
    preconditions: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    required_information: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    steps: Mapped[list] = mapped_column(json_type, nullable=False)
    expected_outcome: Mapped[str] = mapped_column(Text, default="", nullable=False)
    alternatives: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    failure_scenarios: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    business_rules: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    state_transitions: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    recovery_paths: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    acceptance_criteria: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    related_goal_ids: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    related_requirement_ids: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    evidence: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    uncertainty_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    origin: Mapped[str] = mapped_column(String(24), default="ai", nullable=False)
    manual_fields: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    review_state: Mapped[str] = mapped_column(String(24), default="clear", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )
    project: Mapped[Project] = relationship(back_populates="workflows")


class Requirement(Base):
    __tablename__ = "requirements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    parent_goal_id: Mapped[str | None] = mapped_column(
        ForeignKey(
            "project_goals.id",
            ondelete="SET NULL",
            name="fk_requirements_parent_goal_id_project_goals",
        ),
        nullable=True,
        index=True,
    )
    identity_key: Mapped[str] = mapped_column(String(240), default="", index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(80), default="general")
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(24), default="requirement", server_default="requirement", nullable=False
    )
    applicability: Mapped[str] = mapped_column(
        String(24), default="applicable", server_default="applicable", nullable=False
    )
    importance: Mapped[str] = mapped_column(String(24), default="medium")
    decision_owner: Mapped[str] = mapped_column(String(24), default="client")
    evidence: Mapped[list] = mapped_column(json_type, default=list)
    uncertainty_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    activation_reason: Mapped[str] = mapped_column(
        Text, default="", server_default="", nullable=False
    )
    parent_requirement_ids: Mapped[list] = mapped_column(
        json_type, default=list, server_default="[]", nullable=False
    )
    parent_capability_keys: Mapped[list] = mapped_column(
        json_type, default=list, server_default="[]", nullable=False
    )
    active_parent_capability_keys: Mapped[list] = mapped_column(
        json_type, default=list, server_default="[]", nullable=False
    )
    canonical_value: Mapped[object | None] = mapped_column(json_type, nullable=True)
    origin: Mapped[str] = mapped_column(String(24), default="ai")
    manual_fields: Mapped[list] = mapped_column(json_type, default=list)
    disposition: Mapped[str] = mapped_column(String(24), default="included")
    review_state: Mapped[str] = mapped_column(String(24), default="clear")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )
    project: Mapped[Project] = relationship(back_populates="requirements")
    evidence_links: Mapped[list["RequirementEvidence"]] = relationship(
        back_populates="requirement", cascade="all, delete-orphan"
    )
    conflicts: Mapped[list["RequirementConflict"]] = relationship(
        back_populates="requirement", cascade="all, delete-orphan"
    )


class RequirementEvidence(Base):
    __tablename__ = "requirement_evidence"
    __table_args__ = (
        UniqueConstraint(
            "requirement_id", "source_id", "quote", name="uq_requirement_evidence_quote"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    requirement_id: Mapped[str] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    verified: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    requirement: Mapped[Requirement] = relationship(back_populates="evidence_links")
    source: Mapped[Source] = relationship()


class RequirementConflict(Base):
    __tablename__ = "requirement_conflicts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    requirement_id: Mapped[str] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    previous_disposition: Mapped[str] = mapped_column(String(24), nullable=False)
    incoming_disposition: Mapped[str] = mapped_column(String(24), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    review_details: Mapped[dict] = mapped_column(
        json_type, default=dict, server_default="{}", nullable=False
    )
    resolution_status: Mapped[str] = mapped_column(String(24), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    requirement: Mapped[Requirement] = relationship(back_populates="conflicts")
    source: Mapped[Source] = relationship()


class ProjectCapability(Base):
    """A normalized ability supported by one or more project requirements."""

    __tablename__ = "project_capabilities"
    __table_args__ = (
        UniqueConstraint("project_id", "capability_key", name="uq_project_capability"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    capability_key: Mapped[str] = mapped_column(String(100), nullable=False)
    label: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    requirement_ids: Mapped[list] = mapped_column(json_type, default=list)
    decision_proposals: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    provenance: Mapped[str] = mapped_column(String(24), default="evidence")
    review_state: Mapped[str] = mapped_column(String(24), default="clear", nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )


class ArchitectureComponent(Base):
    """Persisted logical component proposal, kept separate from implementation choices."""

    __tablename__ = "architecture_components"
    __table_args__ = (UniqueConstraint("project_id", "component_key", name="uq_project_component"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    component_key: Mapped[str] = mapped_column(String(100), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="other", nullable=False)
    applicability: Mapped[str] = mapped_column(String(24), default="undecided", nullable=False)
    evidence: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="proposed")
    provenance: Mapped[str] = mapped_column(String(24), default="registry")
    manually_reviewed: Mapped[bool] = mapped_column(default=False, nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)
    requirement_ids: Mapped[list] = mapped_column(json_type, default=list)
    active_requirement_ids: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    review_issues: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )


class ProjectRelationship(Base):
    """Typed, project-scoped edge. Direction is source node -> target node."""

    __tablename__ = "project_relationships"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "source_type",
            "source_id",
            "target_type",
            "target_id",
            "relationship_type",
            name="uq_project_relationship",
        ),
        CheckConstraint(
            "relationship_type IN ('requires', 'depends_on', 'optional_depends_on', 'conditional_on', 'integrates_with', 'communicates_with', 'reads_from', 'writes_to', 'enables', 'blocks', 'conflicts')",
            name="ck_project_relationship_type",
        ),
        CheckConstraint(
            "source_type IN ('project', 'requirement', 'capability', 'component') AND "
            "target_type IN ('project', 'requirement', 'capability', 'component')",
            name="ck_project_relationship_node_types",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(24), nullable=False)
    blocking: Mapped[bool] = mapped_column(default=False, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="")
    provenance: Mapped[str] = mapped_column(String(24), default="registry")
    dependency_details: Mapped[dict] = mapped_column(
        json_type, default=dict, server_default="{}", nullable=False
    )
    active: Mapped[bool] = mapped_column(default=True, server_default="true", nullable=False)
    revision_history: Mapped[list] = mapped_column(
        json_type, default=list, server_default="[]", nullable=False
    )


class QuestionnaireDraft(Base):
    __tablename__ = "questionnaire_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True, index=True
    )
    project_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )
    questions: Mapped[list["ClarificationQuestion"]] = relationship(
        back_populates="draft",
        cascade="all, delete-orphan",
        order_by="ClarificationQuestion.position",
    )


class ClarificationQuestion(Base):
    __tablename__ = "clarification_questions"
    __table_args__ = (UniqueConstraint("draft_id", "stable_key", name="uq_draft_question_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    draft_id: Mapped[str] = mapped_column(
        ForeignKey("questionnaire_drafts.id", ondelete="CASCADE"), index=True
    )
    stable_key: Mapped[str] = mapped_column(String(64), nullable=False)
    internal_intent: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    why_it_matters: Mapped[str] = mapped_column(Text, default="")
    question_type: Mapped[str] = mapped_column(String(24), default="short_text")
    options: Mapped[list] = mapped_column(json_type, default=list)
    help_text: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(24), default="medium")
    related_requirement_ids: Mapped[list] = mapped_column(json_type, default=list)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)
    manually_reviewed: Mapped[bool] = mapped_column(default=False, nullable=False)
    manual_fields: Mapped[list] = mapped_column(json_type, default=list)
    draft: Mapped[QuestionnaireDraft] = relationship(back_populates="questions")


class QuestionnaireShare(Base):
    __tablename__ = "questionnaire_shares"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    draft_id: Mapped[str] = mapped_column(
        ForeignKey("questionnaire_drafts.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    questionnaire_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    project_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    question_snapshot: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    initial_language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class QuestionnaireResponse(Base):
    __tablename__ = "questionnaire_responses"
    __table_args__ = (
        UniqueConstraint(
            "share_id", "idempotency_key", name="uq_questionnaire_response_idempotency"
        ),
        UniqueConstraint("share_id", name="uq_questionnaire_response_share"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    share_id: Mapped[str] = mapped_column(
        ForeignKey("questionnaire_shares.id", ondelete="CASCADE"), index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    questionnaire_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    project_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    client_name: Mapped[str] = mapped_column(String(160), default="")
    updated_requirement_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    answers: Mapped[list["QuestionnaireAnswer"]] = relationship(
        back_populates="response", cascade="all, delete-orphan"
    )


class QuestionnaireAnswer(Base):
    __tablename__ = "questionnaire_answers"
    __table_args__ = (
        UniqueConstraint("response_id", "question_id", name="uq_response_question_answer"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    response_id: Mapped[str] = mapped_column(
        ForeignKey("questionnaire_responses.id", ondelete="CASCADE"), index=True
    )
    question_id: Mapped[str] = mapped_column(String(36), nullable=False)
    answer_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(
        json_type, nullable=True
    )
    answer_text: Mapped[str] = mapped_column(Text, default="")
    validation_result: Mapped[dict | None] = mapped_column(json_type, nullable=True)
    language_code: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    translated_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    translation_status: Mapped[str] = mapped_column(
        String(24), default="not_needed", nullable=False
    )
    translation_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    corrected_translation: Mapped[str | None] = mapped_column(Text, nullable=True)
    translation_corrected_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    translation_corrected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source_id: Mapped[str] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), nullable=False
    )
    response: Mapped[QuestionnaireResponse] = relationship(back_populates="answers")


class TranslationCache(Base):
    __tablename__ = "translation_cache"
    __table_args__ = (
        UniqueConstraint("project_id", "cache_key", name="uq_project_translation_cache_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    cache_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_language: Mapped[str] = mapped_column(String(8), nullable=False)
    target_language: Mapped[str] = mapped_column(String(8), nullable=False)
    model_version: Mapped[str] = mapped_column(String(160), nullable=False)
    preprocessing_version: Mapped[str] = mapped_column(String(80), nullable=False)
    terminology_version: Mapped[str] = mapped_column(String(160), nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, nullable=False)
    inference_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hit_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class ProjectApprovalLink(Base):
    __tablename__ = "project_approval_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    project_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    scope_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    brief_draft_revision: Mapped[int] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ProjectApproval(Base):
    __tablename__ = "project_approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    link_id: Mapped[str] = mapped_column(
        ForeignKey("project_approval_links.id", ondelete="RESTRICT"), unique=True, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    project_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    scope_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    brief_draft_revision: Mapped[int] = mapped_column(Integer, nullable=True)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    client_name: Mapped[str] = mapped_column(String(160), nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    model_id: Mapped[str] = mapped_column(String(120))
    harness_version: Mapped[str] = mapped_column(String(32), default="0.1.0")
    schema_version: Mapped[str] = mapped_column(String(32), default="0.1.0")
    operation_type: Mapped[str] = mapped_column(String(32), default="initial_extraction")
    result: Mapped[dict] = mapped_column(json_type, default=dict)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    project: Mapped[Project] = relationship(back_populates="analyses")
    source: Mapped[Source | None] = relationship()


class AnalysisCache(Base):
    __tablename__ = "analysis_cache"
    __table_args__ = (
        UniqueConstraint("project_id", "cache_key", name="uq_analysis_cache_project_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    cache_key: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[dict] = mapped_column(json_type, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class BriefDraft(Base):
    __tablename__ = "brief_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True, index=True
    )
    edited_text: Mapped[str] = mapped_column(Text, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )
    project: Mapped[Project] = relationship(back_populates="brief_draft")

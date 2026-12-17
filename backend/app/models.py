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


json_type = JSON().with_variant(JSONB, "postgresql")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    state_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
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

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(32), default="text")
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    project: Mapped[Project] = relationship(back_populates="sources")


class Requirement(Base):
    __tablename__ = "requirements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    identity_key: Mapped[str] = mapped_column(String(240), default="", index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(80), default="general")
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    importance: Mapped[str] = mapped_column(String(24), default="medium")
    decision_owner: Mapped[str] = mapped_column(String(24), default="client")
    evidence: Mapped[list] = mapped_column(json_type, default=list)
    uncertainty_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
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
    resolution_status: Mapped[str] = mapped_column(String(24), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    requirement: Mapped[Requirement] = relationship(back_populates="conflicts")
    source: Mapped[Source] = relationship()


class ProjectCapability(Base):
    """A normalized ability supported by one or more project requirements."""

    __tablename__ = "project_capabilities"
    __table_args__ = (UniqueConstraint("project_id", "capability_key", name="uq_project_capability"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    capability_key: Mapped[str] = mapped_column(String(100), nullable=False)
    requirement_ids: Mapped[list] = mapped_column(json_type, default=list)
    provenance: Mapped[str] = mapped_column(String(24), default="evidence")
    active: Mapped[bool] = mapped_column(default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ArchitectureComponent(Base):
    """Persisted logical component proposal, kept separate from implementation choices."""

    __tablename__ = "architecture_components"
    __table_args__ = (UniqueConstraint("project_id", "component_key", name="uq_project_component"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    component_key: Mapped[str] = mapped_column(String(100), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="proposed")
    provenance: Mapped[str] = mapped_column(String(24), default="registry")
    manually_reviewed: Mapped[bool] = mapped_column(default=False, nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)
    requirement_ids: Mapped[list] = mapped_column(json_type, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ProjectRelationship(Base):
    """Typed, project-scoped edge. Direction is source node -> target node."""

    __tablename__ = "project_relationships"
    __table_args__ = (
        UniqueConstraint("project_id", "source_type", "source_id", "target_type", "target_id", "relationship_type", name="uq_project_relationship"),
        CheckConstraint(
            "relationship_type IN ('requires', 'depends_on', 'enables', 'blocks', 'conflicts')",
            name="ck_project_relationship_type",
        ),
        CheckConstraint(
            "source_type IN ('project', 'requirement', 'capability', 'component') AND "
            "target_type IN ('project', 'requirement', 'capability', 'component')",
            name="ck_project_relationship_node_types",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(24), nullable=False)
    blocking: Mapped[bool] = mapped_column(default=False, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="")
    provenance: Mapped[str] = mapped_column(String(24), default="registry")


class QuestionnaireDraft(Base):
    __tablename__ = "questionnaire_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True, index=True)
    project_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    questions: Mapped[list["ClarificationQuestion"]] = relationship(
        back_populates="draft", cascade="all, delete-orphan", order_by="ClarificationQuestion.position"
    )


class ClarificationQuestion(Base):
    __tablename__ = "clarification_questions"
    __table_args__ = (UniqueConstraint("draft_id", "stable_key", name="uq_draft_question_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    draft_id: Mapped[str] = mapped_column(ForeignKey("questionnaire_drafts.id", ondelete="CASCADE"), index=True)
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

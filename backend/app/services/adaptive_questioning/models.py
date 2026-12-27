from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models import json_type, now_utc


class AdaptiveQuestionnaireSession(Base):
    __tablename__ = "adaptive_questionnaire_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    share_id: Mapped[str] = mapped_column(
        ForeignKey("questionnaire_shares.id", ondelete="CASCADE"), unique=True
    )
    revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    answers: Mapped[dict] = mapped_column(json_type, default=dict, nullable=False)
    history: Mapped[list] = mapped_column(json_type, default=list, nullable=False)
    state: Mapped[str] = mapped_column(String(24), default="open", nullable=False)
    submission_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )

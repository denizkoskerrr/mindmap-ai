"""Normalized learning domain tables."""

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.import_tracking import DatasetImport

question_topics = Table(
    "question_topics",
    Base.metadata,
    Column(
        "question_id",
        Uuid(as_uuid=True),
        ForeignKey("questions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "topic_id",
        Uuid(as_uuid=True),
        ForeignKey("topics.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class User(Base):
    """A learner account; synthetic accounts are explicitly marked."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), unique=True, nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    study_sessions: Mapped[list["StudySession"]] = relationship(back_populates="user")
    knowledge_states: Mapped[list["KnowledgeState"]] = relationship(back_populates="user")


class Subject(Base):
    """An academic subject containing a hierarchy of topics."""

    __tablename__ = "subjects"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    topics: Mapped[list["Topic"]] = relationship(back_populates="subject")
    questions: Mapped[list["Question"]] = relationship(back_populates="subject")


class Topic(Base):
    """A subject topic that may have one parent topic."""

    __tablename__ = "topics"
    __table_args__ = (UniqueConstraint("subject_id", "code", name="uq_topic_subject_code"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    subject_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("topics.id", ondelete="SET NULL")
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    subject: Mapped[Subject] = relationship(back_populates="topics")
    parent: Mapped["Topic | None"] = relationship(remote_side="Topic.id", back_populates="children")
    children: Mapped[list["Topic"]] = relationship(back_populates="parent")
    questions: Mapped[list["Question"]] = relationship(
        secondary=question_topics, back_populates="topics"
    )
    knowledge_states: Mapped[list["KnowledgeState"]] = relationship(back_populates="topic")


class Question(Base):
    """An assessment item, optionally associated with multiple topics."""

    __tablename__ = "questions"
    __table_args__ = (
        CheckConstraint("difficulty >= 0 AND difficulty <= 1", name="ck_question_difficulty_range"),
        UniqueConstraint("subject_id", "code", name="uq_question_subject_code"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    subject_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(96), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[float] = mapped_column(nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    subject: Mapped[Subject] = relationship(back_populates="questions")
    topics: Mapped[list[Topic]] = relationship(
        secondary=question_topics, back_populates="questions"
    )
    responses: Mapped[list["StudentResponse"]] = relationship(back_populates="question")

    @property
    def topic_ids(self) -> list[UUID]:
        """Expose related topic identifiers to the API read schema."""
        return [topic.id for topic in self.topics]


class StudySession(Base):
    """A learner's bounded study activity."""

    __tablename__ = "study_sessions"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    user: Mapped[User] = relationship(back_populates="study_sessions")
    responses: Mapped[list["StudentResponse"]] = relationship(back_populates="study_session")


class StudentResponse(Base):
    """One answer attempt; responses are append-only observations."""

    __tablename__ = "student_responses"
    __table_args__ = (
        CheckConstraint("response_time_ms >= 0", name="ck_response_time_nonnegative"),
        CheckConstraint(
            "source_row_number IS NULL OR source_row_number > 0",
            name="ck_student_responses_source_row_positive",
        ),
        CheckConstraint(
            "(dataset_import_id IS NULL AND source_row_number IS NULL) "
            "OR (dataset_import_id IS NOT NULL AND source_row_number IS NOT NULL)",
            name="ck_student_responses_import_lineage_pair",
        ),
        Index("ix_student_responses_session_time", "study_session_id", "responded_at"),
        UniqueConstraint(
            "dataset_import_id", "source_row_number", name="uq_student_responses_import_row"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    study_session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("study_sessions.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False
    )
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    response_time_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    responded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dataset_import_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_imports.id", ondelete="RESTRICT")
    )
    source_row_number: Mapped[int | None] = mapped_column(Integer)

    study_session: Mapped[StudySession] = relationship(back_populates="responses")
    question: Mapped[Question] = relationship(back_populates="responses")
    dataset_import: Mapped["DatasetImport | None"] = relationship(back_populates="responses")


class KnowledgeState(Base):
    """A dated estimate for one user's knowledge of one topic."""

    __tablename__ = "knowledge_states"
    __table_args__ = (
        CheckConstraint(
            "mastery_probability >= 0 AND mastery_probability <= 1",
            name="ck_mastery_probability_range",
        ),
        Index("ix_knowledge_states_user_topic_time", "user_id", "topic_id", "estimated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    mastery_probability: Mapped[float] = mapped_column(nullable=False)
    estimated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    method: Mapped[str] = mapped_column(String(80), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    user: Mapped[User] = relationship(back_populates="knowledge_states")
    topic: Mapped[Topic] = relationship(back_populates="knowledge_states")

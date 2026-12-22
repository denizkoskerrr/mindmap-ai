"""Pydantic input and output schemas for the learning data model."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    """Fields accepted when creating a learner account."""

    display_name: str = Field(min_length=1, max_length=120)
    email: EmailStr | None = None


class UserRead(UserCreate):
    """Public learner fields returned by the API."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    is_synthetic: bool
    created_at: datetime


class SubjectCreate(BaseModel):
    """Fields accepted when creating an academic subject."""

    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None


class SubjectRead(SubjectCreate):
    """Persisted academic subject fields."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    is_synthetic: bool


class TopicCreate(BaseModel):
    """Fields accepted when creating a subject topic."""

    subject_id: UUID
    parent_id: UUID | None = None
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None


class TopicRead(TopicCreate):
    """Persisted topic fields."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    is_synthetic: bool


class QuestionCreate(BaseModel):
    """Fields accepted when creating a question."""

    subject_id: UUID
    topic_ids: list[UUID] = Field(default_factory=list)
    code: str = Field(min_length=1, max_length=96)
    prompt: str = Field(min_length=1)
    difficulty: float = Field(ge=0, le=1)


class QuestionRead(BaseModel):
    """Question response with associated topic identifiers."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    subject_id: UUID
    topic_ids: list[UUID]
    code: str
    prompt: str
    difficulty: float
    is_synthetic: bool


class StudySessionCreate(BaseModel):
    """Fields accepted when starting a study session."""

    user_id: UUID
    started_at: datetime


class StudySessionRead(StudySessionCreate):
    """Persisted study session fields."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    ended_at: datetime | None
    is_synthetic: bool


class StudentResponseCreate(BaseModel):
    """Fields accepted when recording one answer attempt."""

    study_session_id: UUID
    question_id: UUID
    is_correct: bool
    response_time_ms: int = Field(ge=0)
    responded_at: datetime


class StudentResponseRead(StudentResponseCreate):
    """Persisted response fields."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    is_synthetic: bool


class KnowledgeStateCreate(BaseModel):
    """Fields accepted when storing a dated knowledge estimate."""

    user_id: UUID
    topic_id: UUID
    mastery_probability: float = Field(ge=0, le=1)
    estimated_at: datetime
    method: str = Field(min_length=1, max_length=80)


class KnowledgeStateRead(KnowledgeStateCreate):
    """Persisted knowledge estimate fields."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    is_synthetic: bool

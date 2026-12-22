"""Validated schemas for dataset records and provenance."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InteractionRecord(BaseModel):
    """One student answer event in the portable interaction CSV format."""

    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(min_length=1, max_length=80)
    session_id: str = Field(min_length=1, max_length=100)
    topic_id: str = Field(min_length=1, max_length=80)
    question_id: str = Field(min_length=1, max_length=80)
    difficulty: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    is_correct: bool
    response_time_ms: int = Field(ge=0)
    responded_at: datetime
    is_synthetic: bool

    @field_validator("student_id", "topic_id", "question_id")
    @classmethod
    def reject_nul_in_database_bound_ids(cls, value: str) -> str:
        """Reject raw identifiers that PostgreSQL VARCHAR cannot store."""
        if "\x00" in value:
            raise ValueError("database-bound external IDs must not contain NUL")
        return value


class DatasetProvenance(BaseModel):
    """Source and processing information kept beside a data artifact."""

    model_config = ConfigDict(extra="forbid")

    dataset_name: str = Field(min_length=1, max_length=120)
    source: str = Field(min_length=1, max_length=500)
    license: str = Field(min_length=1, max_length=200)
    version: str = Field(min_length=1, max_length=80)
    retrieved_at: datetime | None = None
    is_synthetic: bool
    sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")
    processing_version: str | None = None

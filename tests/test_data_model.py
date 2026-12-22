"""Tests for relational metadata and typed domain schemas."""

from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import configure_mappers

from app import models
from app.db.base import Base
from app.schemas.learning import KnowledgeStateCreate, QuestionCreate, StudentResponseCreate


def test_relational_models_have_expected_tables_and_valid_relationships() -> None:
    """The complete schema registers cleanly and its relationships resolve."""
    configure_mappers()
    assert set(Base.metadata.tables) == {
        "users",
        "subjects",
        "topics",
        "questions",
        "question_topics",
        "study_sessions",
        "student_responses",
        "knowledge_states",
        "datasets",
        "dataset_imports",
        "external_identities",
    }
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    assert set(Base.metadata.tables).issubset(set(inspect(engine).get_table_names()))
    engine.dispose()
    assert models.User.__tablename__ == "users"


@pytest.mark.parametrize("probability", [-0.01, 1.01])
def test_knowledge_state_rejects_probability_outside_unit_interval(probability: float) -> None:
    """Knowledge-state schema prevents impossible probability values."""
    with pytest.raises(ValidationError):
        KnowledgeStateCreate(
            user_id=uuid4(),
            topic_id=uuid4(),
            mastery_probability=probability,
            estimated_at="2025-01-01T00:00:00Z",
            method="unmodeled-placeholder",
        )


def test_question_and_response_schemas_validate_ranges() -> None:
    """Question difficulty and response duration are range checked."""
    with pytest.raises(ValidationError):
        QuestionCreate(subject_id=uuid4(), code="q1", prompt="Prompt", difficulty=1.2)
    with pytest.raises(ValidationError):
        StudentResponseCreate(
            study_session_id=uuid4(),
            question_id=uuid4(),
            is_correct=True,
            response_time_ms=-50,
            responded_at="2025-01-01T00:00:00Z",
        )

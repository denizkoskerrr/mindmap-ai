"""Constraint and relationship tests for import provenance models."""

from datetime import UTC, datetime
from uuid import uuid4, uuid5

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, configure_mappers

from app.core.uuid_namespace import PROJECT_UUID_NAMESPACE
from app.db.base import Base
from app.models import Dataset, DatasetImport, ExternalIdentity, Question, StudentResponse
from app.models.learning import StudySession, Subject, Topic, User


@pytest.fixture
def db_session() -> Session:
    """Create a fresh SQLite schema for constraints supported by SQLite."""
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def make_dataset(session: Session, key: str = "fixture-v1") -> Dataset:
    """Add and flush a dataset used by constraint tests."""
    dataset = Dataset(
        dataset_key=key,
        name="Fixture dataset",
        source="Local test fixture",
        license="Not applicable",
        source_version="1.0",
        is_synthetic=True,
    )
    session.add(dataset)
    session.flush()
    return dataset


def make_import(session: Session, dataset_id: object) -> DatasetImport:
    """Build an import with valid provenance fields."""
    return DatasetImport(
        dataset_id=dataset_id,
        source_sha256="a" * 64,
        processed_sha256="b" * 64,
        processing_version="1.0.0",
        manifest_snapshot={"is_synthetic": True, "version": "1.0"},
        source_row_count=1,
        response_row_count=1,
    )


def make_response(session: Session, **lineage: object) -> StudentResponse:
    """Create a response with required legacy-domain parents."""
    user = User(display_name="Synthetic learner", is_synthetic=True)
    subject = Subject(code=f"SUB-{uuid4().hex[:8]}", name="Fixture", is_synthetic=True)
    topic = Topic(
        subject=subject,
        code=f"TOP-{uuid4().hex[:8]}",
        name="Fixture topic",
        is_synthetic=True,
    )
    question = Question(
        subject=subject,
        code=f"QUE-{uuid4().hex[:8]}",
        prompt="Fixture placeholder",
        difficulty=0.5,
        is_synthetic=True,
        topics=[topic],
    )
    study_session = StudySession(
        user=user,
        started_at=datetime(2025, 1, 1, tzinfo=UTC),
        is_synthetic=True,
    )
    response = StudentResponse(
        study_session=study_session,
        question=question,
        is_correct=True,
        response_time_ms=100,
        responded_at=datetime(2025, 1, 1, tzinfo=UTC),
        is_synthetic=True,
        **lineage,
    )
    session.add(response)
    session.flush()
    return response


def test_new_models_register_tables_and_relationships() -> None:
    """Import models and ORM relationships resolve without circular imports."""
    configure_mappers()
    assert {"datasets", "dataset_imports", "external_identities"}.issubset(Base.metadata.tables)
    assert "dataset_import_id" in StudentResponse.__table__.c
    assert "source_row_number" in StudentResponse.__table__.c


def test_dataset_key_is_unique(db_session: Session) -> None:
    """Dataset keys are stable unique identities."""
    make_dataset(db_session)
    db_session.commit()

    db_session.add(
        Dataset(
            dataset_key="fixture-v1",
            name="Duplicate",
            source="Local test fixture",
            license="Not applicable",
            source_version="1.0",
            is_synthetic=True,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_dataset_import_content_is_idempotency_key(db_session: Session) -> None:
    """Dataset, processed bytes, and processor version are unique together."""
    dataset = make_dataset(db_session)
    db_session.add(make_import(db_session, dataset.id))
    db_session.commit()

    db_session.add(make_import(db_session, dataset.id))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_external_identity_unique_keys_are_dataset_scoped(db_session: Session) -> None:
    """External and internal entity mappings are unique within dataset/type."""
    first_dataset = make_dataset(db_session, "fixture-v1")
    second_dataset = make_dataset(db_session, "fixture-v2")
    internal_id = uuid4()
    db_session.add_all(
        [
            ExternalIdentity(
                dataset_id=first_dataset.id,
                entity_type="topic",
                external_id="topic-001",
                internal_id=internal_id,
            ),
            ExternalIdentity(
                dataset_id=second_dataset.id,
                entity_type="topic",
                external_id="topic-001",
                internal_id=uuid4(),
            ),
        ]
    )
    db_session.commit()

    db_session.add(
        ExternalIdentity(
            dataset_id=first_dataset.id,
            entity_type="topic",
            external_id="topic-002",
            internal_id=internal_id,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_external_identity_rejects_duplicate_external_key(db_session: Session) -> None:
    """A dataset and entity type cannot map one external ID twice."""
    dataset = make_dataset(db_session)
    db_session.add(
        ExternalIdentity(
            dataset_id=dataset.id,
            entity_type="question",
            external_id="question-001-001",
            internal_id=uuid4(),
        )
    )
    db_session.commit()
    db_session.add(
        ExternalIdentity(
            dataset_id=dataset.id,
            entity_type="question",
            external_id="question-001-001",
            internal_id=uuid4(),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_uuidv5_mapping_is_stable_under_pinned_namespace() -> None:
    """The versioned namespace and scoped name produce a stable identity."""
    identity_name = "mindmap-ai:synthetic-student-interactions:question:question-001-001"

    assert str(PROJECT_UUID_NAMESPACE) == "45b6904e-cf4d-58d2-94d3-2ed1c6bd61fb"
    expected = uuid5(PROJECT_UUID_NAMESPACE, identity_name)
    assert str(expected) == "817a19b7-5e86-507a-9439-6820b3bfd28d"
    assert uuid5(PROJECT_UUID_NAMESPACE, identity_name) == expected


def test_student_response_allows_existing_null_lineage(db_session: Session) -> None:
    """Legacy response rows remain valid with both new fields null."""
    response = make_response(db_session)
    assert response.dataset_import_id is None
    assert response.source_row_number is None


def test_student_response_lineage_requires_positive_row_and_pair(db_session: Session) -> None:
    """Lineage fields are paired, row numbers are positive, and imports resolve."""
    dataset = make_dataset(db_session)
    dataset_import = make_import(db_session, dataset.id)
    db_session.add(dataset_import)
    db_session.flush()

    response = make_response(db_session, dataset_import_id=dataset_import.id, source_row_number=4)
    assert response.dataset_import_id == dataset_import.id
    assert response.source_row_number == 4

    with pytest.raises(IntegrityError):
        make_response(db_session, dataset_import_id=dataset_import.id, source_row_number=0)
    db_session.rollback()


@pytest.mark.parametrize(
    "lineage",
    [
        {"dataset_import_id": uuid4(), "source_row_number": None},
        {"dataset_import_id": None, "source_row_number": 3},
    ],
)
def test_student_response_rejects_partial_lineage(
    db_session: Session, lineage: dict[str, object]
) -> None:
    """Lineage is either absent for old rows or complete for imported rows."""
    with pytest.raises(IntegrityError):
        make_response(db_session, **lineage)


def test_import_model_relationships_link_responses(db_session: Session) -> None:
    """Dataset and import relationships expose their response provenance."""
    dataset = make_dataset(db_session)
    dataset_import = make_import(db_session, dataset.id)
    db_session.add(dataset_import)
    db_session.flush()
    response = make_response(db_session, dataset_import_id=dataset_import.id, source_row_number=1)

    assert dataset_import.dataset is dataset
    assert dataset_import.responses == [response]
    assert dataset.imports == [dataset_import]

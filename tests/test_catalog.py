"""Validation and catalog-resolution tests for the synthetic catalog service."""

import csv
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4, uuid5

import pytest
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.uuid_namespace import PROJECT_UUID_NAMESPACE
from app.data.importers.catalog import (
    CatalogConflictError,
    CatalogSpec,
    CatalogValidationError,
    QuestionSpec,
    build_synthetic_catalog,
    dataset_scoped_subject_code,
    normalize_difficulty,
    resolve_catalog,
    validate_catalog_records,
    validate_catalog_spec,
)
from app.data.ingest import validate_interaction_csv
from app.data.schemas import InteractionRecord
from app.data.synthetic import CSV_FIELDS, generate_interactions
from app.db.base import Base
from app.models import (
    Dataset,
    DatasetImport,
    ExternalIdentity,
    KnowledgeState,
    Question,
    StudentResponse,
    StudySession,
    Subject,
    Topic,
    User,
    question_topics,
)


@pytest.fixture
def db_session() -> Session:
    """Create an isolated SQLite schema for service-level behavior tests."""
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def catalog_uuids(spec: CatalogSpec) -> dict[tuple[str, str], UUID]:
    """Build the deterministic UUID mapping that the resolver receives from its caller."""
    identities = [("subject", spec.subject.external_id)]
    identities.extend(("topic", topic.external_id) for topic in spec.topics)
    identities.extend(("question", question.external_id) for question in spec.questions)
    return {
        (kind, external_id): uuid5(
            PROJECT_UUID_NAMESPACE,
            f"mindmap-ai:{spec.dataset_key}:{kind}:{external_id}",
        )
        for kind, external_id in identities
    }


def interaction(question: QuestionSpec, *, topic_id: str | None = None) -> InteractionRecord:
    """Build one synthetic response event for a catalog question."""
    return InteractionRecord(
        student_id="student-00001",
        session_id="student-00001-session-001",
        topic_id=topic_id or question.topic_external_id,
        question_id=question.external_id,
        difficulty=question.difficulty,
        is_correct=True,
        response_time_ms=1200,
        responded_at=datetime(2025, 1, 1, tzinfo=UTC),
        is_synthetic=True,
    )


def test_spec_has_exact_ids_counts_and_generated_csv_difficulties() -> None:
    """The catalog has eight topics, forty questions, and generator-matched values."""
    spec = build_synthetic_catalog()
    generated = generate_interactions()
    generated_difficulties: dict[str, set[Decimal]] = {}
    for record in generated:
        generated_difficulties.setdefault(record.question_id, set()).add(
            normalize_difficulty(record.difficulty)
        )

    expected_topic_ids = {f"topic-{index:03d}" for index in range(1, 9)}
    expected_question_ids = {
        f"question-{topic_index:03d}-{question_index:03d}"
        for topic_index in range(1, 9)
        for question_index in range(1, 6)
    }
    assert len(spec.topics) == 8
    assert {topic.external_id for topic in spec.topics} == expected_topic_ids
    assert len(spec.questions) == 40
    assert {question.external_id for question in spec.questions} == expected_question_ids
    assert set(generated_difficulties) == expected_question_ids
    assert all(len(values) == 1 for values in generated_difficulties.values())
    assert all(
        normalize_difficulty(question.difficulty)
        == next(iter(generated_difficulties[question.external_id]))
        for question in spec.questions
    )
    assert all(topic.is_synthetic for topic in spec.topics)
    assert spec.subject.is_synthetic
    assert all(question.is_synthetic for question in spec.questions)


def test_decimal_normalization_is_exact_and_context_independent() -> None:
    """Equivalent decimal spellings compare equal without rounding long values."""
    assert normalize_difficulty("0.2000") == normalize_difficulty(0.2)
    assert normalize_difficulty("0.123456789012345678901234567890") == Decimal(
        "0.123456789012345678901234567890"
    )


def test_default_generated_interactions_validate_against_the_catalog() -> None:
    """The generator's full default output matches the catalog IDs, links, and difficulty."""
    validate_catalog_records(build_synthetic_catalog(), generate_interactions())


def test_csv_difficulty_precision_is_preserved_until_catalog_validation(tmp_path: Path) -> None:
    """CSV decimal text beyond float precision remains distinct from catalog difficulty."""
    spec = build_synthetic_catalog()
    row = interaction(spec.questions[0]).model_dump(mode="json")
    row["difficulty"] = "0.20000000000000001"
    source_path = tmp_path / "difficulty-precision.csv"
    with source_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)

    records = validate_interaction_csv(source_path)

    assert records[0].difficulty == Decimal("0.20000000000000001")
    with pytest.raises(CatalogValidationError, match="does not match catalog difficulty"):
        validate_catalog_records(spec, records)


@pytest.mark.parametrize("entity_type", ["topic", "question"])
def test_spec_rejects_missing_expected_ids(entity_type: str) -> None:
    """Catalog definitions cannot omit any expected topic or question."""
    spec = build_synthetic_catalog()
    if entity_type == "topic":
        invalid = replace(spec, topics=spec.topics[:-1])
    else:
        invalid = replace(spec, questions=spec.questions[:-1])
    with pytest.raises(CatalogValidationError, match="must contain exactly"):
        validate_catalog_spec(invalid)


@pytest.mark.parametrize("entity_type", ["topic", "question"])
def test_spec_rejects_duplicate_external_ids(entity_type: str) -> None:
    """Duplicate IDs are reported before expected-catalog coverage checks."""
    spec = build_synthetic_catalog()
    if entity_type == "topic":
        invalid = replace(spec, topics=(spec.topics[0], *spec.topics[:-1]))
    else:
        invalid = replace(spec, questions=(spec.questions[0], *spec.questions[:-1]))
    with pytest.raises(CatalogValidationError, match="Duplicate"):
        validate_catalog_spec(invalid)


def test_spec_rejects_question_topic_and_difficulty_mismatches() -> None:
    """Question definitions must keep their explicit topic and stable difficulty."""
    spec = build_synthetic_catalog()
    first = spec.questions[0]
    wrong_topic = replace(first, topic_external_id="topic-002")
    invalid_topic = replace(spec, questions=(wrong_topic, *spec.questions[1:]))
    with pytest.raises(CatalogValidationError, match="has topic"):
        validate_catalog_spec(invalid_topic)

    wrong_difficulty = replace(first, difficulty=Decimal("0.3"))
    invalid_difficulty = replace(spec, questions=(wrong_difficulty, *spec.questions[1:]))
    with pytest.raises(CatalogValidationError, match="catalog difficulty"):
        validate_catalog_spec(invalid_difficulty)


def test_validation_rejects_unknown_csv_ids_wrong_pairs_and_inconsistent_difficulty() -> None:
    """CSV row validation identifies unknown IDs, mismatched links, and drift."""
    spec = build_synthetic_catalog()
    question = spec.questions[0]

    with pytest.raises(CatalogValidationError, match="unknown topic_id 'topic-009'"):
        validate_catalog_records(spec, [interaction(question, topic_id="topic-009")])

    with pytest.raises(CatalogValidationError, match="unknown question_id 'question-999-001'"):
        validate_catalog_records(
            spec,
            [interaction(question).model_copy(update={"question_id": "question-999-001"})],
        )

    with pytest.raises(CatalogValidationError, match="catalog expects 'topic-001'"):
        validate_catalog_records(spec, [interaction(question, topic_id="topic-002")])

    conflicting_rows = [
        interaction(question),
        interaction(question).model_copy(update={"difficulty": 0.3}),
    ]
    with pytest.raises(CatalogValidationError, match="inconsistent row difficulties"):
        validate_catalog_records(spec, conflicting_rows)


def test_validation_rejects_catalog_and_row_records_not_marked_synthetic() -> None:
    """Every subject, topic, question, and interaction must retain its synthetic marker."""
    spec = build_synthetic_catalog()
    invalid_subject = replace(spec, subject=replace(spec.subject, is_synthetic=False))
    with pytest.raises(CatalogValidationError, match="Subject.*is_synthetic"):
        validate_catalog_spec(invalid_subject)

    question = spec.questions[0]
    with pytest.raises(CatalogValidationError, match="is_synthetic must be true"):
        validate_catalog_records(
            spec, [interaction(question).model_copy(update={"is_synthetic": False})]
        )


@pytest.mark.parametrize("entity_type", ["topic", "question"])
def test_validation_rejects_non_synthetic_catalog_entities(entity_type: str) -> None:
    """Topics and questions are required to retain the catalog synthetic marker."""
    spec = build_synthetic_catalog()
    if entity_type == "topic":
        invalid = replace(
            spec,
            topics=(replace(spec.topics[0], is_synthetic=False), *spec.topics[1:]),
        )
    else:
        invalid = replace(
            spec,
            questions=(replace(spec.questions[0], is_synthetic=False), *spec.questions[1:]),
        )
    with pytest.raises(CatalogValidationError, match="is_synthetic=True"):
        validate_catalog_spec(invalid)


def test_resolution_creates_catalog_and_is_idempotent(db_session: Session) -> None:
    """First resolution creates the catalog; repeated resolution reuses every row and link."""
    spec = build_synthetic_catalog()
    mapping = catalog_uuids(spec)

    first = resolve_catalog(db_session, spec, mapping)
    db_session.flush()
    counts_after_first = (
        db_session.scalar(select(func.count()).select_from(Subject)),
        db_session.scalar(select(func.count()).select_from(Topic)),
        db_session.scalar(select(func.count()).select_from(Question)),
        db_session.scalar(select(func.count()).select_from(question_topics)),
    )
    second = resolve_catalog(db_session, spec, mapping)

    assert counts_after_first == (1, 8, 40, 40)
    assert first == second
    assert db_session.in_transaction()
    assert (
        db_session.scalar(select(func.count()).select_from(Subject)),
        db_session.scalar(select(func.count()).select_from(Topic)),
        db_session.scalar(select(func.count()).select_from(Question)),
        db_session.scalar(select(func.count()).select_from(question_topics)),
    ) == counts_after_first
    for model in (
        Dataset,
        DatasetImport,
        ExternalIdentity,
        User,
        StudySession,
        StudentResponse,
        KnowledgeState,
    ):
        assert db_session.scalar(select(func.count()).select_from(model)) == 0
    assert first.database_subject_code != spec.subject.external_id
    assert len(first.database_subject_code) <= 64
    assert all(
        set(question.topic_ids) == {first.topic_ids[question_spec.topic_external_id]}
        for question_spec in spec.questions
        if (question := db_session.get(Question, first.question_ids[question_spec.external_id]))
    )


def test_resolution_does_not_autoflush_or_flush_unrelated_pending_objects(
    db_session: Session,
) -> None:
    """The resolver flushes catalog rows only and leaves caller work pending."""
    spec = build_synthetic_catalog()
    mapping = catalog_uuids(spec)
    unrelated = User(display_name=None, is_synthetic=True)  # type: ignore[arg-type]
    db_session.add(unrelated)

    resolve_catalog(db_session, spec, mapping)

    assert inspect(unrelated).pending
    assert unrelated in db_session.new
    assert db_session.in_transaction()

    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
    assert not db_session.in_transaction()


def test_resolution_is_idempotent_before_caller_flushes(db_session: Session) -> None:
    """A second call reuses catalog objects still pending in the caller's session."""
    spec = build_synthetic_catalog()
    mapping = catalog_uuids(spec)

    first = resolve_catalog(db_session, spec, mapping)
    second = resolve_catalog(db_session, spec, mapping)

    assert first == second
    assert len(db_session.new) == 49
    db_session.flush()
    assert db_session.scalar(select(func.count()).select_from(Subject)) == 1
    assert db_session.scalar(select(func.count()).select_from(Topic)) == 8
    assert db_session.scalar(select(func.count()).select_from(Question)) == 40
    assert db_session.scalar(select(func.count()).select_from(question_topics)) == 40


def test_pending_subject_does_not_hide_persisted_code_conflict(db_session: Session) -> None:
    """Preflight compares pending and stored rows even while autoflush is disabled."""
    spec = build_synthetic_catalog()
    mapping = catalog_uuids(spec)
    subject_code = dataset_scoped_subject_code(spec.dataset_key, spec.subject.external_id)
    db_session.add(
        Subject(
            id=uuid4(),
            code=subject_code,
            name=spec.subject.name,
            description=spec.subject.description,
            is_synthetic=True,
        )
    )
    db_session.flush()
    db_session.add(
        Subject(
            id=mapping[("subject", spec.subject.external_id)],
            code=subject_code,
            name=spec.subject.name,
            description=spec.subject.description,
            is_synthetic=True,
        )
    )

    with pytest.raises(CatalogConflictError, match="pending and persisted records"):
        resolve_catalog(db_session, spec, mapping)
    with db_session.no_autoflush:
        assert db_session.scalar(select(func.count()).select_from(Topic)) == 0


def test_resolution_rejects_conflicting_existing_subject_without_partial_writes(
    db_session: Session,
) -> None:
    """Catalog metadata conflicts fail during preflight before new rows are added."""
    spec = build_synthetic_catalog()
    mapping = catalog_uuids(spec)
    db_session.add(
        Subject(
            id=mapping[("subject", spec.subject.external_id)],
            code=dataset_scoped_subject_code(spec.dataset_key, spec.subject.external_id),
            name="Conflicting subject name",
            description=spec.subject.description,
            is_synthetic=True,
        )
    )
    db_session.flush()

    with pytest.raises(CatalogConflictError, match="conflicting name"):
        resolve_catalog(db_session, spec, mapping)
    assert db_session.scalar(select(func.count()).select_from(Topic)) == 0
    assert db_session.scalar(select(func.count()).select_from(Question)) == 0


def test_resolution_rejects_topic_with_different_subject_owner(db_session: Session) -> None:
    """An existing catalog topic cannot be silently moved between subjects."""
    spec = build_synthetic_catalog()
    mapping = catalog_uuids(spec)
    other_subject = Subject(code="OTHER-SUBJECT", name="Other subject", is_synthetic=True)
    db_session.add(other_subject)
    db_session.flush()
    db_session.add(
        Topic(
            id=mapping[("topic", spec.topics[0].external_id)],
            subject_id=other_subject.id,
            code=spec.topics[0].external_id,
            name=spec.topics[0].name,
            description=spec.topics[0].description,
            is_synthetic=True,
        )
    )
    db_session.flush()

    with pytest.raises(CatalogConflictError, match="subject_id"):
        resolve_catalog(db_session, spec, mapping)
    assert db_session.scalar(select(func.count()).select_from(Subject)) == 1


def test_resolution_rejects_existing_wrong_question_topic_link(db_session: Session) -> None:
    """A pre-existing association to another topic is a conflict, not an overwrite."""
    spec = build_synthetic_catalog()
    mapping = catalog_uuids(spec)
    subject = Subject(
        id=mapping[("subject", spec.subject.external_id)],
        code=dataset_scoped_subject_code(spec.dataset_key, spec.subject.external_id),
        name=spec.subject.name,
        description=spec.subject.description,
        is_synthetic=True,
    )
    topics = [
        Topic(
            id=mapping[("topic", topic.external_id)],
            subject=subject,
            code=topic.external_id,
            name=topic.name,
            description=topic.description,
            is_synthetic=True,
        )
        for topic in spec.topics
    ]
    question_spec = spec.questions[0]
    wrong_topic = topics[1]
    question = Question(
        id=mapping[("question", question_spec.external_id)],
        subject=subject,
        code=question_spec.external_id,
        prompt=question_spec.prompt,
        difficulty=question_spec.difficulty,
        is_synthetic=True,
        topics=[wrong_topic],
    )
    db_session.add_all([subject, *topics, question])
    db_session.flush()

    with pytest.raises(CatalogConflictError, match="topic relationship conflicts"):
        resolve_catalog(db_session, spec, mapping)
    assert db_session.scalar(select(func.count()).select_from(Question)) == 1


def test_resolution_rejects_existing_question_difficulty_conflict(db_session: Session) -> None:
    """Question difficulty is immutable once a catalog row exists."""
    spec = build_synthetic_catalog()
    mapping = catalog_uuids(spec)
    resolve_catalog(db_session, spec, mapping)
    question_id = mapping[("question", spec.questions[0].external_id)]
    question = db_session.get(Question, question_id)
    assert question is not None
    question.difficulty = 0.3
    db_session.flush()

    with pytest.raises(CatalogConflictError, match="difficulty conflicts"):
        resolve_catalog(db_session, spec, mapping)


def test_dataset_scoped_subject_code_varies_by_dataset() -> None:
    """Equal subject external IDs in distinct datasets get distinct internal codes."""
    assert dataset_scoped_subject_code("dataset-a:1", "SYNTH-MATH-001") != (
        dataset_scoped_subject_code("dataset-b:1", "SYNTH-MATH-001")
    )

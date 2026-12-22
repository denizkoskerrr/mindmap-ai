"""Specification, validation, and transaction-neutral resolution of the first synthetic catalog."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.schemas import InteractionRecord
from app.models.learning import Question, Subject, Topic

EntityType = Literal["subject", "topic", "question"]
EntityKey = tuple[EntityType, str]
EntityUUIDs = Mapping[EntityKey, UUID]

EXPECTED_DATASET_KEY = "synthetic-student-interactions:1.0.0"
EXPECTED_SUBJECT_EXTERNAL_ID = "SYNTH-MATH-001"
EXPECTED_TOPIC_IDS = frozenset(f"topic-{topic_index:03d}" for topic_index in range(1, 9))
_DIFFICULTIES = (Decimal("0.2"), Decimal("0.4"), Decimal("0.6"), Decimal("0.8"), Decimal("0.5"))
EXPECTED_QUESTION_TOPICS = {
    f"question-{topic_index:03d}-{question_index:03d}": f"topic-{topic_index:03d}"
    for topic_index in range(1, 9)
    for question_index in range(1, 6)
}
EXPECTED_QUESTION_DIFFICULTIES = {
    f"question-{topic_index:03d}-{question_index:03d}": _DIFFICULTIES[question_index - 1]
    for topic_index in range(1, 9)
    for question_index in range(1, 6)
}


class CatalogError(ValueError):
    """Base error for invalid catalog definitions or resolution conflicts."""


class CatalogValidationError(CatalogError):
    """A catalog definition or interaction row does not meet catalog rules."""


class CatalogConflictError(CatalogError):
    """A database record conflicts with the immutable catalog specification."""


@dataclass(frozen=True)
class SubjectSpec:
    """Catalog-owned subject metadata keyed by its external ID."""

    external_id: str
    name: str
    description: str
    is_synthetic: bool


@dataclass(frozen=True)
class TopicSpec:
    """Catalog-owned topic metadata keyed by its preserved external ID."""

    external_id: str
    name: str
    description: str
    is_synthetic: bool


@dataclass(frozen=True)
class QuestionSpec:
    """Catalog-owned question placeholder and its single topic relationship."""

    external_id: str
    topic_external_id: str
    prompt: str
    difficulty: Decimal
    is_synthetic: bool


@dataclass(frozen=True)
class CatalogSpec:
    """Dataset-scoped, immutable subject/topic/question specification."""

    dataset_key: str
    subject: SubjectSpec
    topics: tuple[TopicSpec, ...]
    questions: tuple[QuestionSpec, ...]


@dataclass(frozen=True)
class CatalogResolution:
    """Resolved UUIDs keyed by the exact catalog external identifiers."""

    subject_id: UUID
    topic_ids: Mapping[str, UUID]
    question_ids: Mapping[str, UUID]
    database_subject_code: str


def build_synthetic_catalog() -> CatalogSpec:
    """Return the neutral synthetic mathematics catalog used by generator v1."""
    topic_specs = tuple(
        TopicSpec(
            external_id=f"topic-{topic_index:03d}",
            name=f"Synthetic Topic {topic_index:03d}",
            description=(
                f"Synthetic grouping label {topic_index:03d}; no curriculum meaning is assigned."
            ),
            is_synthetic=True,
        )
        for topic_index in range(1, 9)
    )
    question_specs = tuple(
        QuestionSpec(
            external_id=f"question-{topic_index:03d}-{question_index:03d}",
            topic_external_id=f"topic-{topic_index:03d}",
            prompt=(
                f"Synthetic placeholder for question-{topic_index:03d}-{question_index:03d}; "
                "no real exam question is represented."
            ),
            difficulty=_DIFFICULTIES[question_index - 1],
            is_synthetic=True,
        )
        for topic_index in range(1, 9)
        for question_index in range(1, 6)
    )
    return CatalogSpec(
        dataset_key=EXPECTED_DATASET_KEY,
        subject=SubjectSpec(
            external_id=EXPECTED_SUBJECT_EXTERNAL_ID,
            name="Synthetic Mathematics Catalog 001",
            description=(
                "Container for synthetic interaction fixtures. This catalog does not represent "
                "a real curriculum, syllabus, or assessment."
            ),
            is_synthetic=True,
        ),
        topics=topic_specs,
        questions=question_specs,
    )


def normalize_difficulty(value: Decimal | float | int | str) -> Decimal:
    """Normalize via decimal text, avoiding binary-float equality comparisons.

    Floats are converted with ``str`` (their shortest round-tripping decimal
    form), then normalized so values such as ``0.20`` and ``0.2`` compare equal.
    The original numeric precision is not rounded or silently truncated.
    """
    try:
        decimal_value = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise CatalogValidationError(f"Invalid difficulty value: {value!r}") from error
    if not decimal_value.is_finite():
        raise CatalogValidationError(f"Difficulty must be finite, got {value!r}")
    if decimal_value.is_zero():
        return Decimal(0)

    sign, digits, exponent = decimal_value.as_tuple()
    normalized_digits = list(digits)
    trailing_zero_count = 0
    while len(normalized_digits) > 1 and normalized_digits[-1] == 0:
        normalized_digits.pop()
        trailing_zero_count += 1
    return Decimal((sign, tuple(normalized_digits), exponent + trailing_zero_count))


def validate_catalog_spec(spec: CatalogSpec) -> None:
    """Validate exact v1 IDs, cardinalities, synthetic flags, and relationships."""
    if not spec.dataset_key or len(spec.dataset_key) > 120:
        raise CatalogValidationError("dataset_key must contain 1 to 120 characters")
    if spec.subject.external_id != EXPECTED_SUBJECT_EXTERNAL_ID:
        raise CatalogValidationError(
            f"Unexpected subject external ID {spec.subject.external_id!r}; "
            f"expected {EXPECTED_SUBJECT_EXTERNAL_ID!r}"
        )
    if not spec.subject.is_synthetic:
        raise CatalogValidationError(
            f"Subject {spec.subject.external_id!r} must have is_synthetic=True"
        )

    topic_ids = [topic.external_id for topic in spec.topics]
    _validate_unique_ids(topic_ids, "topic")
    if set(topic_ids) != EXPECTED_TOPIC_IDS or len(topic_ids) != 8:
        missing = sorted(EXPECTED_TOPIC_IDS - set(topic_ids))
        unexpected = sorted(set(topic_ids) - EXPECTED_TOPIC_IDS)
        raise CatalogValidationError(
            f"Topic catalog must contain exactly eight v1 IDs; missing={missing}, "
            f"unexpected={unexpected}"
        )
    for topic in spec.topics:
        if not topic.is_synthetic:
            raise CatalogValidationError(f"Topic {topic.external_id!r} must have is_synthetic=True")

    question_ids = [question.external_id for question in spec.questions]
    _validate_unique_ids(question_ids, "question")
    if set(question_ids) != set(EXPECTED_QUESTION_TOPICS) or len(question_ids) != 40:
        missing = sorted(set(EXPECTED_QUESTION_TOPICS) - set(question_ids))
        unexpected = sorted(set(question_ids) - set(EXPECTED_QUESTION_TOPICS))
        raise CatalogValidationError(
            f"Question catalog must contain exactly forty v1 IDs; missing={missing}, "
            f"unexpected={unexpected}"
        )

    topic_id_set = set(topic_ids)
    for question in spec.questions:
        if not question.is_synthetic:
            raise CatalogValidationError(
                f"Question {question.external_id!r} must have is_synthetic=True"
            )
        expected_topic = EXPECTED_QUESTION_TOPICS[question.external_id]
        if question.topic_external_id not in topic_id_set:
            raise CatalogValidationError(
                f"Question {question.external_id!r} references unknown topic "
                f"{question.topic_external_id!r}"
            )
        if question.topic_external_id != expected_topic:
            raise CatalogValidationError(
                f"Question {question.external_id!r} has topic "
                f"{question.topic_external_id!r}; expected {expected_topic!r}"
            )
        actual_difficulty = normalize_difficulty(question.difficulty)
        expected_difficulty = EXPECTED_QUESTION_DIFFICULTIES[question.external_id]
        if actual_difficulty != expected_difficulty:
            raise CatalogValidationError(
                f"Question {question.external_id!r} has catalog difficulty "
                f"{actual_difficulty}; expected {expected_difficulty}"
            )


def validate_catalog_records(
    spec: CatalogSpec,
    records: Sequence[InteractionRecord],
) -> None:
    """Validate event IDs, question/topic pairs, row markers, and decimal difficulties."""
    validate_catalog_spec(spec)
    if not records:
        raise CatalogValidationError("Interaction data contains no records")

    topic_ids = {topic.external_id for topic in spec.topics}
    questions = {question.external_id: question for question in spec.questions}
    difficulty_by_question: dict[str, set[Decimal]] = {}

    for row_number, record in enumerate(records, start=1):
        if not record.is_synthetic:
            raise CatalogValidationError(f"Interaction row {row_number} is_synthetic must be true")
        if record.topic_id not in topic_ids:
            raise CatalogValidationError(
                f"Interaction row {row_number} has unknown topic_id {record.topic_id!r}"
            )
        question = questions.get(record.question_id)
        if question is None:
            raise CatalogValidationError(
                f"Interaction row {row_number} has unknown question_id {record.question_id!r}"
            )
        if record.topic_id != question.topic_external_id:
            raise CatalogValidationError(
                f"Question {record.question_id!r} is linked to topic "
                f"{record.topic_id!r}; catalog expects {question.topic_external_id!r}"
            )
        difficulty_by_question.setdefault(record.question_id, set()).add(
            normalize_difficulty(record.difficulty)
        )

    for question_id, values in difficulty_by_question.items():
        if len(values) != 1:
            rendered = sorted(str(value) for value in values)
            raise CatalogValidationError(
                f"Question {question_id!r} has inconsistent row difficulties: {rendered}"
            )
        observed = next(iter(values))
        expected = normalize_difficulty(questions[question_id].difficulty)
        if observed != expected:
            raise CatalogValidationError(
                f"Question {question_id!r} row difficulty {observed} does not match "
                f"catalog difficulty {expected}"
            )


def dataset_scoped_subject_code(dataset_key: str, subject_external_id: str) -> str:
    """Create a stable globally unique Subject.code without changing external IDs."""
    if not dataset_key or len(dataset_key) > 120:
        raise CatalogValidationError("dataset_key must contain 1 to 120 characters")
    if not subject_external_id:
        raise CatalogValidationError("subject external ID must not be empty")
    identity_scope = f"{dataset_key}\0{subject_external_id}"
    identity_digest = hashlib.sha256(identity_scope.encode("utf-8")).hexdigest()[:32].upper()
    external_slug = re.sub(r"[^A-Za-z0-9_-]+", "-", subject_external_id).strip("-").upper()
    if not external_slug:
        raise CatalogValidationError("subject external ID must contain a code character")
    prefix = f"DS-{identity_digest}-"
    return prefix + external_slug[: 64 - len(prefix)]


def resolve_catalog(
    session: Session,
    spec: CatalogSpec,
    entity_uuids: EntityUUIDs,
) -> CatalogResolution:
    """Resolve catalog rows while leaving transaction ownership with the caller.

    PostgreSQL callers acquire a transaction-scoped advisory lock before catalog
    preflight queries. Preflight runs without autoflush. The service stages
    catalog entities and their association changes but never flushes, commits,
    or rolls back. The caller must explicitly flush or commit. If that flush
    raises, the caller must roll back the session before reuse.
    """
    validate_catalog_spec(spec)
    required_keys: list[EntityKey] = [("subject", spec.subject.external_id)]
    required_keys.extend(("topic", topic.external_id) for topic in spec.topics)
    required_keys.extend(("question", question.external_id) for question in spec.questions)
    missing_keys = [key for key in required_keys if key not in entity_uuids]
    if missing_keys:
        raise CatalogValidationError(f"Missing resolved entity UUIDs for: {missing_keys}")

    resolved_values = [entity_uuids[key] for key in required_keys]
    if any(not isinstance(value, UUID) for value in resolved_values):
        raise CatalogValidationError("Every resolved catalog entity ID must be a UUID instance")
    if len(set(resolved_values)) != len(resolved_values):
        raise CatalogValidationError("Distinct catalog external IDs must resolve to distinct UUIDs")

    subject_id = entity_uuids[("subject", spec.subject.external_id)]
    subject_code = dataset_scoped_subject_code(spec.dataset_key, spec.subject.external_id)
    with session.no_autoflush:
        _acquire_dataset_advisory_lock(session, spec.dataset_key)
        return _resolve_catalog_records(session, spec, entity_uuids, subject_id, subject_code)


def _resolve_catalog_records(
    session: Session,
    spec: CatalogSpec,
    entity_uuids: EntityUUIDs,
    subject_id: UUID,
    subject_code: str,
) -> CatalogResolution:
    """Preflight and stage one catalog without flushing the caller's session."""
    subject_by_id = _session_candidate(session, Subject, spec.subject.external_id, id=subject_id)
    subject_by_code = _session_candidate(
        session, Subject, spec.subject.external_id, code=subject_code
    )
    _ensure_same_candidate(
        "subject", spec.subject.external_id, subject_by_id, subject_by_code, subject_id
    )
    subject = subject_by_id or subject_by_code
    if subject is not None:
        _require_equal("subject", spec.subject.external_id, "code", subject.code, subject_code)
        _require_equal("subject", spec.subject.external_id, "name", subject.name, spec.subject.name)
        _require_equal(
            "subject",
            spec.subject.external_id,
            "description",
            subject.description,
            spec.subject.description,
        )
        _require_equal(
            "subject", spec.subject.external_id, "is_synthetic", subject.is_synthetic, True
        )

    topic_ids = {
        topic.external_id: entity_uuids[("topic", topic.external_id)] for topic in spec.topics
    }
    question_ids = {
        question.external_id: entity_uuids[("question", question.external_id)]
        for question in spec.questions
    }

    existing_topics: dict[str, Topic | None] = {}
    for topic_spec in spec.topics:
        topic_id = topic_ids[topic_spec.external_id]
        topic_by_id = _session_candidate(session, Topic, topic_spec.external_id, id=topic_id)
        topic_by_code = _session_candidate(
            session,
            Topic,
            topic_spec.external_id,
            subject_id=subject_id,
            code=topic_spec.external_id,
        )
        _ensure_same_candidate(
            "topic", topic_spec.external_id, topic_by_id, topic_by_code, topic_id
        )
        topic = topic_by_id or topic_by_code
        if topic is not None:
            _require_equal(
                "topic", topic_spec.external_id, "subject_id", topic.subject_id, subject_id
            )
            _require_equal(
                "topic", topic_spec.external_id, "code", topic.code, topic_spec.external_id
            )
            _require_equal("topic", topic_spec.external_id, "name", topic.name, topic_spec.name)
            _require_equal(
                "topic",
                topic_spec.external_id,
                "description",
                topic.description,
                topic_spec.description,
            )
            _require_equal("topic", topic_spec.external_id, "parent_id", topic.parent_id, None)
            _require_equal(
                "topic", topic_spec.external_id, "is_synthetic", topic.is_synthetic, True
            )
        existing_topics[topic_spec.external_id] = topic

    existing_questions: dict[str, Question | None] = {}
    for question_spec in spec.questions:
        question_id = question_ids[question_spec.external_id]
        question_by_id = _session_candidate(
            session, Question, question_spec.external_id, id=question_id
        )
        question_by_code = _session_candidate(
            session,
            Question,
            question_spec.external_id,
            subject_id=subject_id,
            code=question_spec.external_id,
        )
        _ensure_same_candidate(
            "question", question_spec.external_id, question_by_id, question_by_code, question_id
        )
        question = question_by_id or question_by_code
        if question is not None:
            _require_equal(
                "question", question_spec.external_id, "subject_id", question.subject_id, subject_id
            )
            _require_equal(
                "question",
                question_spec.external_id,
                "code",
                question.code,
                question_spec.external_id,
            )
            _require_equal(
                "question",
                question_spec.external_id,
                "prompt",
                question.prompt,
                question_spec.prompt,
            )
            actual_difficulty = normalize_difficulty(question.difficulty)
            expected_difficulty = normalize_difficulty(question_spec.difficulty)
            if actual_difficulty != expected_difficulty:
                raise CatalogConflictError(
                    f"Question {question_spec.external_id!r} difficulty conflicts: "
                    f"database={actual_difficulty}, catalog={expected_difficulty}"
                )
            _require_equal(
                "question", question_spec.external_id, "is_synthetic", question.is_synthetic, True
            )
            linked_topic_ids = {topic.id for topic in question.topics}
            expected_topic_id = topic_ids[question_spec.topic_external_id]
            if linked_topic_ids and linked_topic_ids != {expected_topic_id}:
                raise CatalogConflictError(
                    f"Question {question_spec.external_id!r} topic relationship conflicts: "
                    f"database={sorted(map(str, linked_topic_ids))}, "
                    f"catalog={[str(expected_topic_id)]}"
                )
        existing_questions[question_spec.external_id] = question

    if subject is None:
        subject = Subject(
            id=subject_id,
            code=subject_code,
            name=spec.subject.name,
            description=spec.subject.description,
            is_synthetic=True,
        )
        session.add(subject)

    resolved_topics: dict[str, Topic] = {}
    for topic_spec in spec.topics:
        topic = existing_topics[topic_spec.external_id]
        if topic is None:
            topic = Topic(
                id=topic_ids[topic_spec.external_id],
                subject_id=subject_id,
                parent_id=None,
                code=topic_spec.external_id,
                name=topic_spec.name,
                description=topic_spec.description,
                is_synthetic=True,
            )
            session.add(topic)
        resolved_topics[topic_spec.external_id] = topic

    for question_spec in spec.questions:
        question = existing_questions[question_spec.external_id]
        expected_topic = resolved_topics[question_spec.topic_external_id]
        if question is None:
            question = Question(
                id=question_ids[question_spec.external_id],
                subject_id=subject_id,
                code=question_spec.external_id,
                prompt=question_spec.prompt,
                difficulty=float(question_spec.difficulty),
                is_synthetic=True,
                topics=[expected_topic],
            )
            session.add(question)
        elif not question.topics:
            question.topics.append(expected_topic)

    return CatalogResolution(
        subject_id=subject_id,
        topic_ids=topic_ids,
        question_ids=question_ids,
        database_subject_code=subject_code,
    )


def _session_candidate(
    session: Session,
    model: type[Subject] | type[Topic] | type[Question],
    external_id: str,
    **attributes: object,
) -> Subject | Topic | Question | None:
    """Reconcile a pending record with a database lookup without flushing."""
    matches = [
        candidate
        for candidate in session.new
        if isinstance(candidate, model)
        and all(getattr(candidate, name) == value for name, value in attributes.items())
    ]
    if len(matches) > 1:
        raise CatalogConflictError(
            f"Multiple pending {model.__name__} records match {attributes!r}"
        )
    pending = matches[0] if matches else None
    persisted = session.scalar(select(model).filter_by(**attributes))
    if pending is not None and persisted is not None and pending is not persisted:
        raise CatalogConflictError(
            f"{model.__name__} {external_id!r} has conflicting pending and persisted records "
            f"for {attributes!r}"
        )
    return pending or persisted


def _acquire_dataset_advisory_lock(session: Session, dataset_key: str) -> None:
    """Serialize PostgreSQL catalog resolution for this dataset until txn end."""
    if session.get_bind().dialect.name != "postgresql":
        return
    lock_identity = f"mindmap-ai:catalog-resolution:v1\0{dataset_key}".encode()
    lock_key = int.from_bytes(hashlib.sha256(lock_identity).digest()[:8], "big", signed=True)
    session.execute(select(func.pg_advisory_xact_lock(lock_key)))


def _validate_unique_ids(external_ids: Sequence[str], entity_type: str) -> None:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for external_id in external_ids:
        if not external_id:
            raise CatalogValidationError(f"{entity_type} external IDs must not be empty")
        if external_id in seen:
            duplicates.add(external_id)
        seen.add(external_id)
    if duplicates:
        raise CatalogValidationError(f"Duplicate {entity_type} external IDs: {sorted(duplicates)}")


def _ensure_same_candidate(
    entity_type: str,
    external_id: str,
    by_id: Subject | Topic | Question | None,
    by_code: Subject | Topic | Question | None,
    expected_id: UUID,
) -> None:
    if by_id is not None and by_code is not None and by_id.id != by_code.id:
        raise CatalogConflictError(
            f"{entity_type.title()} {external_id!r} resolves to different rows by UUID and code"
        )
    candidate = by_id or by_code
    if candidate is not None and candidate.id != expected_id:
        raise CatalogConflictError(
            f"{entity_type.title()} {external_id!r} already exists with UUID {candidate.id}, "
            f"but mapping supplied {expected_id}"
        )


def _require_equal(
    entity_type: str,
    external_id: str,
    field_name: str,
    actual: object,
    expected: object,
) -> None:
    if actual != expected:
        raise CatalogConflictError(
            f"{entity_type.title()} {external_id!r} has conflicting {field_name}: "
            f"database={actual!r}, catalog={expected!r}"
        )

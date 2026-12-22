"""Unit tests for caller-transaction interaction persistence."""

from __future__ import annotations

import base64
import csv
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from app.data.importers.catalog import build_synthetic_catalog
from app.data.importers.identity import deterministic_internal_id
from app.data.importers.persistence import (
    CatalogPersistenceError,
    ImportAlreadyPendingError,
    ImportConflictError,
    MetadataInconsistencyError,
    PersistenceConflictError,
    PersistenceResult,
    PersistenceValidationError,
    SessionOwnershipError,
    _session_identity_external_id,
    persist_processed_csv,
)
from app.data.schemas import DatasetProvenance, InteractionRecord
from app.data.synthetic import CSV_FIELDS
from app.db.base import Base
from app.models import (
    Dataset,
    DatasetImport,
    ExternalIdentity,
    KnowledgeState,
    Question,
    StudentResponse,
    StudySession,
    User,
)

BASE_TIME = datetime(2025, 2, 1, tzinfo=UTC)


@pytest.fixture
def db_session() -> Session:
    """Create a clean SQLite database for transaction-neutral service tests."""
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def make_record(
    *,
    student_id: str = "student-001",
    session_id: str = "student-001-session-001",
    question_index: int = 0,
    responded_at: datetime = BASE_TIME,
    is_correct: bool = True,
    response_time_ms: int = 1200,
) -> InteractionRecord:
    """Build a valid interaction using an exact entry from the synthetic catalog."""
    question = build_synthetic_catalog().questions[question_index]
    return InteractionRecord(
        student_id=student_id,
        session_id=session_id,
        topic_id=question.topic_external_id,
        question_id=question.external_id,
        difficulty=question.difficulty,
        is_correct=is_correct,
        response_time_ms=response_time_ms,
        responded_at=responded_at,
        is_synthetic=True,
    )


@pytest.mark.parametrize("field_name", ["student_id", "topic_id", "question_id"])
def test_interaction_schema_rejects_nul_in_database_bound_external_ids(field_name: str):
    """Raw IDs stored in PostgreSQL are rejected before persistence begins."""
    payload = make_record().model_dump()
    payload[field_name] = "external\x00id"

    with pytest.raises(ValidationError, match="must not contain NUL"):
        InteractionRecord.model_validate(payload)


def write_artifacts(
    directory: Path,
    records: list[InteractionRecord],
    *,
    name: str = "processed",
    source_sha256: str = "a" * 64,
    dataset_name: str = "synthetic-student-interactions",
    version: str = "1.0.0",
    processing_version: str | None = "1.0.0",
    is_synthetic: bool = True,
) -> tuple[Path, Path]:
    """Write processed CSV and manifest artifacts for the persistence service."""
    directory.mkdir(parents=True, exist_ok=True)
    csv_path = directory / f"{name}.csv"
    manifest_path = directory / f"{name}.manifest.json"
    with csv_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(record.model_dump(mode="json") for record in records)

    provenance = DatasetProvenance(
        dataset_name=dataset_name,
        source="Generated locally for persistence tests",
        license="Not applicable; test fixture",
        version=version,
        is_synthetic=is_synthetic,
        sha256=source_sha256,
        processing_version=processing_version,
    )
    manifest_path.write_text(
        json.dumps(provenance.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    return csv_path, manifest_path


def count_rows(session: Session, model: type) -> int:
    """Count rows in a mapped table."""
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_successful_import_stages_correct_relations_and_lineage(
    db_session: Session, tmp_path: Path
):
    """One call stages catalog, identities, sessions, and responses in source order."""
    records = [
        make_record(responded_at=BASE_TIME),
        make_record(
            student_id="student-002",
            session_id="student-002-session-001",
            question_index=1,
            responded_at=BASE_TIME + timedelta(minutes=1),
            is_correct=False,
            response_time_ms=2300,
        ),
        make_record(responded_at=BASE_TIME + timedelta(minutes=2)),
    ]
    csv_path, manifest_path = write_artifacts(tmp_path, records)

    result = persist_processed_csv(db_session, csv_path, manifest_path)

    assert isinstance(result, PersistenceResult)
    assert result.status == "prepared"
    assert result.responses_staged == 3
    assert result.sessions_created == 2
    assert result.catalog_entities_resolved == 49
    assert result.processed_sha256 == hashlib.sha256(csv_path.read_bytes()).hexdigest()
    assert result.source_sha256 == "a" * 64
    assert db_session.in_transaction()
    assert not [obj for obj in db_session.new if isinstance(obj, KnowledgeState)]

    db_session.commit()

    imported = db_session.get(DatasetImport, result.dataset_import_id)
    assert imported is not None
    assert imported.source_row_count == imported.response_row_count == 3
    responses = list(
        db_session.scalars(
            select(StudentResponse)
            .where(StudentResponse.dataset_import_id == result.dataset_import_id)
            .order_by(StudentResponse.source_row_number)
        )
    )
    assert [response.source_row_number for response in responses] == [1, 2, 3]
    assert [response.is_correct for response in responses] == [True, False, True]
    assert responses[1].response_time_ms == 2300
    assert all(response.is_synthetic for response in responses)
    assert [response.study_session.user.is_synthetic for response in responses] == [
        True,
        True,
        True,
    ]
    assert responses[0].study_session_id == responses[2].study_session_id
    assert responses[0].study_session.started_at.replace(tzinfo=UTC) == BASE_TIME
    assert responses[0].study_session.ended_at.replace(tzinfo=UTC) == BASE_TIME + timedelta(
        minutes=2
    )
    assert responses[1].study_session.started_at == responses[1].responded_at
    assert responses[1].study_session.ended_at == responses[1].responded_at
    assert responses[0].question.topics[0].code == "topic-001"
    assert db_session.scalar(select(func.count()).select_from(KnowledgeState)) == 0


def test_duplicate_physical_csv_rows_remain_distinct(db_session: Session, tmp_path: Path):
    """Byte-identical data records receive separate one-based row lineage."""
    record = make_record()
    csv_path, manifest_path = write_artifacts(tmp_path, [record, record], name="duplicates")

    result = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()

    responses = list(
        db_session.scalars(
            select(StudentResponse)
            .where(StudentResponse.dataset_import_id == result.dataset_import_id)
            .order_by(StudentResponse.source_row_number)
        )
    )
    assert len(responses) == 2
    assert [response.source_row_number for response in responses] == [1, 2]
    assert responses[0].question_id == responses[1].question_id
    assert responses[0].responded_at == responses[1].responded_at


def test_committed_repeat_is_already_imported_without_new_records(
    db_session: Session, tmp_path: Path
):
    """A matching committed content key is a no-op."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()])
    first = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()
    counts = (
        count_rows(db_session, DatasetImport),
        count_rows(db_session, StudentResponse),
        count_rows(db_session, ExternalIdentity),
    )

    repeated = persist_processed_csv(db_session, csv_path, manifest_path)

    assert repeated.status == "already_imported"
    assert repeated.dataset_import_id == first.dataset_import_id
    assert repeated.responses_staged == 0
    assert repeated.sessions_created == 0
    assert (
        count_rows(db_session, DatasetImport),
        count_rows(db_session, StudentResponse),
        count_rows(db_session, ExternalIdentity),
    ) == counts


def test_distinct_processed_hashes_are_independent_imports(db_session: Session, tmp_path: Path):
    """Different processed bytes under one dataset create independent import rows."""
    first_csv, first_manifest = write_artifacts(
        tmp_path,
        [make_record(responded_at=BASE_TIME + timedelta(minutes=2))],
        name="version-a",
    )
    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1400, responded_at=BASE_TIME)],
        name="version-b",
        source_sha256="b" * 64,
    )

    first = persist_processed_csv(db_session, first_csv, first_manifest)
    db_session.commit()
    second = persist_processed_csv(db_session, second_csv, second_manifest)
    db_session.commit()

    assert first.processed_sha256 != second.processed_sha256
    assert first.dataset_import_id != second.dataset_import_id
    assert count_rows(db_session, DatasetImport) == 2
    assert count_rows(db_session, StudentResponse) == 2
    study_session = db_session.scalar(select(StudySession))
    assert study_session is not None
    assert study_session.started_at.replace(tzinfo=UTC) == BASE_TIME
    assert study_session.ended_at is not None
    assert study_session.ended_at.replace(tzinfo=UTC) == BASE_TIME + timedelta(minutes=2)


def test_same_processed_hash_with_changed_source_provenance_is_a_conflict(
    db_session: Session, tmp_path: Path
):
    """A matching idempotency key never hides a conflicting source manifest."""
    record = make_record()
    first_csv, first_manifest = write_artifacts(
        tmp_path, [record], name="provenance-first", source_sha256="a" * 64
    )
    second_csv, second_manifest = write_artifacts(
        tmp_path, [record], name="provenance-second", source_sha256="b" * 64
    )
    assert first_csv.read_bytes() == second_csv.read_bytes()
    persist_processed_csv(db_session, first_csv, first_manifest)
    db_session.commit()

    with pytest.raises(ImportConflictError, match="different source provenance"):
        persist_processed_csv(db_session, second_csv, second_manifest)
    db_session.rollback()
    assert count_rows(db_session, DatasetImport) == 1
    assert count_rows(db_session, StudentResponse) == 1


def test_repeated_call_with_pending_import_reuses_staged_result(
    db_session: Session, tmp_path: Path
):
    """A same-session retry stays prepared while preserving only the first staged records."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record(), make_record()])
    first = persist_processed_csv(db_session, csv_path, manifest_path)

    repeated = persist_processed_csv(db_session, csv_path, manifest_path)

    assert first.status == "prepared"
    assert repeated.status == "prepared"
    assert repeated.dataset_import_id == first.dataset_import_id
    assert repeated.responses_staged == 0
    assert len([obj for obj in db_session.new if isinstance(obj, DatasetImport)]) == 1
    assert len([obj for obj in db_session.new if isinstance(obj, StudentResponse)]) == 2
    db_session.rollback()


def test_flushed_same_transaction_import_stays_prepared_until_commit(
    db_session: Session, tmp_path: Path
):
    """A caller flush does not make the service report an uncommitted import as done."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="flush-repeat")
    first = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.flush()

    repeated = persist_processed_csv(db_session, csv_path, manifest_path)

    assert repeated.status == "prepared"
    assert repeated.dataset_import_id == first.dataset_import_id
    assert repeated.responses_staged == 0
    assert count_rows(db_session, DatasetImport) == 1
    assert count_rows(db_session, StudentResponse) == 1
    db_session.commit()


@pytest.mark.parametrize("response_time_ms", [0, 2_147_483_647])
def test_response_time_postgresql_integer_boundaries_are_accepted(
    db_session: Session, tmp_path: Path, response_time_ms: int
):
    csv_path, manifest_path = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=response_time_ms)],
        name=f"boundary-{response_time_ms}",
    )

    result = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()

    response = db_session.scalar(
        select(StudentResponse).where(StudentResponse.dataset_import_id == result.dataset_import_id)
    )
    assert response is not None and response.response_time_ms == response_time_ms


def test_response_time_above_postgresql_integer_range_has_source_row_error(
    db_session: Session, tmp_path: Path
):
    csv_path, manifest_path = write_artifacts(
        tmp_path, [make_record(response_time_ms=2_147_483_648)], name="integer-overflow"
    )

    with pytest.raises(PersistenceValidationError, match="Source row 1 response_time_ms"):
        persist_processed_csv(db_session, csv_path, manifest_path)

    assert count_rows(db_session, Dataset) == 0


@pytest.mark.parametrize("conflicting_source", [False, True])
def test_pending_dataset_import_relationship_is_detected_without_dataset_id(
    db_session: Session, tmp_path: Path, conflicting_source: bool
):
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="pending-rel")
    provenance = DatasetProvenance.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    dataset = Dataset(
        id=uuid4(),
        dataset_key=f"{provenance.dataset_name}:{provenance.version}",
        name=provenance.dataset_name,
        source=provenance.source,
        license=provenance.license,
        source_version=provenance.version,
        is_synthetic=provenance.is_synthetic,
    )
    db_session.add(dataset)
    db_session.commit()
    processed_sha256 = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    pending = DatasetImport(
        id=uuid4(),
        dataset=dataset,
        source_sha256="b" * 64 if conflicting_source else provenance.sha256,
        processed_sha256=processed_sha256,
        processing_version=provenance.processing_version,
        manifest_snapshot=provenance.model_dump(mode="json"),
        source_row_count=1,
        response_row_count=1,
    )
    db_session.add(pending)
    assert pending.dataset_id is None

    expected_error = ImportConflictError if conflicting_source else ImportAlreadyPendingError
    with pytest.raises(expected_error):
        persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.rollback()

    assert count_rows(db_session, StudentResponse) == 0


def test_caller_created_and_flushed_import_reports_visible_not_durable(
    db_session: Session, tmp_path: Path
):
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="caller-import")
    provenance = DatasetProvenance.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    dataset = Dataset(
        id=uuid4(),
        dataset_key=f"{provenance.dataset_name}:{provenance.version}",
        name=provenance.dataset_name,
        source=provenance.source,
        license=provenance.license,
        source_version=provenance.version,
        is_synthetic=provenance.is_synthetic,
    )
    db_session.add(dataset)
    db_session.flush()
    processed_sha256 = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    caller_import = DatasetImport(
        id=uuid4(),
        dataset_id=dataset.id,
        source_sha256=provenance.sha256,
        processed_sha256=processed_sha256,
        processing_version=provenance.processing_version,
        manifest_snapshot=provenance.model_dump(mode="json"),
        source_row_count=1,
        response_row_count=1,
    )
    db_session.add(caller_import)
    db_session.flush()

    result = persist_processed_csv(db_session, csv_path, manifest_path)

    assert result.status == "already_imported"
    assert result.dataset_import_id == caller_import.id
    assert count_rows(db_session, StudentResponse) == 0
    db_session.rollback()


@pytest.mark.parametrize(
    ("conflicting_source", "expected_error"),
    [
        (False, ImportAlreadyPendingError),
        (True, ImportConflictError),
    ],
)
def test_persisted_import_and_relationship_pending_duplicate_are_rejected(
    db_session: Session,
    tmp_path: Path,
    conflicting_source: bool,
    expected_error: type[Exception],
):
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="persisted-pending")
    first = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()
    dataset = db_session.get(Dataset, first.dataset_id)
    persisted = db_session.get(DatasetImport, first.dataset_import_id)
    assert dataset is not None and persisted is not None
    pending = DatasetImport(
        id=uuid4(),
        dataset=dataset,
        source_sha256="b" * 64 if conflicting_source else persisted.source_sha256,
        processed_sha256=persisted.processed_sha256,
        processing_version=persisted.processing_version,
        manifest_snapshot=persisted.manifest_snapshot,
        source_row_count=persisted.source_row_count,
        response_row_count=persisted.response_row_count,
    )
    db_session.add(pending)
    assert pending.dataset_id is None

    with pytest.raises(expected_error):
        persist_processed_csv(db_session, csv_path, manifest_path)

    assert pending in db_session.new
    db_session.rollback()


def test_caller_dirty_dataset_import_is_rejected_before_provenance_check(
    db_session: Session, tmp_path: Path
):
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="dirty-import-first")
    first = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()
    imported = db_session.get(DatasetImport, first.dataset_import_id)
    assert imported is not None
    imported.source_sha256 = "b" * 64
    imported.manifest_snapshot = dict(imported.manifest_snapshot, sha256="b" * 64)
    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record()],
        name="dirty-import-second",
        source_sha256="b" * 64,
    )
    assert csv_path.read_bytes() == second_csv.read_bytes()

    with pytest.raises(ImportConflictError, match="caller-owned pending changes"):
        persist_processed_csv(db_session, second_csv, second_manifest)

    assert imported.source_sha256 == "b" * 64
    db_session.rollback()


def test_prepared_import_cache_prunes_prior_transactions(db_session: Session, tmp_path: Path):
    from app.data.importers.persistence import _SESSION_PREPARED_IMPORTS_KEY

    first_csv, first_manifest = write_artifacts(tmp_path, [make_record()], name="cache-a")
    persist_processed_csv(db_session, first_csv, first_manifest)
    db_session.commit()
    second_csv, second_manifest = write_artifacts(
        tmp_path, [make_record(response_time_ms=1400)], name="cache-b", source_sha256="b" * 64
    )

    persist_processed_csv(db_session, second_csv, second_manifest)

    prepared = db_session.info[_SESSION_PREPARED_IMPORTS_KEY]
    assert len(prepared) == 1
    assert next(iter(prepared.values())) is db_session.get_transaction()
    db_session.rollback()


def test_prepared_import_cache_clears_on_commit_and_session_reuse(
    db_session: Session, tmp_path: Path
):
    from app.data.importers.persistence import _SESSION_PREPARED_IMPORTS_KEY

    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="cache-commit")
    first = persist_processed_csv(db_session, csv_path, manifest_path)
    assert _SESSION_PREPARED_IMPORTS_KEY in db_session.info

    db_session.commit()

    assert _SESSION_PREPARED_IMPORTS_KEY not in db_session.info
    repeated = persist_processed_csv(db_session, csv_path, manifest_path)
    assert repeated.status == "already_imported"
    assert repeated.dataset_import_id == first.dataset_import_id
    assert _SESSION_PREPARED_IMPORTS_KEY not in db_session.info


def test_prepared_import_cache_clears_on_rollback_and_allows_session_reuse(
    db_session: Session, tmp_path: Path
):
    from app.data.importers.persistence import _SESSION_PREPARED_IMPORTS_KEY

    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="cache-rollback")
    first = persist_processed_csv(db_session, csv_path, manifest_path)
    assert _SESSION_PREPARED_IMPORTS_KEY in db_session.info

    db_session.rollback()

    assert _SESSION_PREPARED_IMPORTS_KEY not in db_session.info
    retried = persist_processed_csv(db_session, csv_path, manifest_path)
    assert retried.status == "prepared"
    assert retried.dataset_import_id != first.dataset_import_id
    db_session.rollback()
    assert _SESSION_PREPARED_IMPORTS_KEY not in db_session.info


def test_same_source_session_id_is_scoped_to_student_and_reused_within_student(
    db_session: Session, tmp_path: Path
):
    """Composite session identity permits reuse across students without collapsing rows."""
    records = [
        make_record(student_id="student-001", session_id="shared-session"),
        make_record(student_id="student-002", session_id="shared-session"),
        make_record(student_id="student-001", session_id="shared-session", response_time_ms=1400),
    ]
    csv_path, manifest_path = write_artifacts(tmp_path, records, name="shared-session-id")

    result = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()

    responses = list(
        db_session.scalars(
            select(StudentResponse)
            .where(StudentResponse.dataset_import_id == result.dataset_import_id)
            .order_by(StudentResponse.source_row_number)
        )
    )
    assert responses[0].study_session_id == responses[2].study_session_id
    assert responses[0].study_session_id != responses[1].study_session_id
    assert count_rows(db_session, StudySession) == 2

    session_identities = list(
        db_session.scalars(
            select(ExternalIdentity).where(ExternalIdentity.entity_type == "session")
        )
    )
    assert len(session_identities) == 2
    assert len({identity.internal_id for identity in session_identities}) == 2
    decoded = {
        tuple(
            json.loads(
                base64.urlsafe_b64decode(
                    identity.external_id.removeprefix("session-v1:")
                    + "=" * (-len(identity.external_id.removeprefix("session-v1:")) % 4)
                )
            )
        )
        for identity in session_identities
    }
    assert decoded == {
        ("mindmap-ai-session-identity-v1", "student-001", "shared-session"),
        ("mindmap-ai-session-identity-v1", "student-002", "shared-session"),
    }


def test_composite_session_identity_is_delimiter_safe_for_unicode_values():
    first = _session_identity_external_id("learner:青", "session:one")
    second = _session_identity_external_id("learner", "青:session:one")
    assert first != second
    assert first.startswith("session-v1:")

    encoded = first.removeprefix("session-v1:")
    decoded = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    assert json.loads(decoded) == [
        "mindmap-ai-session-identity-v1",
        "learner:青",
        "session:one",
    ]


def test_source_session_id_with_nul_is_encoded_before_database_storage(
    db_session: Session, tmp_path: Path
):
    """NUL in the raw session component survives only inside its safe composite token."""
    csv_path, manifest_path = write_artifacts(
        tmp_path, [make_record(session_id="session\x00:東京")], name="nul-source-session"
    )

    result = persist_processed_csv(db_session, csv_path, manifest_path)
    identities = list(
        db_session.scalars(
            select(ExternalIdentity).where(
                ExternalIdentity.dataset_id == result.dataset_id,
                ExternalIdentity.entity_type == "session",
            )
        )
    )

    assert len(identities) == 1
    assert "\x00" not in identities[0].external_id
    encoded = identities[0].external_id.removeprefix("session-v1:")
    decoded = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    assert json.loads(decoded) == [
        "mindmap-ai-session-identity-v1",
        "student-001",
        "session\x00:東京",
    ]
    db_session.rollback()


@pytest.mark.parametrize("field_name", ["student_id", "topic_id", "question_id"])
def test_persistence_rejects_nul_raw_ids_before_database_writes(
    db_session: Session, tmp_path: Path, field_name: str
):
    """The persistence boundary rejects invalid raw identity values before staging data."""
    record = make_record().model_copy(update={field_name: "external\x00id"})
    csv_path, manifest_path = write_artifacts(tmp_path, [record], name=f"nul-{field_name}")

    with pytest.raises(PersistenceValidationError):
        persist_processed_csv(db_session, csv_path, manifest_path)

    assert count_rows(db_session, Dataset) == 0
    assert not db_session.new


def test_existing_session_owned_by_another_student_is_rejected(db_session: Session, tmp_path: Path):
    """A database session at the composite identity cannot be reassigned."""
    first_csv, first_manifest = write_artifacts(tmp_path, [make_record()], name="owner-first")
    persist_processed_csv(db_session, first_csv, first_manifest)
    db_session.commit()
    target_session_id = deterministic_internal_id(
        "synthetic-student-interactions:1.0.0",
        "session",
        _session_identity_external_id("student-002", "student-001-session-001"),
    )
    owner = db_session.scalar(select(User).where(User.display_name == "Synthetic learner"))
    assert owner is not None
    db_session.add(
        StudySession(
            id=target_session_id,
            user_id=owner.id,
            started_at=BASE_TIME,
            ended_at=BASE_TIME,
            is_synthetic=True,
        )
    )
    db_session.commit()
    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [
            make_record(
                student_id="student-002",
                session_id="student-001-session-001",
                response_time_ms=1400,
            )
        ],
        name="owner-second",
        source_sha256="b" * 64,
    )

    with pytest.raises(SessionOwnershipError, match="belongs to user"):
        persist_processed_csv(db_session, second_csv, second_manifest)
    db_session.rollback()

    assert count_rows(db_session, DatasetImport) == 1
    assert count_rows(db_session, StudentResponse) == 1
    assert count_rows(db_session, User) == 1


def test_catalog_metadata_conflict_is_not_overwritten(db_session: Session, tmp_path: Path):
    """A catalog difficulty conflict rejects a later import without changing the question."""
    first_csv, first_manifest = write_artifacts(tmp_path, [make_record()], name="catalog-first")
    persist_processed_csv(db_session, first_csv, first_manifest)
    db_session.commit()
    question = db_session.scalar(select(Question).where(Question.code == "question-001-001"))
    assert question is not None
    question.difficulty = 0.3
    db_session.commit()
    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1300)],
        name="catalog-second",
        source_sha256="b" * 64,
    )

    with pytest.raises(CatalogPersistenceError, match="difficulty conflicts"):
        persist_processed_csv(db_session, second_csv, second_manifest)
    db_session.rollback()

    assert db_session.scalar(select(Question.difficulty).where(Question.id == question.id)) == 0.3
    assert count_rows(db_session, DatasetImport) == 1


def test_missing_catalog_reference_is_rejected_before_database_writes(
    db_session: Session, tmp_path: Path
):
    """Unknown CSV catalog IDs produce an actionable domain error before persistence."""
    invalid = make_record().model_copy(update={"question_id": "question-999-001"})
    csv_path, manifest_path = write_artifacts(tmp_path, [invalid], name="missing-question")

    with pytest.raises(CatalogPersistenceError, match="unknown question_id"):
        persist_processed_csv(db_session, csv_path, manifest_path)

    assert count_rows(db_session, Dataset) == 0
    assert not db_session.new


def test_manifest_provenance_must_match_records_and_dataset(db_session: Session, tmp_path: Path):
    """Incorrect synthetic metadata is rejected before any database work."""
    csv_path, manifest_path = write_artifacts(
        tmp_path,
        [make_record().model_copy(update={"is_synthetic": False})],
        name="manifest-mismatch",
        is_synthetic=False,
    )

    with pytest.raises(CatalogPersistenceError, match="is_synthetic must be true"):
        persist_processed_csv(db_session, csv_path, manifest_path)

    assert count_rows(db_session, Dataset) == 0


def test_metadata_change_for_existing_dataset_is_rejected(db_session: Session, tmp_path: Path):
    """A manifest cannot silently repurpose an existing Dataset key."""
    db_session.add(
        Dataset(
            id=uuid4(),
            dataset_key="synthetic-student-interactions:1.0.0",
            name="Different dataset name",
            source="Generated locally for persistence tests",
            license="Not applicable; test fixture",
            source_version="1.0.0",
            is_synthetic=True,
        )
    )
    db_session.commit()
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()])

    with pytest.raises(MetadataInconsistencyError, match="field name conflicts"):
        persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.rollback()
    assert count_rows(db_session, DatasetImport) == 0


def test_dirty_loaded_dataset_is_not_overwritten_or_used_as_preflight_truth(
    db_session: Session, tmp_path: Path
):
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="dirty-dataset-first")
    result = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()
    dataset = db_session.get(Dataset, result.dataset_id)
    assert dataset is not None
    dataset.source = "caller-owned unsaved source"
    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1400)],
        name="dirty-dataset-second",
        source_sha256="b" * 64,
    )

    with pytest.raises(PersistenceConflictError, match="caller-owned pending changes"):
        persist_processed_csv(db_session, second_csv, second_manifest)

    assert dataset.source == "caller-owned unsaved source"
    with db_session.no_autoflush:
        assert count_rows(db_session, DatasetImport) == 1
    db_session.rollback()


@pytest.mark.parametrize("entity", ["user", "session"])
def test_dirty_loaded_user_or_session_is_rejected_without_overwrite(
    db_session: Session, tmp_path: Path, entity: str
):
    csv_path, manifest_path = write_artifacts(
        tmp_path, [make_record()], name=f"dirty-{entity}-first"
    )
    persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()
    if entity == "user":
        changed = db_session.scalar(select(User))
        assert changed is not None
        changed.display_name = "caller-owned name"
    else:
        changed = db_session.scalar(select(StudySession))
        assert changed is not None
        changed.started_at = BASE_TIME - timedelta(minutes=1)
    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1400)],
        name=f"dirty-{entity}-second",
        source_sha256="b" * 64,
    )

    with pytest.raises(PersistenceConflictError, match="Caller has pending changes"):
        persist_processed_csv(db_session, second_csv, second_manifest)

    with db_session.no_autoflush:
        assert count_rows(db_session, DatasetImport) == 1
    db_session.rollback()


def test_naive_response_timestamp_is_rejected_with_source_row(db_session: Session, tmp_path: Path):
    """Timezone-less event timestamps are not persisted as ambiguous instants."""
    naive = make_record().model_copy(update={"responded_at": datetime(2025, 2, 1)})
    csv_path, manifest_path = write_artifacts(tmp_path, [naive], name="naive-time")

    with pytest.raises(PersistenceValidationError, match="Source row 1.*timezone"):
        persist_processed_csv(db_session, csv_path, manifest_path)
    assert count_rows(db_session, Dataset) == 0


def test_blank_external_student_id_is_rejected_with_source_row(db_session: Session, tmp_path: Path):
    """Whitespace-only source identities are rejected without normalization."""
    blank_identity = make_record().model_copy(update={"student_id": "   "})
    csv_path, manifest_path = write_artifacts(tmp_path, [blank_identity], name="blank-student")

    with pytest.raises(PersistenceValidationError, match="Source row 1 has a blank student_id"):
        persist_processed_csv(db_session, csv_path, manifest_path)
    assert count_rows(db_session, Dataset) == 0


def test_processed_hash_and_rows_use_original_snapshot_during_file_mutation(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Persisted rows and digest come from the original snapshot despite path changes."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], name="changing-file")
    import app.data.importers.persistence as persistence_module

    original_bytes = csv_path.read_bytes()
    altered_csv, _ = write_artifacts(
        tmp_path, [make_record(response_time_ms=9999)], name="changing-file-altered"
    )
    altered_bytes = altered_csv.read_bytes()
    original_parser = persistence_module.validate_interaction_csv_bytes

    def swap_path_while_parsing(snapshot: bytes):
        assert snapshot == original_bytes
        csv_path.write_bytes(altered_bytes)
        try:
            return original_parser(snapshot)
        finally:
            csv_path.write_bytes(original_bytes)

    monkeypatch.setattr(
        persistence_module, "validate_interaction_csv_bytes", swap_path_while_parsing
    )

    result = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()

    response = db_session.scalar(
        select(StudentResponse).where(StudentResponse.dataset_import_id == result.dataset_import_id)
    )
    assert result.processed_sha256 == hashlib.sha256(original_bytes).hexdigest()
    assert response is not None and response.response_time_ms == 1200
    assert csv_path.read_bytes() == original_bytes


def test_service_does_not_commit_flush_or_rollback_when_dataset_exists(
    db_session: Session, tmp_path: Path
):
    """Existing-dataset path leaves transaction control and flush to its caller."""
    db_session.add(
        Dataset(
            id=uuid4(),
            dataset_key="synthetic-student-interactions:1.0.0",
            name="synthetic-student-interactions",
            source="Generated locally for persistence tests",
            license="Not applicable; test fixture",
            source_version="1.0.0",
            is_synthetic=True,
        )
    )
    db_session.commit()
    calls = {"flush": 0, "commit": 0, "rollback": 0}
    event.listen(db_session, "after_flush", lambda *_: calls.__setitem__("flush", 1))
    event.listen(db_session, "after_commit", lambda *_: calls.__setitem__("commit", 1))
    event.listen(db_session, "after_rollback", lambda *_: calls.__setitem__("rollback", 1))
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()])

    result = persist_processed_csv(db_session, csv_path, manifest_path)

    assert result.status == "prepared"
    assert calls == {"flush": 0, "commit": 0, "rollback": 0}
    assert db_session.in_transaction()
    assert any(isinstance(obj, StudentResponse) for obj in db_session.new)


def test_dataset_insert_does_not_autoflush_unrelated_pending_objects(
    db_session: Session, tmp_path: Path
):
    """Creating a Dataset leaves invalid caller work pending without an ORM flush."""
    unrelated = User(display_name=None, is_synthetic=True)  # type: ignore[arg-type]
    db_session.add(unrelated)
    calls = {"flush": 0}
    event.listen(db_session, "after_flush", lambda *_: calls.__setitem__("flush", 1))
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()])

    persist_processed_csv(db_session, csv_path, manifest_path)

    assert calls["flush"] == 0
    assert unrelated in db_session.new
    assert len([obj for obj in db_session.new if isinstance(obj, StudentResponse)]) == 1
    db_session.rollback()


def test_session_boundary_update_does_not_autoflush_unrelated_pending_objects(
    db_session: Session, tmp_path: Path
):
    later_csv, later_manifest = write_artifacts(
        tmp_path,
        [make_record(responded_at=BASE_TIME + timedelta(minutes=2))],
        name="boundary-update-first",
    )
    persist_processed_csv(db_session, later_csv, later_manifest)
    db_session.commit()
    unrelated = User(display_name=None, is_synthetic=True)  # type: ignore[arg-type]
    db_session.add(unrelated)
    calls = {"flush": 0}
    event.listen(db_session, "after_flush", lambda *_: calls.__setitem__("flush", 1))
    earlier_csv, earlier_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1400, responded_at=BASE_TIME)],
        name="boundary-update-second",
        source_sha256="b" * 64,
    )

    persist_processed_csv(db_session, earlier_csv, earlier_manifest)

    assert calls["flush"] == 0
    assert unrelated in db_session.new
    db_session.rollback()


def test_external_session_uuid_uses_dataset_scoped_identity_service(
    db_session: Session, tmp_path: Path
):
    """Imported session primary keys follow the existing v2 Identity Service UUID."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()])
    result = persist_processed_csv(db_session, csv_path, manifest_path)
    db_session.commit()
    expected_id = deterministic_internal_id(
        "synthetic-student-interactions:1.0.0",
        "session",
        _session_identity_external_id("student-001", "student-001-session-001"),
    )

    assert db_session.get(StudySession, expected_id) is not None
    assert db_session.get(DatasetImport, result.dataset_import_id) is not None

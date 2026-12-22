"""PostgreSQL integration tests for atomic and concurrent persistence."""

from __future__ import annotations

import csv
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from queue import Queue
from time import monotonic, sleep
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.data.importers import cli as importer_cli
from app.data.importers.identity import IdentityRequest, resolve_external_identities
from app.data.importers.persistence import (
    ImportAlreadyPendingError,
    MetadataInconsistencyError,
    SessionOwnershipError,
    _dataset_import_lock_key,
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
    Subject,
    Topic,
    User,
    question_topics,
)

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
BASE_TIME = datetime(2025, 3, 1, tzinfo=UTC)


def _is_test_database(database_url: str | None) -> bool:
    """Require an explicitly named disposable PostgreSQL database."""
    if not database_url:
        return False
    database_name = make_url(database_url).database
    if database_name is None:
        return False
    name = database_name.lower()
    return name == "test" or name.endswith(("_test", "-test"))


pytestmark = pytest.mark.skipif(
    not _is_test_database(TEST_DATABASE_URL),
    reason="Set TEST_DATABASE_URL to a disposable PostgreSQL database ending in _test.",
)


@pytest.fixture
def postgres_session():
    """Create and remove an isolated schema, even if table cleanup fails."""
    assert TEST_DATABASE_URL is not None
    engine = create_engine(TEST_DATABASE_URL)
    schema_name = f"persistence_test_{uuid4().hex}"
    isolated_engine = engine.execution_options(schema_translate_map={None: schema_name})
    schema_created = False
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
        schema_created = True
        Base.metadata.create_all(isolated_engine)
        with Session(isolated_engine) as session:
            yield session
    finally:
        try:
            if schema_created:
                Base.metadata.drop_all(isolated_engine)
        finally:
            try:
                if schema_created:
                    with engine.begin() as connection:
                        connection.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
            finally:
                isolated_engine.dispose()
                engine.dispose()


def make_record(
    *,
    student_id: str = "student-001",
    session_id: str = "student-001-session-001",
    question_id: str = "question-001-001",
    topic_id: str = "topic-001",
    difficulty: str = "0.2",
    response_time_ms: int = 1200,
) -> InteractionRecord:
    """Build a valid synthetic catalog interaction."""
    return InteractionRecord(
        student_id=student_id,
        session_id=session_id,
        topic_id=topic_id,
        question_id=question_id,
        difficulty=difficulty,
        is_correct=True,
        response_time_ms=response_time_ms,
        responded_at=BASE_TIME,
        is_synthetic=True,
    )


def write_artifacts(
    tmp_path, records: list[InteractionRecord], name: str, *, source_sha256: str = "c" * 64
):
    """Write a small processed CSV and source provenance manifest."""
    csv_path = tmp_path / f"{name}.csv"
    manifest_path = tmp_path / f"{name}.manifest.json"
    with csv_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(record.model_dump(mode="json") for record in records)
    provenance = DatasetProvenance(
        dataset_name="synthetic-student-interactions",
        source="Generated locally for PostgreSQL tests",
        license="Not applicable; test fixture",
        version="1.0.0",
        is_synthetic=True,
        sha256=source_sha256,
        processing_version="1.0.0",
    )
    manifest_path.write_text(
        json.dumps(provenance.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    return csv_path, manifest_path


def count_rows(session: Session, model: type) -> int:
    """Count rows for one ORM model."""
    return session.scalar(select(func.count()).select_from(model)) or 0


def wait_until_lock_is_blocked(
    bind, backend_pid: int, dataset_key: str, timeout: float = 10
) -> bool:
    """Wait until PostgreSQL reports the worker blocked on this dataset lock."""
    unsigned_key = _dataset_import_lock_key(dataset_key) & ((1 << 64) - 1)
    class_id = unsigned_key >> 32
    object_id = unsigned_key & 0xFFFFFFFF
    statement = text(
        "SELECT EXISTS (SELECT 1 FROM pg_locks "
        "WHERE locktype='advisory' AND pid=:pid AND NOT granted "
        "AND classid=CAST(:class_id AS oid) "
        "AND objid=CAST(:object_id AS oid) AND objsubid=1)"
    )
    deadline = monotonic() + timeout
    with bind.connect() as connection:
        while monotonic() < deadline:
            if connection.scalar(
                statement, {"pid": backend_pid, "class_id": class_id, "object_id": object_id}
            ):
                return True
            sleep(0.01)
    return False


def test_complete_postgres_import_has_expected_foreign_keys_and_lineage(
    postgres_session: Session, tmp_path
) -> None:
    """The full import persists catalog, identity, session, user, and response relations."""
    records = [
        make_record(),
        make_record(response_time_ms=1400),
        make_record(
            student_id="student-002",
            session_id="student-001-session-001",
            question_id="question-002-001",
            topic_id="topic-002",
            response_time_ms=1800,
        ),
    ]
    csv_path, manifest_path = write_artifacts(tmp_path, records, "complete")

    result = persist_processed_csv(postgres_session, csv_path, manifest_path)
    assert result.status == "prepared"
    postgres_session.commit()

    dataset = postgres_session.get(Dataset, result.dataset_id)
    imported = postgres_session.get(DatasetImport, result.dataset_import_id)
    assert dataset is not None and imported is not None
    assert imported.dataset_id == dataset.id
    assert imported.processed_sha256 == result.processed_sha256
    assert count_rows(postgres_session, StudentResponse) == 3
    assert count_rows(postgres_session, StudySession) == 2
    assert count_rows(postgres_session, User) == 2
    assert count_rows(postgres_session, KnowledgeState) == 0
    assert count_rows(postgres_session, ExternalIdentity) == 53

    responses = list(
        postgres_session.scalars(
            select(StudentResponse)
            .where(StudentResponse.dataset_import_id == imported.id)
            .order_by(StudentResponse.source_row_number)
        )
    )
    assert [response.source_row_number for response in responses] == [1, 2, 3]
    assert responses[0].study_session_id == responses[1].study_session_id
    assert responses[0].study_session.user_id == responses[1].study_session.user_id
    assert responses[2].study_session.user_id != responses[0].study_session.user_id
    assert responses[0].question.code == "question-001-001"
    assert responses[2].question.topics[0].code == "topic-002"


def test_repeated_postgres_import_is_a_noop(postgres_session: Session, tmp_path) -> None:
    """A committed import is returned as already imported without new records."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record(), make_record()], "repeat")
    first = persist_processed_csv(postgres_session, csv_path, manifest_path)
    postgres_session.commit()
    before = (
        count_rows(postgres_session, DatasetImport),
        count_rows(postgres_session, StudentResponse),
        count_rows(postgres_session, StudySession),
    )

    repeated = persist_processed_csv(postgres_session, csv_path, manifest_path)

    assert repeated.status == "already_imported"
    assert repeated.dataset_import_id == first.dataset_import_id
    assert repeated.responses_staged == 0
    assert before == (
        count_rows(postgres_session, DatasetImport),
        count_rows(postgres_session, StudentResponse),
        count_rows(postgres_session, StudySession),
    )


def test_importer_cli_commits_new_import_and_reports_repeat(
    postgres_session: Session,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The real CLI commits a new import and reports a repeat without duplicate rows."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], "cli-persistence")
    factory = sessionmaker(
        bind=postgres_session.get_bind(), autoflush=False, expire_on_commit=False
    )
    monkeypatch.setattr(importer_cli, "get_session_factory", lambda: factory)
    arguments = [str(csv_path), str(manifest_path)]

    assert importer_cli.main(arguments) == 0
    assert "Import committed" in capsys.readouterr().out
    assert count_rows(postgres_session, DatasetImport) == 1
    assert count_rows(postgres_session, StudentResponse) == 1

    assert importer_cli.main(arguments) == 0
    assert "Already imported" in capsys.readouterr().out
    assert count_rows(postgres_session, DatasetImport) == 1
    assert count_rows(postgres_session, StudentResponse) == 1


def test_postgres_transaction_rollback_discards_entire_import(
    postgres_session: Session, tmp_path
) -> None:
    """Rollback removes all import work while preserving pre-existing legacy rows."""
    legacy_user = User(id=uuid4(), display_name="Legacy learner", is_synthetic=False)
    legacy_subject = Subject(
        id=uuid4(), code="LEGACY-ROLLBACK", name="Legacy subject", is_synthetic=False
    )
    legacy_topic = Topic(
        id=uuid4(),
        subject_id=legacy_subject.id,
        code="legacy-topic",
        name="Legacy topic",
        is_synthetic=False,
    )
    legacy_question = Question(
        id=uuid4(),
        subject_id=legacy_subject.id,
        code="legacy-question",
        prompt="Legacy question",
        difficulty=0.5,
        is_synthetic=False,
        topics=[legacy_topic],
    )
    legacy_session = StudySession(
        id=uuid4(),
        user_id=legacy_user.id,
        started_at=BASE_TIME,
        ended_at=BASE_TIME,
        is_synthetic=False,
    )
    legacy_response = StudentResponse(
        study_session_id=legacy_session.id,
        question_id=legacy_question.id,
        is_correct=True,
        response_time_ms=0,
        responded_at=BASE_TIME,
        is_synthetic=False,
    )
    postgres_session.add_all(
        [
            legacy_user,
            legacy_subject,
            legacy_topic,
            legacy_question,
            legacy_session,
            legacy_response,
        ]
    )
    postgres_session.commit()
    baseline = {
        model: count_rows(postgres_session, model)
        for model in (
            Dataset,
            DatasetImport,
            ExternalIdentity,
            User,
            StudySession,
            Subject,
            Topic,
            Question,
            StudentResponse,
        )
    }
    baseline_question_topics = postgres_session.scalar(
        select(func.count()).select_from(question_topics)
    )
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], "rollback")
    persist_processed_csv(postgres_session, csv_path, manifest_path)
    postgres_session.flush()

    for model in (
        Dataset,
        DatasetImport,
        ExternalIdentity,
        User,
        StudySession,
        Subject,
        Topic,
        Question,
        StudentResponse,
    ):
        assert count_rows(postgres_session, model) > baseline[model]
    assert (
        postgres_session.scalar(select(func.count()).select_from(question_topics))
        > baseline_question_topics
    )

    postgres_session.add_all(
        [
            User(id=uuid4(), display_name="Duplicate email A", email="same@example.test"),
            User(id=uuid4(), display_name="Duplicate email B", email="same@example.test"),
        ]
    )

    with pytest.raises(IntegrityError):
        postgres_session.commit()
    postgres_session.rollback()

    with Session(postgres_session.get_bind()) as observer:
        for model, expected_count in baseline.items():
            assert count_rows(observer, model) == expected_count
        assert (
            observer.scalar(select(func.count()).select_from(question_topics))
            == baseline_question_topics
        )


def test_concurrent_duplicate_import_waits_then_returns_already_imported(
    postgres_session: Session, tmp_path
) -> None:
    """A concurrent same-dataset import waits for the first transaction's lock."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], "concurrent")
    bind = postgres_session.get_bind()
    first_session = Session(bind)
    backend_pids: Queue[int] = Queue()
    executor = ThreadPoolExecutor(max_workers=1)

    def import_in_second_transaction():
        with Session(bind) as session:
            backend_pids.put(session.scalar(select(func.pg_backend_pid())))
            result = persist_processed_csv(session, csv_path, manifest_path)
            session.commit()
            return result

    try:
        first_result = persist_processed_csv(first_session, csv_path, manifest_path)
        future = executor.submit(import_in_second_transaction)
        second_pid = backend_pids.get(timeout=10)
        assert wait_until_lock_is_blocked(bind, second_pid, "synthetic-student-interactions:1.0.0")
        assert not future.done()
        first_session.commit()
        second_result = future.result(timeout=30)
    finally:
        try:
            if first_session.in_transaction():
                first_session.rollback()
        finally:
            try:
                first_session.close()
            finally:
                executor.shutdown(wait=True, cancel_futures=True)

    assert first_result.status == "prepared"
    assert second_result.status == "already_imported"
    assert first_result.dataset_import_id == second_result.dataset_import_id
    assert count_rows(postgres_session, DatasetImport) == 1
    assert count_rows(postgres_session, StudentResponse) == 1


def test_nested_rollback_invalidates_prepared_cache_and_allows_session_reuse(
    postgres_session: Session, tmp_path
) -> None:
    """Rolled-back savepoint work cannot label a caller-pending import prepared."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], "nested-rollback")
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
    postgres_session.add(dataset)
    postgres_session.commit()

    from app.data.importers.persistence import _SESSION_PREPARED_IMPORTS_KEY

    root = postgres_session.begin()
    nested = postgres_session.begin_nested()
    prepared = persist_processed_csv(postgres_session, csv_path, manifest_path)
    assert prepared.status == "prepared"
    nested.rollback()

    assert _SESSION_PREPARED_IMPORTS_KEY not in postgres_session.info
    pending = DatasetImport(
        id=uuid4(),
        dataset_id=dataset.id,
        source_sha256=provenance.sha256 or "",
        processed_sha256=hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        processing_version=provenance.processing_version or "",
        manifest_snapshot=provenance.model_dump(mode="json"),
        source_row_count=1,
        response_row_count=1,
    )
    postgres_session.add(pending)

    with pytest.raises(ImportAlreadyPendingError):
        persist_processed_csv(postgres_session, csv_path, manifest_path)

    assert pending in postgres_session.new
    root.rollback()
    assert _SESSION_PREPARED_IMPORTS_KEY not in postgres_session.info
    assert count_rows(postgres_session, DatasetImport) == 0
    assert count_rows(postgres_session, StudentResponse) == 0

    retried = persist_processed_csv(postgres_session, csv_path, manifest_path)
    assert retried.status == "prepared"
    postgres_session.rollback()


def test_successful_nested_completion_promotes_cache_until_root_rollback(
    postgres_session: Session, tmp_path
) -> None:
    """Savepoint commits remain prepared in the parent until the root ends."""
    from app.data.importers.persistence import _SESSION_PREPARED_IMPORTS_KEY

    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], "nested-commit")
    root = postgres_session.begin()
    nested = postgres_session.begin_nested()

    first = persist_processed_csv(postgres_session, csv_path, manifest_path)
    nested.commit()

    cached = postgres_session.info[_SESSION_PREPARED_IMPORTS_KEY]
    assert next(iter(cached.values())) is root
    repeated = persist_processed_csv(postgres_session, csv_path, manifest_path)
    assert repeated.status == "prepared"
    assert repeated.dataset_import_id == first.dataset_import_id
    assert repeated.responses_staged == 0

    root.rollback()
    assert _SESSION_PREPARED_IMPORTS_KEY not in postgres_session.info
    assert count_rows(postgres_session, Dataset) == 0
    assert count_rows(postgres_session, DatasetImport) == 0
    assert count_rows(postgres_session, StudentResponse) == 0

    reused = persist_processed_csv(postgres_session, csv_path, manifest_path)
    assert reused.status == "prepared"
    assert reused.dataset_import_id != first.dataset_import_id
    postgres_session.rollback()


def test_nested_rollback_preserves_parent_prepared_import_cache_entry(
    postgres_session: Session, tmp_path
) -> None:
    """Rolling back a savepoint only removes its own prepared-import markers."""
    from app.data.importers.persistence import _SESSION_PREPARED_IMPORTS_KEY

    first_csv, first_manifest = write_artifacts(tmp_path, [make_record()], "parent-prepared")
    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1400)],
        "nested-child-prepared",
        source_sha256="d" * 64,
    )
    root = postgres_session.begin()
    first = persist_processed_csv(postgres_session, first_csv, first_manifest)
    nested = postgres_session.begin_nested()
    second = persist_processed_csv(postgres_session, second_csv, second_manifest)

    cache = postgres_session.info[_SESSION_PREPARED_IMPORTS_KEY]
    first_key = (first.dataset_id, first.processed_sha256, first.processing_version)
    second_key = (second.dataset_id, second.processed_sha256, second.processing_version)
    assert cache[first_key] is root
    assert cache[second_key] is nested

    nested.rollback()

    cache = postgres_session.info[_SESSION_PREPARED_IMPORTS_KEY]
    assert cache == {first_key: root}
    repeated = persist_processed_csv(postgres_session, first_csv, first_manifest)
    assert repeated.status == "prepared"
    assert repeated.dataset_import_id == first.dataset_import_id

    root.rollback()
    assert _SESSION_PREPARED_IMPORTS_KEY not in postgres_session.info


def test_dataset_scalar_preflight_detects_external_change_after_object_loaded(
    postgres_session: Session, tmp_path
) -> None:
    first_csv, first_manifest = write_artifacts(tmp_path, [make_record()], "stale-dataset-first")
    first = persist_processed_csv(postgres_session, first_csv, first_manifest)
    postgres_session.commit()
    loaded_dataset = postgres_session.get(Dataset, first.dataset_id)
    assert loaded_dataset is not None

    with Session(postgres_session.get_bind()) as other_session:
        other_session.execute(
            update(Dataset).where(Dataset.id == first.dataset_id).values(source="changed elsewhere")
        )
        other_session.commit()

    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1400)],
        "stale-dataset-second",
        source_sha256="d" * 64,
    )
    with pytest.raises(MetadataInconsistencyError, match="field source conflicts"):
        persist_processed_csv(postgres_session, second_csv, second_manifest)
    postgres_session.rollback()
    assert loaded_dataset.source == "changed elsewhere"


def test_user_scalar_preflight_detects_external_change_after_object_loaded(
    postgres_session: Session, tmp_path
) -> None:
    first_csv, first_manifest = write_artifacts(tmp_path, [make_record()], "stale-user-first")
    persist_processed_csv(postgres_session, first_csv, first_manifest)
    postgres_session.commit()
    loaded_user = postgres_session.scalar(
        select(User).where(User.display_name == "Synthetic learner")
    )
    assert loaded_user is not None and loaded_user.is_synthetic

    with Session(postgres_session.get_bind()) as other_session:
        other_session.execute(
            update(User).where(User.id == loaded_user.id).values(is_synthetic=False)
        )
        other_session.commit()

    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1400)],
        "stale-user-second",
        source_sha256="e" * 64,
    )
    with pytest.raises(MetadataInconsistencyError, match="is_synthetic=False"):
        persist_processed_csv(postgres_session, second_csv, second_manifest)
    postgres_session.rollback()
    assert loaded_user.is_synthetic is False


def test_study_session_scalar_preflight_detects_external_owner_change_after_load(
    postgres_session: Session, tmp_path
) -> None:
    first_csv, first_manifest = write_artifacts(tmp_path, [make_record()], "stale-session-first")
    persist_processed_csv(postgres_session, first_csv, first_manifest)
    postgres_session.commit()
    loaded_session = postgres_session.scalar(select(StudySession))
    assert loaded_session is not None
    other_user_id = uuid4()

    with Session(postgres_session.get_bind()) as other_session:
        other_session.add(
            User(id=other_user_id, display_name="Other synthetic learner", is_synthetic=True)
        )
        other_session.flush()
        other_session.execute(
            update(StudySession)
            .where(StudySession.id == loaded_session.id)
            .values(user_id=other_user_id)
        )
        other_session.commit()

    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record(response_time_ms=1400)],
        "stale-session-second",
        source_sha256="f" * 64,
    )
    with pytest.raises(SessionOwnershipError, match="belongs to user"):
        persist_processed_csv(postgres_session, second_csv, second_manifest)
    postgres_session.rollback()
    assert loaded_session.user_id == other_user_id


def test_dataset_import_preflight_uses_fresh_database_provenance(
    postgres_session: Session, tmp_path
) -> None:
    first_csv, first_manifest = write_artifacts(tmp_path, [make_record()], "fresh-import-first")
    first = persist_processed_csv(postgres_session, first_csv, first_manifest)
    postgres_session.commit()
    loaded_import = postgres_session.get(DatasetImport, first.dataset_import_id)
    assert loaded_import is not None

    second_csv, second_manifest = write_artifacts(
        tmp_path,
        [make_record()],
        "fresh-import-second",
        source_sha256="d" * 64,
    )
    assert first_csv.read_bytes() == second_csv.read_bytes()
    second_manifest_snapshot = json.loads(second_manifest.read_text(encoding="utf-8"))
    with Session(postgres_session.get_bind()) as other_session:
        other_session.execute(
            update(DatasetImport)
            .where(DatasetImport.id == first.dataset_import_id)
            .values(source_sha256="d" * 64, manifest_snapshot=second_manifest_snapshot)
        )
        other_session.commit()

    result = persist_processed_csv(postgres_session, second_csv, second_manifest)

    assert result.status == "already_imported"
    assert result.dataset_import_id == first.dataset_import_id


def test_maximum_composite_session_token_is_stored_without_truncation(
    postgres_session: Session,
) -> None:
    dataset = Dataset(
        id=uuid4(),
        dataset_key="max-composite-session-test-v1",
        name="Maximum composite test",
        source="PostgreSQL integration test",
        license="Not applicable; test fixture",
        source_version="1.0.0",
        is_synthetic=True,
    )
    postgres_session.add(dataset)
    postgres_session.flush()
    token = _session_identity_external_id("\x00" * 80, "\x00" * 100)

    resolved = resolve_external_identities(
        postgres_session, dataset.id, [IdentityRequest("session", token)]
    )
    postgres_session.flush()
    stored_token = postgres_session.scalar(
        select(ExternalIdentity.external_id).where(
            ExternalIdentity.dataset_id == dataset.id,
            ExternalIdentity.entity_type == "session",
            ExternalIdentity.internal_id == resolved[("session", token)],
        )
    )

    assert len(token) == 1505
    assert stored_token == token
    postgres_session.commit()


def test_postgres_unique_constraints_and_legacy_response_rows_remain_valid(
    postgres_session: Session, tmp_path
) -> None:
    """Import/source-row uniqueness is enforced while legacy null lineage still works."""
    csv_path, manifest_path = write_artifacts(tmp_path, [make_record()], "constraints")
    result = persist_processed_csv(postgres_session, csv_path, manifest_path)
    postgres_session.commit()
    imported = postgres_session.get(DatasetImport, result.dataset_import_id)
    response = postgres_session.scalar(
        select(StudentResponse).where(StudentResponse.dataset_import_id == result.dataset_import_id)
    )
    assert imported is not None and response is not None

    postgres_session.add(
        DatasetImport(
            id=uuid4(),
            dataset_id=imported.dataset_id,
            source_sha256=imported.source_sha256,
            processed_sha256=imported.processed_sha256,
            processing_version=imported.processing_version,
            manifest_snapshot=imported.manifest_snapshot,
            source_row_count=imported.source_row_count,
            response_row_count=imported.response_row_count,
        )
    )
    with pytest.raises(IntegrityError):
        postgres_session.flush()
    postgres_session.rollback()

    postgres_session.add(
        StudentResponse(
            study_session_id=response.study_session_id,
            question_id=response.question_id,
            is_correct=response.is_correct,
            response_time_ms=response.response_time_ms,
            responded_at=response.responded_at,
            is_synthetic=response.is_synthetic,
            dataset_import_id=result.dataset_import_id,
            source_row_number=1,
        )
    )
    with pytest.raises(IntegrityError):
        postgres_session.flush()
    postgres_session.rollback()

    response = postgres_session.scalar(
        select(StudentResponse).where(StudentResponse.dataset_import_id == result.dataset_import_id)
    )
    assert response is not None
    postgres_session.add(
        StudentResponse(
            study_session_id=response.study_session_id,
            question_id=response.question_id,
            is_correct=response.is_correct,
            response_time_ms=response.response_time_ms,
            responded_at=response.responded_at,
            is_synthetic=response.is_synthetic,
        )
    )
    postgres_session.commit()

    legacy = postgres_session.scalar(
        select(StudentResponse).where(StudentResponse.dataset_import_id.is_(None))
    )
    assert legacy is not None
    assert legacy.dataset_import_id is None
    assert legacy.source_row_number is None

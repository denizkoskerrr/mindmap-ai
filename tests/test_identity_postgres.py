"""PostgreSQL integration tests for identity persistence and advisory locking."""

import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.data.importers.identity import (
    IdentityRequest,
    _dataset_advisory_lock_key,
    resolve_external_identities,
)
from app.db.base import Base
from app.models import Dataset, ExternalIdentity

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


def _is_test_database(database_url: str | None) -> bool:
    """Require a plainly test-scoped database before creating a temporary schema."""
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
    """Create and reliably remove one temporary PostgreSQL schema."""
    assert TEST_DATABASE_URL is not None
    engine = create_engine(TEST_DATABASE_URL)
    schema_name = f"identity_test_{uuid4().hex}"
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


def create_dataset(session: Session, dataset_key: str) -> UUID:
    """Commit one dataset so worker sessions can resolve identities against it."""
    dataset = Dataset(
        dataset_key=dataset_key,
        name="Identity integration fixture",
        source="Generated in test",
        license="Not applicable",
        source_version="1.0.0",
        is_synthetic=True,
    )
    session.add(dataset)
    session.commit()
    return dataset.id


def resolve_and_commit(
    bind,
    dataset_id: UUID,
    requests: list[IdentityRequest],
    barrier: Barrier | None = None,
) -> dict[tuple[str, str], UUID]:
    """Resolve in an independent transaction and expose any database exception."""
    with Session(bind) as session:
        if barrier is not None:
            barrier.wait(timeout=10)
        result = resolve_external_identities(session, dataset_id, requests)
        session.commit()
        return result


def count_dataset_mappings(session: Session, dataset_id: UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(ExternalIdentity)
            .where(ExternalIdentity.dataset_id == dataset_id)
        )
        or 0
    )


def wait_until_advisory_lock_is_blocked(
    bind,
    backend_pid: int,
    dataset_id: UUID,
    timeout_seconds: float = 10,
) -> bool:
    """Wait for PostgreSQL to report this backend blocked on the dataset lock."""
    unsigned_key = _dataset_advisory_lock_key(dataset_id) & ((1 << 64) - 1)
    class_id = unsigned_key >> 32
    object_id = unsigned_key & 0xFFFFFFFF
    statement = text(
        "SELECT EXISTS ("
        "SELECT 1 FROM pg_locks "
        "WHERE locktype = 'advisory' AND pid = :pid AND NOT granted "
        "AND classid = CAST(:class_id AS oid) "
        "AND objid = CAST(:object_id AS oid) AND objsubid = 1"
        ")"
    )
    deadline = monotonic() + timeout_seconds
    with bind.connect() as connection:
        while monotonic() < deadline:
            is_waiting = connection.scalar(
                statement,
                {"pid": backend_pid, "class_id": class_id, "object_id": object_id},
            )
            if is_waiting:
                return True
            sleep(0.01)
    return False


def test_caller_flush_and_commit_persist_identity_mapping(postgres_session: Session) -> None:
    """Resolution itself stages only; explicit caller flush and commit persist the row."""
    dataset_id = create_dataset(postgres_session, "identity-persist-v1")
    request = IdentityRequest("question", "question-persist-001")
    resolved = resolve_external_identities(postgres_session, dataset_id, [request])
    pending = next(row for row in postgres_session.new if isinstance(row, ExternalIdentity))

    with Session(postgres_session.get_bind()) as observer:
        assert count_dataset_mappings(observer, dataset_id) == 0

    postgres_session.flush()
    assert pending in postgres_session
    postgres_session.commit()

    with Session(postgres_session.get_bind()) as observer:
        stored = observer.scalar(
            select(ExternalIdentity).where(
                ExternalIdentity.dataset_id == dataset_id,
                ExternalIdentity.entity_type == "question",
                ExternalIdentity.external_id == "question-persist-001",
            )
        )
        assert stored is not None
        assert stored.internal_id == resolved[("question", "question-persist-001")]


def test_repeated_resolution_persists_only_one_mapping(postgres_session: Session) -> None:
    """Repeated calls before and after persistence reuse one database mapping."""
    dataset_id = create_dataset(postgres_session, "identity-repeat-v1")
    requests = [IdentityRequest("topic", "topic-repeat-001")]
    first = resolve_external_identities(postgres_session, dataset_id, requests)
    second = resolve_external_identities(postgres_session, dataset_id, requests)
    assert first == second
    postgres_session.commit()

    after_commit = resolve_external_identities(postgres_session, dataset_id, requests)
    postgres_session.commit()

    assert after_commit == first
    assert count_dataset_mappings(postgres_session, dataset_id) == 1


def test_concurrent_resolution_of_same_identity_creates_one_mapping(
    postgres_session: Session,
) -> None:
    """A second transaction waits on the held advisory lock and reuses its mapping."""
    dataset_id = create_dataset(postgres_session, "identity-concurrent-same-v1")
    requests = [IdentityRequest("student", "student-concurrent-001")]
    bind = postgres_session.get_bind()
    first_session = Session(bind)
    executor = ThreadPoolExecutor(max_workers=1)
    backend_pids: Queue[int] = Queue()

    def resolve_second_transaction() -> dict[tuple[str, str], UUID]:
        with Session(bind) as session:
            backend_pids.put(session.scalar(select(func.pg_backend_pid())))
            result = resolve_external_identities(session, dataset_id, requests)
            session.commit()
            return result

    try:
        first_result = resolve_external_identities(first_session, dataset_id, requests)
        future = executor.submit(resolve_second_transaction)
        second_backend_pid = backend_pids.get(timeout=10)
        assert wait_until_advisory_lock_is_blocked(bind, second_backend_pid, dataset_id)
        assert not future.done()
        first_session.commit()
        second_result = future.result(timeout=30)
    finally:
        if first_session.in_transaction():
            first_session.rollback()
        first_session.close()
        executor.shutdown(wait=True)

    assert first_result == second_result
    assert count_dataset_mappings(postgres_session, dataset_id) == 1


def test_concurrent_different_identities_in_one_dataset_both_persist(
    postgres_session: Session,
) -> None:
    """Dataset-scoped locking safely serializes distinct external identity keys."""
    dataset_id = create_dataset(postgres_session, "identity-concurrent-different-v1")
    barrier = Barrier(2)
    bind = postgres_session.get_bind()
    requests = [
        [IdentityRequest("question", "question-concurrent-a")],
        [IdentityRequest("question", "question-concurrent-b")],
    ]

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(resolve_and_commit, bind, dataset_id, batch, barrier)
            for batch in requests
        ]
        results = [future.result(timeout=30) for future in futures]

    assert results[0] != results[1]
    assert count_dataset_mappings(postgres_session, dataset_id) == 2


def test_independent_datasets_do_not_share_advisory_lock(postgres_session: Session) -> None:
    """A held transaction for one dataset does not block another dataset's resolution."""
    first_dataset = create_dataset(postgres_session, "identity-independent-a-v1")
    second_dataset = create_dataset(postgres_session, "identity-independent-b-v1")
    bind = postgres_session.get_bind()
    held_session = Session(bind)
    first_request = [IdentityRequest("question", "question-held")]

    try:
        resolve_external_identities(held_session, first_dataset, first_request)
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(
            resolve_and_commit,
            bind,
            second_dataset,
            [IdentityRequest("question", "question-independent")],
        )
        try:
            second_result = future.result(timeout=10)
        finally:
            held_session.rollback()
            executor.shutdown(wait=True)
        assert second_result
    finally:
        held_session.close()

    assert count_dataset_mappings(postgres_session, first_dataset) == 0
    assert count_dataset_mappings(postgres_session, second_dataset) == 1


def test_rollback_remains_controlled_by_caller(postgres_session: Session) -> None:
    """Caller rollback discards staged mappings and a later transaction can retry."""
    dataset_id = create_dataset(postgres_session, "identity-rollback-v1")
    requests = [IdentityRequest("session", "session-rollback-001")]

    first = resolve_external_identities(postgres_session, dataset_id, requests)
    postgres_session.rollback()
    assert count_dataset_mappings(postgres_session, dataset_id) == 0

    retried = resolve_external_identities(postgres_session, dataset_id, requests)
    postgres_session.commit()

    assert retried == first
    assert count_dataset_mappings(postgres_session, dataset_id) == 1

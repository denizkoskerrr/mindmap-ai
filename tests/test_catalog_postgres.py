"""PostgreSQL catalog-resolution integration tests in a disposable schema."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4, uuid5

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.uuid_namespace import PROJECT_UUID_NAMESPACE
from app.data.importers.catalog import build_synthetic_catalog, resolve_catalog
from app.db.base import Base
from app.models import Question, Subject, Topic, question_topics

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


def _uses_disposable_test_database(database_url: str | None) -> bool:
    """Only opt in when the explicitly configured database name is test-scoped."""
    if not database_url:
        return False
    database_name = make_url(database_url).database
    if database_name is None:
        return False
    normalized_name = database_name.lower()
    return normalized_name == "test" or normalized_name.endswith(("_test", "-test"))


pytestmark = pytest.mark.skipif(
    not _uses_disposable_test_database(TEST_DATABASE_URL),
    reason="Set TEST_DATABASE_URL to a disposable PostgreSQL database ending in _test.",
)


@pytest.fixture
def postgres_session():
    """Create and clean one isolated schema inside the disposable test database."""
    assert TEST_DATABASE_URL is not None
    engine = create_engine(TEST_DATABASE_URL)
    schema_name = f"catalog_test_{uuid4().hex}"
    isolated_engine = engine.execution_options(schema_translate_map={None: schema_name})
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
    try:
        Base.metadata.create_all(isolated_engine)
        with Session(isolated_engine) as session:
            yield session
    finally:
        try:
            Base.metadata.drop_all(isolated_engine)
        finally:
            try:
                with engine.begin() as connection:
                    connection.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
            finally:
                isolated_engine.dispose()
                engine.dispose()


def _uuid_mapping(spec) -> dict[tuple[str, str], UUID]:
    """Supply stable subject, topic, and question UUIDs to the catalog service."""
    identifiers = [("subject", spec.subject.external_id)]
    identifiers.extend(("topic", topic.external_id) for topic in spec.topics)
    identifiers.extend(("question", question.external_id) for question in spec.questions)
    return {
        (kind, external_id): uuid5(
            PROJECT_UUID_NAMESPACE,
            f"mindmap-ai:{spec.dataset_key}:{kind}:{external_id}",
        )
        for kind, external_id in identifiers
    }


def test_postgres_catalog_resolution_is_repeatable_and_persists_exact_links(
    postgres_session: Session,
) -> None:
    """PostgreSQL stores the full catalog and exact associations on repeated calls."""
    spec = build_synthetic_catalog()
    mapping = _uuid_mapping(spec)
    first = resolve_catalog(postgres_session, spec, mapping)
    postgres_session.commit()

    second = resolve_catalog(postgres_session, spec, mapping)
    postgres_session.flush()

    assert first.subject_id == second.subject_id
    assert first.topic_ids == second.topic_ids
    assert first.question_ids == second.question_ids
    assert postgres_session.scalar(select(func.count()).select_from(Subject)) == 1
    assert postgres_session.scalar(select(func.count()).select_from(Topic)) == 8
    assert postgres_session.scalar(select(func.count()).select_from(Question)) == 40
    assert postgres_session.scalar(select(func.count()).select_from(question_topics)) == 40
    assert all(
        len(postgres_session.get(Question, question_id).topics) == 1
        for question_id in first.question_ids.values()
    )


def test_concurrent_postgres_resolutions_are_serialized(postgres_session: Session) -> None:
    """Concurrent imports wait on the dataset lock and reuse the same catalog rows."""
    spec = build_synthetic_catalog()
    mapping = _uuid_mapping(spec)
    start_together = Barrier(2)
    bind = postgres_session.get_bind()

    def resolve_in_own_transaction():
        with Session(bind) as session:
            start_together.wait(timeout=10)
            resolution = resolve_catalog(session, spec, mapping)
            session.commit()
            return resolution

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(resolve_in_own_transaction) for _ in range(2)]
        resolutions = [future.result(timeout=30) for future in futures]

    assert resolutions[0].subject_id == resolutions[1].subject_id
    assert resolutions[0].topic_ids == resolutions[1].topic_ids
    assert resolutions[0].question_ids == resolutions[1].question_ids
    assert postgres_session.scalar(select(func.count()).select_from(Subject)) == 1
    assert postgres_session.scalar(select(func.count()).select_from(Topic)) == 8
    assert postgres_session.scalar(select(func.count()).select_from(Question)) == 40
    assert postgres_session.scalar(select(func.count()).select_from(question_topics)) == 40

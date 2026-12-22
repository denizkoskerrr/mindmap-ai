"""Unit tests for deterministic dataset-scoped identity resolution."""

import json
from base64 import urlsafe_b64encode
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.uuid_namespace import PROJECT_UUID_NAMESPACE
from app.data.importers.identity import (
    IdentityConflictError,
    IdentityDatasetNotFoundError,
    IdentityRequest,
    IdentityValidationError,
    deterministic_internal_id,
    resolve_external_identities,
)
from app.data.importers.persistence import _session_identity_external_id
from app.db.base import Base
from app.models import Dataset, ExternalIdentity, User


@pytest.fixture
def db_session() -> Session:
    """Create an isolated SQLite schema for service behavior tests."""
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def make_dataset(session: Session, dataset_key: str = "identity-fixture-v1") -> Dataset:
    """Persist a minimal dataset row used as the UUID identity scope."""
    dataset = Dataset(
        dataset_key=dataset_key,
        name="Identity fixture",
        source="Generated in test",
        license="Not applicable",
        source_version="1.0.0",
        is_synthetic=True,
    )
    session.add(dataset)
    session.flush()
    return dataset


def request(entity_type: str, external_id: str) -> IdentityRequest:
    """Build one explicit external identity request."""
    return IdentityRequest(entity_type=entity_type, external_id=external_id)


def test_uuidv5_uses_pinned_namespace_and_versioned_name_strategy() -> None:
    """V2 keeps the namespace and intentionally changes the legacy UUID result."""
    actual = deterministic_internal_id(
        "synthetic-student-interactions",
        "question",
        "question-001-001",
    )

    assert PROJECT_UUID_NAMESPACE == UUID("45b6904e-cf4d-58d2-94d3-2ed1c6bd61fb")
    assert actual == UUID("17fee90e-76a8-546f-85b3-d59591157972")
    assert actual != UUID("817a19b7-5e86-507a-9439-6820b3bfd28d")


def test_versioned_uuid_name_encoding_avoids_colon_boundary_collisions() -> None:
    """Different dataset/external-ID field boundaries produce different UUIDs."""
    first = deterministic_internal_id("ds", "topic", "a:topic:b")
    second = deterministic_internal_id("ds:topic:a", "topic", "b")

    assert first != second


def test_uuid_name_encoding_preserves_exact_unicode_values() -> None:
    """Unicode strings are encoded exactly without canonical normalization."""
    composed = deterministic_internal_id("dataset-東京-🚀", "topic", "café")
    decomposed = deterministic_internal_id("dataset-東京-🚀", "topic", "cafe\u0301")

    assert composed != decomposed
    assert deterministic_internal_id("dataset-東京-🚀", "topic", "café") == composed


@pytest.mark.parametrize(
    ("dataset_key", "entity_type", "external_id"),
    [
        ("dataset-b", "question", "question-001"),
        ("dataset-a", "topic", "question-001"),
        ("dataset-a", "question", "question-002"),
    ],
)
def test_identity_scope_changes_uuid(
    dataset_key: str,
    entity_type: str,
    external_id: str,
) -> None:
    """Dataset, entity type, and exact external ID each contribute to UUID scope."""
    baseline = deterministic_internal_id("dataset-a", "question", "question-001")

    assert deterministic_internal_id(dataset_key, entity_type, external_id) != baseline


def test_resolve_many_deduplicates_requests_and_preserves_exact_ids(db_session: Session) -> None:
    """Multiple entity types resolve together while whitespace around IDs is preserved."""
    dataset = make_dataset(db_session)
    identities = [
        request("subject", " subject-001 "),
        request("topic", "topic-001"),
        request("question", "question-001"),
        request("student", "student-001"),
        request("session", "session-001"),
        request("question", "question-001"),
    ]

    resolved = resolve_external_identities(db_session, dataset.id, identities)

    assert len(resolved) == 5
    assert ("subject", " subject-001 ") in resolved
    assert resolved[("question", "question-001")] == deterministic_internal_id(
        dataset.dataset_key, "question", "question-001"
    )
    assert len([row for row in db_session.new if isinstance(row, ExternalIdentity)]) == 5


def test_raw_session_id_with_composite_prefix_remains_exact_and_valid(
    db_session: Session,
) -> None:
    dataset = make_dataset(db_session)
    raw_session_id = "session-v1:meeting:one"

    resolved = resolve_external_identities(
        db_session, dataset.id, [request("session", raw_session_id)]
    )

    assert resolved[("session", raw_session_id)] == deterministic_internal_id(
        dataset.dataset_key, "session", raw_session_id
    )
    pending = [row for row in db_session.new if isinstance(row, ExternalIdentity)]
    assert len(pending) == 1
    assert pending[0].external_id == raw_session_id


def test_exactly_120_character_prefixed_session_id_remains_raw() -> None:
    """The legacy boundary is inclusive and never parses a short raw ID."""
    raw_session_id = "session-v1:meeting:one" + "x" * (120 - len("session-v1:meeting:one"))

    assert len(raw_session_id) == 120
    assert deterministic_internal_id("identity-fixture-v1", "session", raw_session_id)


def test_exactly_121_character_prefixed_non_token_is_rejected() -> None:
    """IDs beyond the legacy limit must be valid composite tokens to use the extended limit."""
    raw_session_id = "session-v1:meeting:one" + "x" * (121 - len("session-v1:meeting:one"))

    assert len(raw_session_id) == 121
    with pytest.raises(IdentityValidationError, match="URL-safe Base64"):
        deterministic_internal_id("identity-fixture-v1", "session", raw_session_id)


def test_exactly_121_character_generated_composite_token_is_valid() -> None:
    """The extended format is accepted immediately above the legacy boundary."""
    token = _session_identity_external_id("s", "x" * 41)

    assert len(token) == 121
    assert deterministic_internal_id("identity-fixture-v1", "session", token)


def test_maximum_input_composite_session_token_passes_identity_validation(
    db_session: Session,
) -> None:
    dataset = make_dataset(db_session)
    token = _session_identity_external_id("\x00" * 80, "\x00" * 100)

    resolved = resolve_external_identities(db_session, dataset.id, [request("session", token)])

    assert len(token) == 1505
    assert resolved[("session", token)] == deterministic_internal_id(
        dataset.dataset_key, "session", token
    )


def test_valid_generated_composite_token_with_unicode_and_nul_components_is_accepted(
    db_session: Session,
) -> None:
    """Only the encoded token is stored; exact component text is safely represented."""
    dataset = make_dataset(db_session)
    token = _session_identity_external_id("learner:青\x00" * 20, "session:one\x00" * 20)

    resolved = resolve_external_identities(db_session, dataset.id, [request("session", token)])

    assert len(token) > 120
    assert resolved[("session", token)] == deterministic_internal_id(
        dataset.dataset_key, "session", token
    )


@pytest.mark.parametrize(
    "token",
    [
        "session-v1:" + "!" * 120,
        "session-v1:" + "A" * 121,
        "session-v1:" + "meeting:one" + "x" * 110,
        _session_identity_external_id("student-001", "session-001" + "x" * 100)[:-1],
        "session-v1:" + urlsafe_b64encode(b"\xff" + b" " * 120).decode("ascii").rstrip("="),
        "session-v1:" + urlsafe_b64encode(b"not JSON " + b" " * 120).decode("ascii").rstrip("="),
        "session-v1:"
        + urlsafe_b64encode(
            json.dumps(
                ["wrong-version", "student-001", "session-001" + "x" * 100],
                separators=(",", ":"),
            ).encode()
        )
        .decode("ascii")
        .rstrip("="),
        "session-v1:"
        + urlsafe_b64encode(
            json.dumps(
                ["mindmap-ai-session-identity-v1", "student-001" + "x" * 100],
                separators=(",", ":"),
            ).encode()
        )
        .decode("ascii")
        .rstrip("="),
    ],
)
def test_malformed_extended_composite_tokens_are_rejected(token: str) -> None:
    """Extended IDs must be canonical tokens with the exact versioned tuple payload."""
    assert len(token) > 120

    with pytest.raises(IdentityValidationError):
        deterministic_internal_id("identity-fixture-v1", "session", token)


def test_noncanonical_base64_padding_bits_are_rejected() -> None:
    """Alternate Base64 spellings cannot create a second identity for one payload."""
    token = _session_identity_external_id("student-001", "session-001" + "x" * 100)
    encoded = token.removeprefix("session-v1:")
    for suffix in ("a", "ab", "abc"):
        candidate = _session_identity_external_id("student-001" + suffix, "session-001" + "x" * 100)
        candidate_encoded = candidate.removeprefix("session-v1:")
        if len(candidate_encoded) % 4 in {2, 3}:
            encoded = candidate_encoded
            break
    assert len(encoded) % 4 in {2, 3}
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    last_index = alphabet.index(encoded[-1])
    noncanonical = encoded[:-1] + alphabet[last_index + 1]

    assert len(token) > 120
    with pytest.raises(IdentityValidationError, match="canonical Base64"):
        deterministic_internal_id("identity-fixture-v1", "session", f"session-v1:{noncanonical}")


def test_noncanonical_json_composite_payload_is_rejected() -> None:
    """Whitespace or alternative JSON spellings are outside the encoder's exact format."""
    payload = json.dumps(
        ["mindmap-ai-session-identity-v1", "student-001", "session-001" + "x" * 100]
    ).encode("utf-8")
    token = "session-v1:" + urlsafe_b64encode(payload).decode("ascii").rstrip("=")

    with pytest.raises(IdentityValidationError, match="canonical JSON"):
        deterministic_internal_id("identity-fixture-v1", "session", token)


@pytest.mark.parametrize("entity_type", ["subject", "topic", "question", "student", "session"])
def test_raw_external_ids_with_nul_are_rejected(db_session: Session, entity_type: str) -> None:
    """Raw database-bound IDs cannot contain PostgreSQL's unsupported NUL character."""
    dataset = make_dataset(db_session)

    with pytest.raises(IdentityValidationError, match="NUL"):
        resolve_external_identities(db_session, dataset.id, [request(entity_type, "id\x00tail")])

    assert not [row for row in db_session.new if isinstance(row, ExternalIdentity)]


def test_composite_session_identity_isolated_by_dataset_key(db_session: Session) -> None:
    first_dataset = make_dataset(db_session, "session-scope-a-v1")
    second_dataset = make_dataset(db_session, "session-scope-b-v1")
    token = _session_identity_external_id("student-001", "shared-session")

    first = resolve_external_identities(db_session, first_dataset.id, [request("session", token)])
    second = resolve_external_identities(db_session, second_dataset.id, [request("session", token)])

    assert first[("session", token)] != second[("session", token)]


def test_repeated_resolution_reuses_pending_and_persisted_mappings(db_session: Session) -> None:
    """Repeated service calls return the same UUID and stage only one mapping."""
    dataset = make_dataset(db_session)
    identity = request("question", "question-001-001")

    first = resolve_external_identities(db_session, dataset.id, [identity])
    second = resolve_external_identities(db_session, dataset.id, [identity])
    assert first == second
    assert len([row for row in db_session.new if isinstance(row, ExternalIdentity)]) == 1

    db_session.flush()
    third = resolve_external_identities(db_session, dataset.id, [identity])
    assert third == first
    assert db_session.scalar(select(func.count()).select_from(ExternalIdentity)) == 1
    assert not [row for row in db_session.new if isinstance(row, ExternalIdentity)]


def test_pending_mapping_assigned_by_dataset_relationship_is_reused(db_session: Session) -> None:
    """An unset FK is resolved from the assigned dataset relationship without flushing."""
    dataset = make_dataset(db_session)
    external_id = "question-related-pending-001"
    expected_id = deterministic_internal_id(dataset.dataset_key, "question", external_id)
    pending = ExternalIdentity(
        dataset=dataset,
        entity_type="question",
        external_id=external_id,
        internal_id=expected_id,
    )
    db_session.add(pending)
    assert pending.dataset_id is None

    first = resolve_external_identities(db_session, dataset.id, [request("question", external_id)])
    second = resolve_external_identities(db_session, dataset.id, [request("question", external_id)])

    assert first == second == {("question", external_id): expected_id}
    assert len([row for row in db_session.new if isinstance(row, ExternalIdentity)]) == 1
    db_session.flush()
    assert db_session.scalar(select(func.count()).select_from(ExternalIdentity)) == 1


def test_pending_relationship_mapping_with_wrong_uuid_is_rejected(db_session: Session) -> None:
    """Relationship-based pending mappings still receive deterministic UUID checks."""
    dataset = make_dataset(db_session)
    external_id = "question-related-conflict-001"
    db_session.add(
        ExternalIdentity(
            dataset=dataset,
            entity_type="question",
            external_id=external_id,
            internal_id=uuid4(),
        )
    )

    with pytest.raises(IdentityConflictError, match="Pending UUID.*conflicts"):
        resolve_external_identities(db_session, dataset.id, [request("question", external_id)])


@pytest.mark.parametrize("external_id", ["", "   ", "\t\n"])
def test_empty_or_whitespace_external_ids_are_rejected(
    db_session: Session,
    external_id: str,
) -> None:
    """Blank IDs are rejected while valid IDs are never trimmed."""
    dataset = make_dataset(db_session)

    with pytest.raises(IdentityValidationError, match="external_id"):
        resolve_external_identities(db_session, dataset.id, [request("question", external_id)])

    assert not [row for row in db_session.new if isinstance(row, ExternalIdentity)]


def test_unsupported_entity_type_is_rejected(db_session: Session) -> None:
    """Entity types match the model and migration check constraint exactly."""
    dataset = make_dataset(db_session)

    with pytest.raises(IdentityValidationError, match="Unsupported entity_type"):
        resolve_external_identities(db_session, dataset.id, [request("answer", "answer-001")])


def test_unknown_dataset_is_rejected_without_staging_mappings(db_session: Session) -> None:
    """The identity service requires a persisted dataset row."""
    with pytest.raises(IdentityDatasetNotFoundError, match="does not exist"):
        resolve_external_identities(db_session, uuid4(), [request("question", "q-001")])
    assert not [row for row in db_session.new if isinstance(row, ExternalIdentity)]


def test_existing_external_mapping_with_wrong_uuid_is_rejected(db_session: Session) -> None:
    """A stored mapping is never overwritten when it differs from deterministic UUIDv5."""
    dataset = make_dataset(db_session)
    stored_id = uuid4()
    db_session.add(
        ExternalIdentity(
            dataset_id=dataset.id,
            entity_type="question",
            external_id="question-001",
            internal_id=stored_id,
        )
    )
    db_session.flush()

    with pytest.raises(IdentityConflictError, match="Stored UUID.*conflicts"):
        resolve_external_identities(
            db_session,
            dataset.id,
            [request("question", "question-001")],
        )

    assert db_session.get(ExternalIdentity, db_session.scalar(select(ExternalIdentity.id)))
    assert db_session.scalar(select(ExternalIdentity.internal_id)) == stored_id


def test_existing_internal_uuid_for_another_external_id_is_rejected(db_session: Session) -> None:
    """A deterministic UUID already assigned to another scoped ID is a conflict."""
    dataset = make_dataset(db_session)
    expected_id = deterministic_internal_id(dataset.dataset_key, "topic", "topic-001")
    db_session.add(
        ExternalIdentity(
            dataset_id=dataset.id,
            entity_type="topic",
            external_id="different-topic",
            internal_id=expected_id,
        )
    )
    db_session.flush()

    with pytest.raises(IdentityConflictError, match="already mapped to external ID"):
        resolve_external_identities(db_session, dataset.id, [request("topic", "topic-001")])


def test_service_never_flushes_commits_or_rolls_back(db_session: Session) -> None:
    """Service calls stage mappings and leave transaction-control methods to the caller."""
    dataset = make_dataset(db_session)
    calls = {"flush": 0, "commit": 0, "rollback": 0}
    event.listen(
        db_session, "after_flush", lambda _session, _context: calls.__setitem__("flush", 1)
    )
    event.listen(db_session, "after_commit", lambda _session: calls.__setitem__("commit", 1))
    event.listen(db_session, "after_rollback", lambda _session: calls.__setitem__("rollback", 1))

    resolved = resolve_external_identities(
        db_session, dataset.id, [request("question", "question-001")]
    )

    assert resolved
    assert calls == {"flush": 0, "commit": 0, "rollback": 0}
    assert db_session.in_transaction()
    assert len([row for row in db_session.new if isinstance(row, ExternalIdentity)]) == 1


def test_preflight_does_not_autoflush_unrelated_pending_changes(db_session: Session) -> None:
    """A pending unrelated invalid object remains caller-owned through identity resolution."""
    dataset = make_dataset(db_session)
    unrelated = User(display_name=None, is_synthetic=True)  # type: ignore[arg-type]
    db_session.add(unrelated)

    resolve_external_identities(db_session, dataset.id, [request("question", "question-001")])

    assert unrelated in db_session.new
    assert any(isinstance(row, ExternalIdentity) for row in db_session.new)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
    assert not db_session.in_transaction()

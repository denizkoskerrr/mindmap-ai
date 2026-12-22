"""Persist validated interaction CSV records using caller-owned transactions."""

from __future__ import annotations

import hashlib
import json
from base64 import urlsafe_b64encode
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import event, func, insert, inspect, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.session import SessionTransaction

from app.data.importers.catalog import (
    CatalogConflictError,
    CatalogSpec,
    CatalogValidationError,
    build_synthetic_catalog,
    resolve_catalog,
    validate_catalog_records,
)
from app.data.importers.identity import (
    COMPOSITE_SESSION_ID_PREFIX,
    COMPOSITE_SESSION_ID_VERSION_MARKER,
    IdentityConflictError,
    IdentityDatasetNotFoundError,
    IdentityRequest,
    IdentityValidationError,
    resolve_external_identities,
)
from app.data.ingest import DatasetValidationError, validate_interaction_csv_bytes
from app.data.schemas import DatasetProvenance, InteractionRecord
from app.models import Dataset, DatasetImport, StudentResponse, StudySession, User

ImportStatus = Literal["prepared", "already_imported"]
_SESSION_PREPARED_IMPORTS_KEY = "mindmap_ai.persistence.prepared_imports"
_POSTGRES_INTEGER_MAX = 2_147_483_647


@dataclass(frozen=True, slots=True)
class PersistenceResult:
    """Summary of work staged in the caller transaction or an existing import.

    ``prepared`` means records are staged in the caller's SQLAlchemy session;
    it does not mean the transaction has committed. ``already_imported`` means
    a matching DatasetImport was visible but was not prepared by this service
    earlier in the current SQLAlchemy transaction.
    """

    status: ImportStatus
    dataset_id: UUID
    dataset_import_id: UUID
    source_sha256: str
    processed_sha256: str
    processing_version: str
    source_row_count: int
    responses_staged: int
    sessions_created: int
    catalog_entities_resolved: int


class PersistenceError(ValueError):
    """Base error for processed interaction persistence."""


class PersistenceValidationError(PersistenceError):
    """The manifest, dataset metadata, or processed CSV is invalid."""


class PersistenceConflictError(PersistenceError):
    """Persisted or caller-pending data conflicts with this import."""


class PersistenceConstraintError(PersistenceConflictError):
    """The service's Dataset INSERT violated a database constraint."""


class ImportConflictError(PersistenceConflictError):
    """An idempotency key exists with different source or manifest metadata."""


class ImportAlreadyPendingError(PersistenceConflictError):
    """A matching import is already staged in the caller's transaction."""


class IdentityPersistenceError(PersistenceConflictError):
    """Identity resolution found a conflicting or invalid external mapping."""


class CatalogPersistenceError(PersistenceConflictError):
    """Catalog metadata or relationships conflict with the CSV specification."""


class SessionOwnershipError(PersistenceConflictError):
    """A session identity is assigned to more than one learner."""


class MetadataInconsistencyError(PersistenceConflictError):
    """Stored or incoming entity metadata conflicts with dataset provenance."""


@dataclass(frozen=True, slots=True)
class _DatasetRef:
    id: UUID
    dataset_key: str


@dataclass(frozen=True, slots=True)
class _StudySessionState:
    user_id: UUID
    started_at: datetime
    ended_at: datetime | None
    is_synthetic: bool
    pending: StudySession | None = None


@dataclass(frozen=True, slots=True)
class _UserState:
    is_synthetic: bool
    pending: User | None = None


@dataclass(frozen=True, slots=True)
class _DatasetImportSnapshot:
    id: UUID
    source_sha256: str
    processed_sha256: str
    processing_version: str
    manifest_snapshot: Mapping[str, object]
    source_row_count: int
    response_row_count: int


@event.listens_for(Session, "after_transaction_end")
def _clear_prepared_imports_after_transaction_end(
    session: Session, transaction: SessionTransaction
) -> None:
    """Release entries scoped to a transaction that has just ended."""
    prepared_imports = session.info.get(_SESSION_PREPARED_IMPORTS_KEY)
    if not prepared_imports:
        return
    for import_key, registered_transaction in tuple(prepared_imports.items()):
        if _transaction_is_within(registered_transaction, transaction):
            prepared_imports.pop(import_key, None)
    if not prepared_imports:
        session.info.pop(_SESSION_PREPARED_IMPORTS_KEY, None)


@event.listens_for(Session, "after_commit")
def _promote_prepared_imports_after_nested_commit(session: Session) -> None:
    """Promote successful savepoint work to its still-active parent transaction."""
    nested_transaction = session.get_nested_transaction()
    if nested_transaction is None or nested_transaction.parent is None:
        return
    prepared_imports = session.info.get(_SESSION_PREPARED_IMPORTS_KEY)
    if not prepared_imports:
        return
    parent_transaction = nested_transaction.parent
    for import_key, registered_transaction in tuple(prepared_imports.items()):
        if _transaction_is_within(registered_transaction, nested_transaction):
            prepared_imports[import_key] = parent_transaction


def _transaction_is_within(transaction: SessionTransaction, ancestor: SessionTransaction) -> bool:
    """Return whether a transaction is the given transaction or its descendant."""
    current: SessionTransaction | None = transaction
    while current is not None:
        if current is ancestor:
            return True
        current = current.parent
    return False


def _current_transaction_scope(session: Session) -> SessionTransaction | None:
    """Return the innermost active savepoint, or the caller's root transaction."""
    return session.get_nested_transaction() or session.get_transaction()


def persist_processed_csv(
    session: Session,
    processed_csv_path: Path,
    manifest_path: Path,
    *,
    catalog_spec: CatalogSpec | None = None,
) -> PersistenceResult:
    """Validate and stage one processed CSV import in ``session``.

    This function never commits or rolls back. It also does not flush responses,
    sessions, identities, or catalog records. The first import result has status
    ``prepared`` and remains provisional until the caller commits. The caller
    must roll back after any exception once the service may have staged data;
    this includes failures raised by the Dataset INSERT or by the caller's later
    flush/commit.

    Dataset metadata is resolved from the manifest's exact
    ``dataset_name:version`` key. A missing Dataset row is inserted with a
    Core INSERT in the caller's transaction because the existing Identity
    Service requires the Dataset to be queryable. This does not flush unrelated
    pending caller objects. A matching Dataset object already pending in the
    caller session is rejected; the caller must persist or roll back that row
    before retrying.

    The manifest ``sha256`` is the raw source CSV digest written by the
    ingestion pipeline. The processed digest is independently calculated from
    the supplied processed CSV and is used for import idempotency.
    """
    provenance = _read_manifest(manifest_path)
    source_sha256, processing_version, dataset_key = _validate_provenance(provenance)
    spec = catalog_spec or build_synthetic_catalog()
    if spec.dataset_key != dataset_key:
        raise PersistenceValidationError(
            f"Catalog dataset key {spec.dataset_key!r} does not match manifest key {dataset_key!r}"
        )

    try:
        processed_snapshot = processed_csv_path.read_bytes()
        processed_sha256 = hashlib.sha256(processed_snapshot).hexdigest()
        records = validate_interaction_csv_bytes(processed_snapshot)
    except DatasetValidationError as error:
        raise PersistenceValidationError(str(error)) from error
    except FileNotFoundError as error:
        raise PersistenceValidationError(
            f"Processed CSV does not exist: {processed_csv_path}"
        ) from error
    _validate_records_against_provenance(records, provenance)
    try:
        validate_catalog_records(spec, records)
    except CatalogValidationError as error:
        raise CatalogPersistenceError(str(error)) from error
    identity_requests = _identity_requests(spec, records)
    for request in identity_requests:
        if "\x00" in request.external_id:
            raise PersistenceValidationError(
                f"{request.entity_type} external ID must not contain PostgreSQL-incompatible NUL"
            )

    manifest_snapshot = provenance.model_dump(mode="json")
    manifest_snapshot["sha256"] = source_sha256
    with session.no_autoflush:
        _acquire_dataset_import_lock(session, dataset_key)
        dataset = _resolve_dataset(session, provenance, dataset_key)
        pending_imports = _find_pending_dataset_imports(
            session, dataset.id, processed_sha256, processing_version
        )
        for pending_import in pending_imports:
            _validate_existing_import(
                pending_import,
                source_sha256=source_sha256,
                manifest_snapshot=manifest_snapshot,
                row_count=len(records),
            )

        existing_import = _load_existing_import_snapshot(
            session, dataset.id, processed_sha256, processing_version
        )
        if existing_import is not None:
            _validate_existing_import(
                existing_import,
                source_sha256=source_sha256,
                manifest_snapshot=manifest_snapshot,
                row_count=len(records),
            )
            if pending_imports:
                raise ImportAlreadyPendingError(
                    "A matching DatasetImport is both persisted and caller-pending; "
                    "remove the duplicate before retrying"
                )
            prepared_in_this_transaction = _was_prepared_in_current_transaction(
                session,
                (dataset.id, processed_sha256, processing_version),
            )
            return PersistenceResult(
                status="prepared" if prepared_in_this_transaction else "already_imported",
                dataset_id=dataset.id,
                dataset_import_id=existing_import.id,
                source_sha256=source_sha256,
                processed_sha256=processed_sha256,
                processing_version=processing_version,
                source_row_count=existing_import.source_row_count,
                responses_staged=0,
                sessions_created=0,
                catalog_entities_resolved=0,
            )

        if pending_imports:
            if len(pending_imports) == 1 and _was_prepared_in_current_transaction(
                session,
                (dataset.id, processed_sha256, processing_version),
            ):
                pending_import = pending_imports[0]
                _validate_existing_import(
                    pending_import,
                    source_sha256=source_sha256,
                    manifest_snapshot=manifest_snapshot,
                    row_count=len(records),
                )
                return PersistenceResult(
                    status="prepared",
                    dataset_id=dataset.id,
                    dataset_import_id=pending_import.id,
                    source_sha256=source_sha256,
                    processed_sha256=processed_sha256,
                    processing_version=processing_version,
                    source_row_count=pending_import.source_row_count,
                    responses_staged=0,
                    sessions_created=0,
                    catalog_entities_resolved=0,
                )
            for pending_import in pending_imports:
                _validate_existing_import(
                    pending_import,
                    source_sha256=source_sha256,
                    manifest_snapshot=manifest_snapshot,
                    row_count=len(records),
                )
            raise ImportAlreadyPendingError(
                "A matching DatasetImport is already pending in this session; "
                "commit or roll back the current transaction before retrying"
            )

        try:
            identities = resolve_external_identities(session, dataset.id, identity_requests)
        except (
            IdentityConflictError,
            IdentityDatasetNotFoundError,
            IdentityValidationError,
        ) as error:
            raise IdentityPersistenceError(str(error)) from error

        catalog_uuids = {
            (entity_type, external_id): internal_id
            for (entity_type, external_id), internal_id in identities.items()
            if entity_type in {"subject", "topic", "question"}
        }
        try:
            catalog_resolution = resolve_catalog(session, spec, catalog_uuids)
        except (CatalogConflictError, CatalogValidationError) as error:
            raise CatalogPersistenceError(str(error)) from error

        user_ids = {
            student_id: identities[("student", student_id)]
            for student_id in dict.fromkeys(record.student_id for record in records)
        }
        session_keys = dict.fromkeys((record.student_id, record.session_id) for record in records)
        session_ids = {
            session_key: identities[("session", _session_identity_external_id(*session_key))]
            for session_key in session_keys
        }
        session_observations = _session_observations(records, user_ids, session_ids)
        users_by_id = _load_users(session, set(user_ids.values()))
        study_sessions_by_id = _load_study_sessions(session, set(session_ids.values()))

        _resolve_users(session, user_ids, users_by_id, provenance.is_synthetic)
        sessions_created = _resolve_study_sessions(
            session,
            session_observations,
            study_sessions_by_id,
            provenance.is_synthetic,
        )

        dataset_import = DatasetImport(
            id=uuid4(),
            dataset_id=dataset.id,
            source_sha256=source_sha256,
            processed_sha256=processed_sha256,
            processing_version=processing_version,
            manifest_snapshot=cast(dict[str, object], manifest_snapshot),
            source_row_count=len(records),
            response_row_count=len(records),
        )
        session.add(dataset_import)
        responses = [
            StudentResponse(
                study_session_id=session_ids[(record.student_id, record.session_id)],
                question_id=catalog_resolution.question_ids[record.question_id],
                is_correct=record.is_correct,
                response_time_ms=record.response_time_ms,
                responded_at=record.responded_at.astimezone(UTC),
                is_synthetic=record.is_synthetic,
                dataset_import_id=dataset_import.id,
                source_row_number=row_number,
            )
            for row_number, record in enumerate(records, start=1)
        ]
        session.add_all(responses)

        _mark_prepared_in_current_transaction(
            session,
            (dataset.id, processed_sha256, processing_version),
        )

        return PersistenceResult(
            status="prepared",
            dataset_id=dataset.id,
            dataset_import_id=dataset_import.id,
            source_sha256=source_sha256,
            processed_sha256=processed_sha256,
            processing_version=processing_version,
            source_row_count=len(records),
            responses_staged=len(responses),
            sessions_created=sessions_created,
            catalog_entities_resolved=(1 + len(spec.topics) + len(spec.questions)),
        )


def _was_prepared_in_current_transaction(
    session: Session, import_key: tuple[UUID, str, str]
) -> bool:
    """Distinguish a service-staged uncommitted import from a committed repeat."""
    current_transaction = _current_transaction_scope(session)
    if current_transaction is None:
        return False
    prepared_imports = session.info.get(_SESSION_PREPARED_IMPORTS_KEY, {})
    for stale_key, transaction in tuple(prepared_imports.items()):
        if not _transaction_is_within(current_transaction, transaction):
            prepared_imports.pop(stale_key, None)
    registered_transaction = prepared_imports.get(import_key)
    return registered_transaction is not None and _transaction_is_within(
        current_transaction, registered_transaction
    )


def _mark_prepared_in_current_transaction(
    session: Session, import_key: tuple[UUID, str, str]
) -> None:
    """Remember a staged import so a same-transaction retry is not misreported."""
    current_transaction = _current_transaction_scope(session)
    if current_transaction is None:
        raise PersistenceError("Persistence did not establish a caller transaction")
    prepared_imports = session.info.setdefault(_SESSION_PREPARED_IMPORTS_KEY, {})
    for stale_key, transaction in tuple(prepared_imports.items()):
        if not _transaction_is_within(current_transaction, transaction):
            prepared_imports.pop(stale_key, None)
    prepared_imports[import_key] = current_transaction


def _read_manifest(manifest_path: Path) -> DatasetProvenance:
    """Read the existing strict provenance schema from JSON."""
    try:
        return DatasetProvenance.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    except ValidationError as error:
        raise PersistenceValidationError(f"Invalid dataset manifest: {error}") from error
    except FileNotFoundError as error:
        raise PersistenceValidationError(f"Manifest does not exist: {manifest_path}") from error


def _validate_provenance(provenance: DatasetProvenance) -> tuple[str, str, str]:
    """Require source digest and processor metadata and derive the dataset key."""
    if provenance.sha256 is None:
        raise PersistenceValidationError("Manifest sha256 is required for source provenance")
    if provenance.processing_version is None or not provenance.processing_version.strip():
        raise PersistenceValidationError("Manifest processing_version is required")
    if len(provenance.processing_version) > 80:
        raise PersistenceValidationError("Manifest processing_version exceeds 80 characters")
    dataset_key = f"{provenance.dataset_name}:{provenance.version}"
    if len(dataset_key) > 120:
        raise PersistenceValidationError("Derived dataset key exceeds 120 characters")
    return provenance.sha256.lower(), provenance.processing_version, dataset_key


def _validate_records_against_provenance(
    records: Sequence[InteractionRecord], provenance: DatasetProvenance
) -> None:
    """Reject blank identity values, naive timestamps, and marker drift with row numbers."""
    for row_number, record in enumerate(records, start=1):
        for field_name in ("student_id", "session_id"):
            value = getattr(record, field_name)
            if not value.strip():
                raise PersistenceValidationError(
                    f"Source row {row_number} has a blank {field_name}"
                )
        for field_name in ("student_id", "topic_id", "question_id"):
            if "\x00" in getattr(record, field_name):
                raise PersistenceValidationError(
                    f"Source row {row_number} {field_name} must not contain NUL"
                )
        if record.is_synthetic != provenance.is_synthetic:
            raise MetadataInconsistencyError(
                f"Source row {row_number} is_synthetic={record.is_synthetic} conflicts with "
                f"manifest is_synthetic={provenance.is_synthetic}"
            )
        if not 0 <= record.response_time_ms <= _POSTGRES_INTEGER_MAX:
            raise PersistenceValidationError(
                f"Source row {row_number} response_time_ms must be between 0 and "
                f"{_POSTGRES_INTEGER_MAX}"
            )
        if record.responded_at.tzinfo is None or record.responded_at.utcoffset() is None:
            raise PersistenceValidationError(
                f"Source row {row_number} responded_at must include a timezone"
            )


def _acquire_dataset_import_lock(session: Session, dataset_key: str) -> None:
    """Serialize dataset creation and imports until the caller ends its transaction."""
    if session.get_bind().dialect.name != "postgresql":
        return
    session.execute(select(func.pg_advisory_xact_lock(_dataset_import_lock_key(dataset_key))))


def _dataset_import_lock_key(dataset_key: str) -> int:
    """Return a deterministic namespaced signed 64-bit lock key for one dataset."""
    lock_name = json.dumps(
        ["mindmap-ai-persistence-import-v1", dataset_key],
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("ascii")
    return int.from_bytes(hashlib.sha256(lock_name).digest()[:8], "big", signed=True)


def _resolve_dataset(
    session: Session, provenance: DatasetProvenance, dataset_key: str
) -> _DatasetRef:
    """Resolve fresh Dataset scalar values without trusting loaded ORM state."""
    pending = [
        candidate
        for candidate in session.new
        if isinstance(candidate, Dataset)
        and (
            candidate.dataset_key == dataset_key
            or dataset_key in inspect(candidate).attrs.dataset_key.history.deleted
        )
    ]
    if pending:
        raise PersistenceConflictError(
            f"Dataset {dataset_key!r} is already pending in the caller's session; "
            "flush or resolve it before persistence"
        )

    loaded_by_key = [
        candidate
        for candidate in session.identity_map.values()
        if isinstance(candidate, Dataset)
        and (
            candidate.dataset_key == dataset_key
            or dataset_key in inspect(candidate).attrs.dataset_key.history.deleted
        )
    ]
    dirty_by_key = [
        candidate
        for candidate in loaded_by_key
        if session.is_modified(candidate, include_collections=False)
    ]
    if dirty_by_key:
        raise PersistenceConflictError(
            f"Dataset {dataset_key!r} has caller-owned pending changes; "
            "flush or roll back those changes before persistence"
        )
    if any(candidate in session.deleted for candidate in loaded_by_key):
        raise PersistenceConflictError(
            f"Dataset {dataset_key!r} is marked for deletion in the caller's session"
        )

    dataset_row = session.execute(
        select(
            Dataset.id,
            Dataset.dataset_key,
            Dataset.name,
            Dataset.source,
            Dataset.license,
            Dataset.source_version,
            Dataset.is_synthetic,
        )
        .where(Dataset.dataset_key == dataset_key)
        .with_for_update()
    ).one_or_none()
    if dataset_row is not None:
        _expire_clean_loaded_dataset(session, dataset_row.id)
        _validate_dataset_metadata(dataset_key, dataset_row, provenance)
        return _DatasetRef(id=dataset_row.id, dataset_key=dataset_row.dataset_key)

    dataset_id = uuid4()
    try:
        session.execute(
            insert(Dataset.__table__).values(
                id=dataset_id,
                dataset_key=dataset_key,
                name=provenance.dataset_name,
                source=provenance.source,
                license=provenance.license,
                source_version=provenance.version,
                is_synthetic=provenance.is_synthetic,
            )
        )
    except IntegrityError as error:
        raise PersistenceConstraintError(
            f"Could not create Dataset row for {dataset_key!r}; roll back the session"
        ) from error
    created_row = session.execute(
        select(Dataset.id, Dataset.dataset_key).where(Dataset.id == dataset_id)
    ).one_or_none()
    if created_row is None:
        raise PersistenceConstraintError(
            f"Could not load newly created Dataset row for {dataset_key!r}"
        )
    return _DatasetRef(id=created_row.id, dataset_key=created_row.dataset_key)


def _expire_clean_loaded_dataset(session: Session, dataset_id: UUID) -> None:
    """Refresh a clean identity-map Dataset before Identity Service reads it."""
    for candidate in session.identity_map.values():
        if isinstance(candidate, Dataset) and candidate.id == dataset_id:
            if (
                session.is_modified(candidate, include_collections=False)
                or candidate in session.deleted
            ):
                raise PersistenceConflictError(
                    f"Dataset {dataset_id} has caller-owned pending changes; "
                    "flush or roll back those changes before persistence"
                )
            session.expire(candidate)
            return


def _validate_dataset_metadata(
    dataset_key: str, dataset: object, provenance: DatasetProvenance
) -> None:
    """Ensure the existing Dataset exactly matches the manifest provenance."""
    expected = {
        "name": provenance.dataset_name,
        "source": provenance.source,
        "license": provenance.license,
        "source_version": provenance.version,
        "is_synthetic": provenance.is_synthetic,
    }
    for field_name, expected_value in expected.items():
        actual_value = getattr(dataset, field_name)
        if actual_value != expected_value:
            raise MetadataInconsistencyError(
                f"Dataset {dataset_key!r} field {field_name} conflicts with manifest: "
                f"database={actual_value!r}, manifest={expected_value!r}"
            )


def _find_pending_dataset_imports(
    session: Session,
    dataset_id: UUID,
    processed_sha256: str,
    processing_version: str,
) -> list[DatasetImport]:
    """Find caller-pending imports by content key and FK or assigned relationship."""
    pending: list[DatasetImport] = []
    for candidate in session.new:
        if not isinstance(candidate, DatasetImport):
            continue
        if (
            candidate.processed_sha256 != processed_sha256
            or candidate.processing_version != processing_version
        ):
            continue
        if _pending_import_dataset_id(candidate, expected_dataset_id=dataset_id) == dataset_id:
            pending.append(candidate)
    return pending


def _load_existing_import_snapshot(
    session: Session,
    dataset_id: UUID,
    processed_sha256: str,
    processing_version: str,
) -> _DatasetImportSnapshot | None:
    """Load fresh import provenance under a row lock without identity-map state."""
    row = session.execute(
        select(
            DatasetImport.id,
            DatasetImport.source_sha256,
            DatasetImport.processed_sha256,
            DatasetImport.processing_version,
            DatasetImport.manifest_snapshot,
            DatasetImport.source_row_count,
            DatasetImport.response_row_count,
        )
        .where(
            DatasetImport.dataset_id == dataset_id,
            DatasetImport.processed_sha256 == processed_sha256,
            DatasetImport.processing_version == processing_version,
        )
        .with_for_update()
    ).one_or_none()
    snapshot = (
        _DatasetImportSnapshot(
            id=row.id,
            source_sha256=row.source_sha256,
            processed_sha256=row.processed_sha256,
            processing_version=row.processing_version,
            manifest_snapshot=row.manifest_snapshot,
            source_row_count=row.source_row_count,
            response_row_count=row.response_row_count,
        )
        if row is not None
        else None
    )
    _reject_dirty_matching_dataset_imports(
        session,
        dataset_id,
        processed_sha256,
        processing_version,
        persisted_id=snapshot.id if snapshot is not None else None,
    )
    return snapshot


def _reject_dirty_matching_dataset_imports(
    session: Session,
    dataset_id: UUID,
    processed_sha256: str,
    processing_version: str,
    *,
    persisted_id: UUID | None,
) -> None:
    """Reject caller edits instead of using them as preflight provenance."""
    for candidate in (*session.dirty, *session.deleted):
        if not isinstance(candidate, DatasetImport):
            continue
        persisted_match = persisted_id is not None and candidate.id == persisted_id
        key_match = (
            candidate.processed_sha256 == processed_sha256
            and candidate.processing_version == processing_version
            and _pending_import_dataset_id(candidate, expected_dataset_id=dataset_id) == dataset_id
        )
        if persisted_match or key_match:
            raise ImportConflictError(
                f"DatasetImport {candidate.id} has caller-owned pending changes; "
                "flush or roll back those changes before persistence"
            )


def _validate_existing_import(
    existing: DatasetImport | _DatasetImportSnapshot,
    *,
    source_sha256: str,
    manifest_snapshot: Mapping[str, object],
    row_count: int,
) -> None:
    """Treat a matching content key with differing provenance as a conflict."""
    if (
        existing.source_sha256 != source_sha256
        or existing.manifest_snapshot != dict(manifest_snapshot)
        or existing.source_row_count != row_count
        or existing.response_row_count != row_count
    ):
        raise ImportConflictError(
            "The processed hash and processor version already exist with different "
            "source provenance or row counts"
        )


def _identity_requests(
    spec: CatalogSpec, records: Sequence[InteractionRecord]
) -> list[IdentityRequest]:
    """Build exact catalog, student, and session identity requests in stable order."""
    requests = [IdentityRequest("subject", spec.subject.external_id)]
    requests.extend(IdentityRequest("topic", topic.external_id) for topic in spec.topics)
    requests.extend(
        IdentityRequest("question", question.external_id) for question in spec.questions
    )
    requests.extend(
        IdentityRequest("student", student_id)
        for student_id in dict.fromkeys(record.student_id for record in records)
    )
    requests.extend(
        IdentityRequest("session", _session_identity_external_id(student_id, session_id))
        for student_id, session_id in dict.fromkeys(
            (record.student_id, record.session_id) for record in records
        )
    )
    return requests


def _session_identity_external_id(student_id: str, source_session_id: str) -> str:
    """Encode the exact student/session pair as an unambiguous identity key.

    The versioned JSON array preserves field boundaries and exact Unicode
    values. URL-safe Base64 makes the encoding safe for the identity column
    and reversible without delimiter assumptions.
    """
    payload = json.dumps(
        [COMPOSITE_SESSION_ID_VERSION_MARKER, student_id, source_session_id],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    encoded = urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    identity_external_id = f"{COMPOSITE_SESSION_ID_PREFIX}{encoded}"
    if len(identity_external_id) > 1536:
        raise PersistenceValidationError("Composite session identity exceeds storage limit")
    return identity_external_id


def _pending_import_dataset_id(
    dataset_import: DatasetImport, *, expected_dataset_id: UUID | None = None
) -> UUID | None:
    """Read import scope from FK and relationship, scoped to a relevant conflict."""
    foreign_key_id = dataset_import.dataset_id
    assigned_dataset = dataset_import.__dict__.get("dataset")
    relationship_id = assigned_dataset.id if isinstance(assigned_dataset, Dataset) else None
    if (
        foreign_key_id is not None
        and relationship_id is not None
        and foreign_key_id != relationship_id
    ):
        if expected_dataset_id is not None and expected_dataset_id not in {
            foreign_key_id,
            relationship_id,
        }:
            return None
        raise ImportConflictError(
            "Pending DatasetImport has conflicting dataset_id and dataset relationship"
        )
    return foreign_key_id or relationship_id


def _session_observations(
    records: Sequence[InteractionRecord],
    user_ids: Mapping[str, UUID],
    session_ids: Mapping[tuple[str, str], UUID],
) -> dict[UUID, tuple[UUID, datetime, datetime, str]]:
    """Group rows by exact student/session pair and derive observed bounds."""
    rows_by_session: dict[tuple[str, str], list[InteractionRecord]] = defaultdict(list)
    for record in records:
        rows_by_session[(record.student_id, record.session_id)].append(record)

    observations: dict[UUID, tuple[UUID, datetime, datetime, str]] = {}
    for session_key, session_records in rows_by_session.items():
        first_record = session_records[0]
        timestamps = [record.responded_at.astimezone(UTC) for record in session_records]
        internal_session_id = session_ids[session_key]
        observations[internal_session_id] = (
            user_ids[first_record.student_id],
            min(timestamps),
            max(timestamps),
            first_record.session_id,
        )
    return observations


def _load_users(session: Session, user_ids: set[UUID]) -> dict[UUID, _UserState]:
    """Read fresh user markers and explicitly account for caller-owned objects."""
    _reject_dirty_objects(session, User, user_ids, "User")
    user_states = (
        {
            user_id: _UserState(is_synthetic=is_synthetic)
            for user_id, is_synthetic in session.execute(
                select(User.id, User.is_synthetic).where(User.id.in_(user_ids)).with_for_update()
            )
        }
        if user_ids
        else {}
    )
    for user_id in user_states:
        _expire_clean_loaded_user(session, user_id)
    for candidate in session.new:
        if isinstance(candidate, User) and candidate.id in user_ids:
            if candidate.id in user_states:
                existing = user_states[candidate.id]
                if existing.pending is None:
                    raise PersistenceConflictError(
                        f"User UUID {candidate.id} is both persisted and caller-pending"
                    )
                raise PersistenceConflictError(f"Duplicate pending User UUID {candidate.id}")
            user_states[candidate.id] = _UserState(
                is_synthetic=candidate.is_synthetic, pending=candidate
            )
    return user_states


def _expire_clean_loaded_user(session: Session, user_id: UUID) -> None:
    """Refresh the identity-map marker after a scalar conflict preflight."""
    for candidate in session.identity_map.values():
        if isinstance(candidate, User) and candidate.id == user_id:
            if (
                session.is_modified(candidate, include_collections=False)
                or candidate in session.deleted
            ):
                raise PersistenceConflictError(f"User {user_id} has caller-owned pending changes")
            session.expire(candidate, ["is_synthetic"])
            return


def _load_study_sessions(
    session: Session, session_ids: set[UUID]
) -> dict[UUID, _StudySessionState]:
    """Read fresh session ownership and boundaries without stale ORM state."""
    _reject_dirty_objects(session, StudySession, session_ids, "StudySession")
    sessions = (
        {
            session_id: _StudySessionState(
                user_id=user_id,
                started_at=started_at,
                ended_at=ended_at,
                is_synthetic=is_synthetic,
            )
            for session_id, user_id, started_at, ended_at, is_synthetic in session.execute(
                select(
                    StudySession.id,
                    StudySession.user_id,
                    StudySession.started_at,
                    StudySession.ended_at,
                    StudySession.is_synthetic,
                )
                .where(StudySession.id.in_(session_ids))
                .with_for_update()
            )
        }
        if session_ids
        else {}
    )
    for session_id in sessions:
        _expire_clean_loaded_session(session, session_id)
    for candidate in session.new:
        if isinstance(candidate, StudySession) and candidate.id in session_ids:
            if candidate.id in sessions and sessions[candidate.id] is not candidate:
                raise PersistenceConflictError(
                    f"StudySession UUID {candidate.id} is both persisted and caller-pending"
                )
            user_id = candidate.user_id
            assigned_user = candidate.__dict__.get("user")
            if user_id is None and isinstance(assigned_user, User):
                user_id = assigned_user.id
            if user_id is None:
                raise SessionOwnershipError(
                    f"Caller-pending StudySession {candidate.id} has no resolved user"
                )
            if candidate.id in sessions:
                raise PersistenceConflictError(
                    f"Duplicate pending StudySession UUID {candidate.id}"
                )
            sessions[candidate.id] = _StudySessionState(
                user_id=user_id,
                started_at=candidate.started_at,
                ended_at=candidate.ended_at,
                is_synthetic=candidate.is_synthetic,
                pending=candidate,
            )
    return sessions


def _reject_dirty_objects(session: Session, model: type, object_ids: set[UUID], label: str) -> None:
    """Do not base conflict checks on, or overwrite, caller-dirty ORM objects."""
    dirty_ids = {
        candidate.id
        for candidate in session.dirty
        if isinstance(candidate, model)
        and candidate.id in object_ids
        and session.is_modified(candidate, include_collections=False)
    }
    if dirty_ids:
        ids = ", ".join(str(value) for value in sorted(dirty_ids, key=str))
        raise PersistenceConflictError(
            f"Caller has pending changes to {label} record(s) {ids}; "
            "flush or roll back those changes before persistence"
        )
    deleted_ids = {
        candidate.id
        for candidate in session.deleted
        if isinstance(candidate, model) and candidate.id in object_ids
    }
    if deleted_ids:
        ids = ", ".join(str(value) for value in sorted(deleted_ids, key=str))
        raise PersistenceConflictError(
            f"Caller has marked {label} record(s) {ids} for deletion; "
            "flush or roll back those changes before persistence"
        )


def _resolve_users(
    session: Session,
    user_ids: Mapping[str, UUID],
    users_by_id: dict[UUID, _UserState],
    is_synthetic: bool,
) -> None:
    """Create missing users and reject conflicting synthetic markers."""
    for external_student_id, user_id in user_ids.items():
        user = users_by_id.get(user_id)
        if user is None:
            user = User(
                id=user_id,
                display_name="Synthetic learner" if is_synthetic else "Imported learner",
                is_synthetic=is_synthetic,
            )
            session.add(user)
            users_by_id[user_id] = _UserState(is_synthetic=is_synthetic, pending=user)
        elif user.is_synthetic != is_synthetic:
            raise MetadataInconsistencyError(
                f"Student {external_student_id!r} is_synthetic={user.is_synthetic}; "
                f"manifest requires {is_synthetic}"
            )


def _resolve_study_sessions(
    session: Session,
    observations: Mapping[UUID, tuple[UUID, datetime, datetime, str]],
    sessions_by_id: dict[UUID, _StudySessionState],
    is_synthetic: bool,
) -> int:
    """Create sessions or merge observed time bounds for the same learner."""
    created = 0
    for session_id, (user_id, observed_start, observed_end, external_id) in observations.items():
        study_session = sessions_by_id.get(session_id)
        if study_session is None:
            study_session = StudySession(
                id=session_id,
                user_id=user_id,
                started_at=observed_start,
                ended_at=observed_end,
                is_synthetic=is_synthetic,
            )
            session.add(study_session)
            sessions_by_id[session_id] = _StudySessionState(
                user_id=user_id,
                started_at=observed_start,
                ended_at=observed_end,
                is_synthetic=is_synthetic,
                pending=study_session,
            )
            created += 1
            continue

        if study_session.user_id != user_id:
            raise SessionOwnershipError(
                f"StudySession {external_id!r} belongs to user {study_session.user_id}; "
                f"incoming identity resolves to {user_id}"
            )
        if study_session.is_synthetic != is_synthetic:
            raise MetadataInconsistencyError(
                f"StudySession {external_id!r} synthetic marker conflicts with manifest"
            )
        existing_start = _normalize_database_timestamp(study_session.started_at)
        if study_session.ended_at is None:
            existing_end = observed_end
        else:
            existing_end = _normalize_database_timestamp(study_session.ended_at)
        new_start = min(existing_start, observed_start)
        new_end = max(existing_end, observed_end)
        if study_session.pending is not None:
            if new_start != existing_start or new_end != existing_end:
                raise PersistenceConflictError(
                    f"Caller-pending StudySession {external_id!r} needs timestamp changes; "
                    "reconcile it before importing"
                )
        elif new_start != existing_start or new_end != existing_end:
            session.execute(
                update(StudySession)
                .where(StudySession.id == session_id)
                .values(started_at=new_start, ended_at=new_end)
            )
            _expire_clean_loaded_session(session, session_id)
    return created


def _expire_clean_loaded_session(session: Session, session_id: UUID) -> None:
    """Refresh clean loaded session fields after scalar reads or Core updates."""
    for candidate in session.identity_map.values():
        if isinstance(candidate, StudySession) and candidate.id == session_id:
            if (
                session.is_modified(candidate, include_collections=False)
                or candidate in session.deleted
            ):
                raise PersistenceConflictError(
                    f"StudySession {session_id} has caller-owned pending changes"
                )
            session.expire(candidate, ["user_id", "started_at", "ended_at", "is_synthetic"])
            return


def _normalize_database_timestamp(value: datetime) -> datetime:
    """Normalize DB timestamps to UTC for comparisons on SQLite and PostgreSQL.

    PostgreSQL returns timezone-aware values for ``DateTime(timezone=True)``.
    SQLite strips timezone information, so a naive value read from SQLite is
    interpreted as UTC because input event timestamps must be timezone-aware.
    """
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)

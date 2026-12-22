"""Resolve exact dataset-scoped external IDs to stable internal UUIDs."""

from __future__ import annotations

import hashlib
import json
from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64DecodeError
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, cast
from uuid import UUID, uuid5

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.core.uuid_namespace import PROJECT_UUID_NAMESPACE
from app.models.import_tracking import Dataset, ExternalIdentity

EntityType = Literal["subject", "topic", "question", "student", "session"]
IdentityKey = tuple[EntityType, str]
SUPPORTED_ENTITY_TYPES = frozenset({"subject", "topic", "question", "student", "session"})
_LOOKUP_BATCH_SIZE = 200
_UUID_NAME_FORMAT = "mindmap-ai-identity-v2"
COMPOSITE_SESSION_ID_PREFIX = "session-v1:"
COMPOSITE_SESSION_ID_VERSION_MARKER = "mindmap-ai-session-identity-v1"
_MAX_COMPOSITE_SESSION_ID_LENGTH = 1536


@dataclass(frozen=True, slots=True)
class IdentityRequest:
    """One external identifier to resolve within a dataset."""

    entity_type: str
    external_id: str


class IdentityError(ValueError):
    """Base error for invalid or conflicting external identity resolution."""


class IdentityValidationError(IdentityError):
    """An identity request or dataset reference is invalid."""


class IdentityDatasetNotFoundError(IdentityError):
    """The referenced dataset does not exist in the database."""


class IdentityConflictError(IdentityError):
    """A stored or pending mapping conflicts with the deterministic identity."""


def deterministic_internal_id(
    dataset_key: str,
    entity_type: str,
    external_id: str,
) -> UUID:
    """Derive a versioned, boundary-safe UUIDv5 using the pinned project namespace.

    JSON array encoding with ASCII escaping preserves exact field values and
    boundaries, including arbitrary Unicode and delimiter characters.
    """
    _validate_dataset_key(dataset_key)
    validated_entity_type = _validate_entity_type(entity_type)
    validated_external_id = _validate_external_id(external_id, validated_entity_type)
    identity_name = json.dumps(
        [_UUID_NAME_FORMAT, dataset_key, validated_entity_type, validated_external_id],
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return uuid5(PROJECT_UUID_NAMESPACE, identity_name)


def resolve_external_identities(
    session: Session,
    dataset_id: UUID,
    identities: Sequence[IdentityRequest],
) -> dict[IdentityKey, UUID]:
    """Resolve many identities without flushing or taking transaction ownership.

    Requests are deduplicated by the exact ``(entity_type, external_id)`` pair.
    PostgreSQL callers acquire a transaction-scoped advisory lock keyed by the
    dataset UUID before database preflight. All reads run with autoflush
    disabled; new mappings are added to the caller's session but not flushed.
    The caller must explicitly flush or commit to persist them. If that
    flush fails, the caller must roll back before reusing the session.
    """
    if not isinstance(dataset_id, UUID):
        raise IdentityValidationError("dataset_id must be a UUID")

    identity_keys: list[IdentityKey] = []
    seen: set[IdentityKey] = set()
    for index, request in enumerate(identities, start=1):
        if not isinstance(request, IdentityRequest):
            raise IdentityValidationError(
                f"Identity request {index} must be an IdentityRequest instance"
            )
        entity_type = _validate_entity_type(request.entity_type)
        external_id = _validate_external_id(request.external_id, entity_type)
        key = (entity_type, external_id)
        if key not in seen:
            seen.add(key)
            identity_keys.append(key)

    with session.no_autoflush:
        _acquire_dataset_advisory_lock(session, dataset_id)
        dataset = session.scalar(select(Dataset).where(Dataset.id == dataset_id))
        if dataset is None:
            raise IdentityDatasetNotFoundError(f"Dataset {dataset_id} does not exist")
        _validate_dataset_key(dataset.dataset_key)

        expected_by_key = {
            key: deterministic_internal_id(dataset.dataset_key, key[0], key[1])
            for key in identity_keys
        }
        expected_key_by_internal = {
            (entity_type, internal_id): (entity_type, external_id)
            for (entity_type, external_id), internal_id in expected_by_key.items()
        }
        existing_by_external, existing_by_internal = _load_existing_mappings(
            session, dataset_id, expected_by_key
        )
        pending_by_external, pending_by_internal = _load_pending_mappings(
            session, dataset_id, expected_by_key, expected_key_by_internal
        )

        resolved: dict[IdentityKey, UUID] = {}
        for key in identity_keys:
            entity_type, external_id = key
            expected_id = expected_by_key[key]
            stored = existing_by_external.get(key)
            pending = pending_by_external.get(key)

            if stored is not None and pending is not None:
                raise IdentityConflictError(
                    f"Identity {entity_type}:{external_id!r} has both pending and "
                    "persisted mappings"
                )
            if stored is not None:
                if stored.dataset_id != dataset_id:
                    raise IdentityConflictError(
                        f"Identity {entity_type}:{external_id!r} has a conflicting dataset scope"
                    )
                if stored.entity_type != entity_type or stored.external_id != external_id:
                    raise IdentityConflictError(
                        f"Stored identity scope conflicts for {entity_type}:{external_id!r}"
                    )
                if stored.internal_id != expected_id:
                    raise IdentityConflictError(
                        f"Stored UUID for {entity_type}:{external_id!r} conflicts: "
                        f"database={stored.internal_id}, expected={expected_id}"
                    )

            internal_key = (entity_type, expected_id)
            stored_internal = existing_by_internal.get(internal_key)
            if stored_internal is not None and (
                stored_internal.dataset_id != dataset_id
                or stored_internal.entity_type != entity_type
                or stored_internal.external_id != external_id
            ):
                raise IdentityConflictError(
                    f"Expected UUID {expected_id} for {entity_type}:{external_id!r} is already "
                    f"mapped to external ID {stored_internal.external_id!r}"
                )

            pending_internal = pending_by_internal.get(internal_key)
            if pending_internal is not None and pending_internal.external_id != external_id:
                raise IdentityConflictError(
                    f"Expected UUID {expected_id} for {entity_type}:{external_id!r} is already "
                    f"pending for external ID {pending_internal.external_id!r}"
                )

            if pending is not None:
                if pending.internal_id != expected_id:
                    raise IdentityConflictError(
                        f"Pending UUID for {entity_type}:{external_id!r} conflicts: "
                        f"session={pending.internal_id}, expected={expected_id}"
                    )
            elif stored is None:
                session.add(
                    ExternalIdentity(
                        dataset_id=dataset_id,
                        entity_type=entity_type,
                        external_id=external_id,
                        internal_id=expected_id,
                    )
                )
            resolved[key] = expected_id

        return resolved


def _validate_dataset_key(dataset_key: str) -> None:
    if not isinstance(dataset_key, str) or not dataset_key.strip():
        raise IdentityValidationError("dataset_key must not be empty or whitespace-only")
    if len(dataset_key) > 120:
        raise IdentityValidationError("dataset_key must not exceed 120 characters")


def _validate_entity_type(entity_type: str) -> EntityType:
    if not isinstance(entity_type, str) or entity_type not in SUPPORTED_ENTITY_TYPES:
        supported = ", ".join(sorted(SUPPORTED_ENTITY_TYPES))
        raise IdentityValidationError(
            f"Unsupported entity_type {entity_type!r}; expected one of: {supported}"
        )
    return cast(EntityType, entity_type)


def _validate_external_id(external_id: str, entity_type: EntityType) -> str:
    if not isinstance(external_id, str) or not external_id.strip():
        raise IdentityValidationError("external_id must not be empty or whitespace-only")
    if "\x00" in external_id:
        raise IdentityValidationError("external_id must not contain PostgreSQL-incompatible NUL")
    try:
        external_id.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise IdentityValidationError(
            "external_id must contain valid Unicode scalar values"
        ) from error
    is_composite_session_id = (
        entity_type == "session"
        and len(external_id) > 120
        and external_id.startswith(COMPOSITE_SESSION_ID_PREFIX)
    )
    maximum_length = _MAX_COMPOSITE_SESSION_ID_LENGTH if is_composite_session_id else 120
    if len(external_id) > maximum_length:
        raise IdentityValidationError(f"external_id must not exceed {maximum_length} characters")
    if is_composite_session_id:
        _validate_composite_session_id(external_id.removeprefix(COMPOSITE_SESSION_ID_PREFIX))
    return external_id


def _validate_composite_session_id(encoded_value: str) -> None:
    """Require the canonical encoding emitted by the persistence session-key encoder."""
    if not encoded_value or any(
        character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
        for character in encoded_value
    ):
        raise IdentityValidationError(
            "Composite session external_id must contain unpadded URL-safe Base64"
        )
    try:
        encoded_bytes = encoded_value.encode("ascii")
        decoded_bytes = b64decode(
            encoded_bytes + b"=" * (-len(encoded_bytes) % 4), altchars=b"-_", validate=True
        )
    except (Base64DecodeError, UnicodeEncodeError, ValueError) as error:
        raise IdentityValidationError(
            "Composite session external_id contains invalid Base64"
        ) from error

    if urlsafe_b64encode(decoded_bytes).decode("ascii").rstrip("=") != encoded_value:
        raise IdentityValidationError(
            "Composite session external_id must use canonical Base64 encoding"
        )
    try:
        decoded_text = decoded_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as error:
        raise IdentityValidationError(
            "Composite session external_id payload must be UTF-8"
        ) from error
    try:
        payload = json.loads(decoded_text)
    except (json.JSONDecodeError, RecursionError) as error:
        raise IdentityValidationError(
            "Composite session external_id payload must be valid JSON"
        ) from error

    if (
        not isinstance(payload, list)
        or len(payload) != 3
        or payload[0] != COMPOSITE_SESSION_ID_VERSION_MARKER
        or not isinstance(payload[1], str)
        or not isinstance(payload[2], str)
        or not payload[1].strip()
        or not payload[2].strip()
    ):
        raise IdentityValidationError(
            "Composite session external_id payload must be the expected versioned "
            "student/session tuple"
        )
    try:
        canonical_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8", errors="strict"
        )
    except UnicodeEncodeError as error:
        raise IdentityValidationError(
            "Composite session external_id payload must contain valid Unicode scalar values"
        ) from error
    if canonical_json != decoded_bytes:
        raise IdentityValidationError(
            "Composite session external_id payload must use the canonical JSON representation"
        )


def _acquire_dataset_advisory_lock(session: Session, dataset_id: UUID) -> None:
    """Serialize PostgreSQL identity resolution for this dataset until txn end."""
    if session.get_bind().dialect.name != "postgresql":
        return
    session.execute(select(func.pg_advisory_xact_lock(_dataset_advisory_lock_key(dataset_id))))


def _dataset_advisory_lock_key(dataset_id: UUID) -> int:
    """Return the deterministic namespaced 64-bit PostgreSQL lock key."""
    lock_name = f"mindmap-ai:identity-resolution:v1:{dataset_id}".encode()
    return int.from_bytes(hashlib.sha256(lock_name).digest()[:8], "big", signed=True)


def _load_existing_mappings(
    session: Session,
    dataset_id: UUID,
    expected_by_key: dict[IdentityKey, UUID],
) -> tuple[
    dict[IdentityKey, ExternalIdentity],
    dict[tuple[EntityType, UUID], ExternalIdentity],
]:
    """Batch-load mappings matching either external keys or expected internal IDs."""
    by_external: dict[IdentityKey, ExternalIdentity] = {}
    by_internal: dict[tuple[EntityType, UUID], ExternalIdentity] = {}
    items = list(expected_by_key.items())
    for offset in range(0, len(items), _LOOKUP_BATCH_SIZE):
        batch = items[offset : offset + _LOOKUP_BATCH_SIZE]
        external_keys = [(key[0], key[1]) for key, _ in batch]
        internal_keys = [(key[0], internal_id) for key, internal_id in batch]
        statement = select(ExternalIdentity).where(
            ExternalIdentity.dataset_id == dataset_id,
            or_(
                tuple_(ExternalIdentity.entity_type, ExternalIdentity.external_id).in_(
                    external_keys
                ),
                tuple_(ExternalIdentity.entity_type, ExternalIdentity.internal_id).in_(
                    internal_keys
                ),
            ),
        )
        for record in session.scalars(statement):
            external_key = (cast(EntityType, record.entity_type), record.external_id)
            internal_key = (cast(EntityType, record.entity_type), record.internal_id)
            existing_external = by_external.get(external_key)
            existing_internal = by_internal.get(internal_key)
            if existing_external is not None and existing_external.id != record.id:
                raise IdentityConflictError(
                    f"Multiple stored mappings exist for {record.entity_type}:"
                    f"{record.external_id!r}"
                )
            if existing_internal is not None and existing_internal.id != record.id:
                raise IdentityConflictError(
                    f"Multiple stored mappings use UUID {record.internal_id} for "
                    f"entity type {record.entity_type!r}"
                )
            by_external[external_key] = record
            by_internal[internal_key] = record
    return by_external, by_internal


def _load_pending_mappings(
    session: Session,
    dataset_id: UUID,
    expected_by_key: dict[IdentityKey, UUID],
    expected_key_by_internal: dict[tuple[EntityType, UUID], IdentityKey],
) -> tuple[
    dict[IdentityKey, ExternalIdentity],
    dict[tuple[EntityType, UUID], ExternalIdentity],
]:
    """Index matching caller-pending identity rows without triggering a flush."""
    by_external: dict[IdentityKey, ExternalIdentity] = {}
    by_internal: dict[tuple[EntityType, UUID], ExternalIdentity] = {}
    for record in session.new:
        if not isinstance(record, ExternalIdentity):
            continue
        assigned_dataset = record.__dict__.get("dataset")
        relationship_dataset_id = (
            assigned_dataset.id if isinstance(assigned_dataset, Dataset) else None
        )
        foreign_key_dataset_id = record.dataset_id
        if foreign_key_dataset_id != dataset_id and relationship_dataset_id != dataset_id:
            continue
        if (
            foreign_key_dataset_id is not None
            and relationship_dataset_id is not None
            and foreign_key_dataset_id != relationship_dataset_id
        ):
            raise IdentityConflictError(
                f"Pending identity {record.entity_type}:{record.external_id!r} has conflicting "
                "dataset_id and dataset relationship"
            )
        if record.entity_type not in SUPPORTED_ENTITY_TYPES:
            continue
        entity_type = cast(EntityType, record.entity_type)
        external_key = (entity_type, record.external_id)
        internal_key = (entity_type, record.internal_id)
        expected_id = expected_by_key.get(external_key)
        expected_key = expected_key_by_internal.get(internal_key)

        if expected_id is not None and record.internal_id != expected_id:
            raise IdentityConflictError(
                f"Pending UUID for {entity_type}:{record.external_id!r} conflicts: "
                f"session={record.internal_id}, expected={expected_id}"
            )
        if expected_key is not None and external_key != expected_key:
            raise IdentityConflictError(
                f"Pending UUID {record.internal_id} for {entity_type}:{record.external_id!r} "
                f"belongs to {expected_key[1]!r}"
            )

        if external_key in expected_by_key:
            if external_key in by_external:
                raise IdentityConflictError(
                    f"Multiple pending mappings exist for {entity_type}:{record.external_id!r}"
                )
            by_external[external_key] = record
        if internal_key in expected_key_by_internal:
            if internal_key in by_internal:
                raise IdentityConflictError(
                    f"Multiple pending mappings use UUID {record.internal_id} for {entity_type}"
                )
            by_internal[internal_key] = record
    return by_external, by_internal

# Persistence Service

## Purpose and public interface

`backend/app/data/importers/persistence.py` connects the processed interaction CSV to the existing catalog, identity, and SQLAlchemy models. Its public entry point is:

```python
persist_processed_csv(
    session: Session,
    processed_csv_path: Path,
    manifest_path: Path,
    *,
    catalog_spec: CatalogSpec | None = None,
) -> PersistenceResult
```

The caller supplies a live SQLAlchemy session and both processed artifacts. If no catalog specification is supplied, the service uses the current neutral synthetic catalog. The function validates every row before database work, resolves the `Dataset` from the exact `dataset_name:version` key, and then stages the import.

`PersistenceResult.status` is `prepared` or `already_imported`. `prepared` means the service staged the catalog/identity changes, import record, users, sessions, and responses in the caller's transaction. It does not mean they are durable. A repeat call in the same transaction remains `prepared`, including after a caller-controlled flush. `already_imported` is returned for a matching import not prepared by this service in the current transaction. The caller must commit to make a prepared import durable or roll back to discard it. An exception after staging requires caller rollback before session reuse. The service never commits or rolls back.

The service never calls `Session.flush()`. ORM entities are added to the caller's unit of work. The two SQLAlchemy Core statements used for Dataset insertion and session-boundary updates execute immediately in the caller's current transaction, without ORM-flushing pending objects; service reads also run under `Session.no_autoflush`. A later caller-controlled flush or commit may fail, at which point the caller must roll back before reusing the Session. The service does not attempt to repair a failed flush or transaction. Prepared-import cache entries are scoped to the active transaction or savepoint. A nested commit promotes its entries to the parent; a nested rollback invalidates only entries from that savepoint subtree; root commit and rollback clear all remaining entries.

## Validation and provenance

The service reuses `DatasetProvenance`, the interaction record schema, and `validate_catalog_records`. It rejects a manifest without a source hash or processor version, checks that the manifest's `dataset_name:version` matches the catalog key, verifies existing `Dataset` metadata, checks synthetic markers, requires timezone-aware response timestamps, enforces the PostgreSQL signed `INTEGER` range for response times (0 through 2,147,483,647), and validates every question/topic/difficulty pair against the catalog.

The ingestion manifest's `sha256` identifies the **raw source CSV**. The processed CSV has no separately declared digest in the current manifest schema. Persistence reads the processed CSV once into an immutable byte snapshot, computes `processed_sha256` from those bytes, and parses that same snapshot. It stores the source digest as `DatasetImport.source_sha256`; it does not compare the source hash to the processed hash. The validated manifest is stored as `manifest_snapshot`. Path-based ingestion remains streaming; the byte-snapshot validator keeps the persistence boundary explicit and can later be replaced by a bounded snapshot abstraction for large files.

For the current ingestion pipeline, preprocessing validates and serializes every source data row without filtering, so both `source_row_count` and `response_row_count` equal the processed data-record count. If future preprocessing filters rows, the manifest/schema will need an explicit source-row count before those fields can differ reliably.

## Identity and persistence flow

1. Parse the manifest and validate the processed CSV and catalog references.
2. On PostgreSQL, acquire a deterministic transaction-scoped advisory lock for the dataset key before dataset or import preflight queries. This serializes dataset creation and same-dataset imports until the caller ends the transaction.
3. Resolve or create `Dataset`. A new row is inserted with one SQLAlchemy Core `INSERT` inside the caller's transaction, without ORM-flushing unrelated pending objects. Scalar columns are read back; the Identity Service then queries the persisted Dataset. A matching `Dataset` object already pending in the caller session is rejected; the caller must persist it or roll back before retrying.
4. Check the unique import key `(dataset_id, processed_sha256, processing_version)`. An existing row with matching provenance returns `already_imported` with no new rows. The same key with different source provenance or row counts raises `ImportConflictError`.
5. Resolve the complete catalog and the exact student IDs through the existing Identity and Catalog services. Catalog entities are not overwritten. Existing database conflict checks use scalar projections, so already-loaded ORM values cannot hide later committed metadata changes. Relevant caller-dirty or caller-deleted `Dataset`, `User`, and `StudySession` objects are rejected before the service uses their state; caller-owned changes are left untouched.
6. Resolve or create `User` and `StudySession` records. Dataset-scoped identity UUIDs are used as their primary keys. Session identity is the tuple `(dataset identity, exact student external ID, exact source session external ID)`. Persistence encodes the last two values as a versioned JSON array and URL-safe Base64 under the `session-v1:` prefix before passing it to the existing Identity Service. Thus different students may use the same source session ID while resolving to distinct sessions; repeated occurrences for one pair resolve to the same session. The source CSV values are not trimmed or rewritten. Start/end values are the earliest/latest observed event timestamps; a later import with the same identity extends those observed boundaries.
7. Add one `StudentResponse` for each CSV data record in original order. `source_row_number` starts at 1 after the header. Identical physical records remain distinct and are protected by `(dataset_import_id, source_row_number)`.

No `KnowledgeState` rows are created. Catalog entities, mappings, users, sessions, the import row, and responses all remain in the same caller-owned transaction. Catalog and Identity retain their existing transaction contracts.

## Idempotency and concurrency

The processed digest plus processor version and dataset row are the import idempotency key backed by `uq_dataset_import_processed_content`. PostgreSQL uses a dataset-scoped advisory lock before preflight so concurrent same-dataset attempts serialize. The unique constraint remains the final database protection. The service does not catch arbitrary `IntegrityError` values and claim the import succeeded. If its Dataset insert fails, it raises `PersistenceConstraintError`; constraint errors discovered later by the caller's flush/commit remain SQLAlchemy `IntegrityError` values because the service does not own that operation. In either case, the caller must roll back the failed transaction.

The current implementation assumes PostgreSQL's default `READ COMMITTED` isolation for a waiting duplicate import to observe the prior transaction after the lock is released. At stronger isolation, a stale snapshot may instead lead to a database constraint/serialization error; the caller must roll back and retry.

`already_imported` means a matching import is visible in the current transaction and this service call did not prepare it. It makes no durability claim. Only the caller's commit establishes durability.

## CLI entry point

`backend/app/data/importers/cli.py` is the transaction-owning command wrapper. It uses the configured `get_session_factory()`, calls `persist_processed_csv` once, commits a `prepared` result, and rolls back the read transaction for `already_imported`. Any import or commit exception triggers rollback, a concise error on stderr, and exit code 1; successful outcomes exit 0. The session is always closed. The CLI accepts the processed CSV and manifest paths as positional arguments and does not regenerate either file.

From the repository root in PowerShell, the first synthetic import command is:

```powershell
.\.venv\Scripts\python.exe -m app.data.importers.cli datasets/processed/synthetic-student-interactions-393b6017bf2b.csv datasets/processed/synthetic-student-interactions-393b6017bf2b.manifest.json
```

## Session identity migration

The session composite is encoded as `session-v1:` plus unpadded URL-safe Base64 of UTF-8 compact JSON `["mindmap-ai-session-identity-v1", student_external_id, source_session_external_id]`. For values longer than the 120-character legacy limit, Identity Service checks strict and canonical Base64, strict UTF-8, the exact versioned three-string tuple, and canonical JSON. Raw session external IDs up to 120 characters remain opaque and are not interpreted by their prefix. The largest token possible from current schema limits is 1,505 characters. Raw database-bound external IDs reject U+0000 because PostgreSQL `VARCHAR` cannot store it. NUL in components of a composite token remains representable because they are encoded before storage; the separate raw student identity still rejects NUL. The project UUID namespace and `mindmap-ai-identity-v2` UUID name strategy are unchanged; the session UUID changes because the identity service now receives the composite token instead of the raw source session ID.

`ExternalIdentity.external_id` was widened from 120 to 1,536 characters to store the encoded value without truncation. Apply Alembic revision `20261223_0003` before using the composite scheme. Existing session mappings created from raw session IDs are not silently accepted as the new format. No automatic backfill is provided: if prior session imports exist, a coordinated data migration must update `ExternalIdentity`, `StudySession.id`, and every corresponding `StudentResponse.study_session_id` before enabling the new importer. Historical reuse of one raw session ID across students is ambiguous under the old scheme and requires an explicit migration decision. For application rollback, retain the widened schema. The migration downgrade does not truncate; PostgreSQL rejects it if any external ID exceeds 120 characters, and narrowing the schema alone would not restore old identity semantics.

## Tests

`tests/test_persistence.py` covers validation, provenance/hash handling, repeated and distinct imports, duplicate physical rows, source-row numbering, session ownership and boundaries, catalog conflicts, transaction ownership, and pending caller objects. `tests/test_persistence_postgres.py` uses a unique disposable schema for real PostgreSQL foreign keys, constraints, rollback, repeated imports, and concurrent duplicate attempts. Existing rows with null response lineage remain valid.

## Limitations

- This service imports the current synthetic catalog only by default; the catalog validation rules deliberately reject non-synthetic items.
- The service holds a dataset advisory lock until the caller commits or rolls back. Callers should end import transactions promptly.
- The CSV has no source-provided event ID. Physical row ordinal is the import-scoped response identity for this version.
- Processing is in-memory and single-transaction; there are no upload endpoints, batch transactions, or staging tables.

# MindMap AI data model

## Scope

The initial PostgreSQL schema stores learner accounts, academic content, interaction events, and dated knowledge estimates. The schema supports research data collection without implementing a knowledge tracing model or a recommendation workflow.

## Tables and relationships

- `users` stores learner identity fields and an explicit `is_synthetic` marker. Email is optional and unique; raw student responses do not copy user identity fields.
- `subjects` holds top-level academic areas. `topics` belongs to one subject and may reference a parent topic for a simple hierarchy. Topic codes are unique within a subject.
- `questions` belongs to one subject. `question_topics` is a composite-key association because an item may cover several topics and a topic may have many items. Difficulty is a documented normalized value from 0 to 1.
- `study_sessions` belongs to one user and records start/end times. `student_responses` belongs to a session and question and stores correctness, response time, and event time. The session determines the responding user, avoiding duplicated user identifiers on each answer event.
- `knowledge_states` stores a dated estimate per user and topic. Rows are append-only snapshots so estimates can be compared over time; `method` records how a future estimate was obtained. It does not define a model.

UUID primary keys allow records to be created by independent API clients without relying on sequential database IDs. Foreign keys and checks protect referential integrity and numeric ranges. `is_synthetic` labels users, content, sessions, responses, and estimates explicitly. Production privacy, retention, and access policies still need to be designed before real student data is accepted.

## Database setup

Set `DATABASE_URL` in the root `.env` file. Keep credentials out of source control. SQLAlchemy settings use `SecretStr`, and the engine is created only when first requested. Apply the initial Alembic migration with:

```powershell
alembic -c backend/alembic.ini upgrade head
```

Apply pending migrations to a reachable PostgreSQL database with `alembic -c backend/alembic.ini upgrade head`. Offline SQL can be inspected with `alembic -c backend/alembic.ini upgrade head --sql`.

## Dataset import tracking

The import-tracking revision adds three tables without changing the meaning of existing learner or catalog rows:

- `datasets` records a stable, version-scoped `dataset_key`, source, license, source version, and synthetic marker.
- `dataset_imports` stores the validated manifest snapshot, source and processed SHA-256 values, processor version, row counts, and commit timestamp. A unique constraint on `(dataset_id, processed_sha256, processing_version)` makes repeated processing of identical bytes by the same processor identifiable. Dataset versions use separate dataset keys, so they remain independent imports. A repeat with differing provenance is a conflict, not an overwrite.
- `external_identities` maps `(dataset_id, entity_type, external_id)` to a stable internal UUID. It also requires `(dataset_id, entity_type, internal_id)` to be unique. `internal_id` is polymorphic and therefore has no ordinary SQL foreign key; the identity service must confirm the target exists in the table named by `entity_type`.

External UUIDs will use UUIDv5 with the pinned namespace in `backend/app/core/uuid_namespace.py` and a canonical name containing dataset key, entity type, and exact external ID. The namespace is source-controlled and must never be regenerated at runtime. This is a namespace constant only; catalog and identity services are not implemented here.

`student_responses` gains nullable `dataset_import_id` and `source_row_number` fields. Both are null for pre-existing rows or both are populated for imported events; populated row numbers must be positive. The unique pair `(dataset_import_id, source_row_number)` gives each physical CSV row an import-scoped identity. Identical physical rows remain separate responses at distinct row numbers; retries of the same processed file are skipped at the import level. Rows are not deduplicated by content.

The source hash is taken from the validated manifest and denotes the original raw CSV. The processed hash is calculated from the exact processed CSV bytes supplied for persistence. Because the CLI accepts processed CSV only, it must not claim that it has re-read or verified the unavailable raw bytes. Store the manifest snapshot alongside both values.

One atomic transaction inserts or resolves the dataset, records the successful import, resolves mappings/catalog records, and writes sessions/responses. The successful `dataset_imports` row becomes visible only with the related committed data. On failure, all transaction writes roll back. `StudySession.started_at` and `ended_at` are the first and last observed response timestamps in a session; these are observed boundaries, not necessarily the actual time studying began or ended.

### Dataset-scoped catalog codes

`subjects.code` is globally unique, while topic and question codes are unique within a subject. Do not add dataset FKs to catalog tables for this design. Generate a stable internal subject code from the dataset key plus the exact external subject ID (using a bounded deterministic prefix/hash if needed to fit `String(64)`). Keep the unmodified external subject ID in `external_identities`. Topic and question external IDs can remain their exact codes because their parent subject is dataset-scoped; their exact external IDs are also retained in the mapping table. This prevents collisions without changing existing uniqueness rules.

## Migration behavior

The new migration creates the three tracking tables, then adds nullable lineage columns, FK, pair/positive checks, and the unique response row constraint. Existing responses are untouched and remain valid with both lineage columns null. Downgrade removes only those new constraints/columns and tracking tables; it must not delete or rewrite existing responses. No authentication or user-registration changes are included.

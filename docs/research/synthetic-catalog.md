# First synthetic learning catalog

## Catalog overview

This document describes the neutral catalog associated with the existing default synthetic interaction dataset (generator seed `42`). It defines catalog records only: **no students, sessions, or response records are specified here**. Every subject, topic, and question in this catalog has `is_synthetic = true`.

The existing raw file `datasets/raw/synthetic_interactions.csv` was inspected read-only. It contains 400 response rows and includes all eight topic IDs and all forty question IDs below. Each observed question ID has one topic ID and one difficulty value. The raw manifest identifies the generator seed and marks the data synthetic. The processed manifest records SHA-256 `393b6017bf2b3f8d0aeffb2cd16e97a57979ae1bfd82ff1a83638b42ecbfd8a2` for the raw input bytes. These values describe this local generated artifact; dataset files remain local-only.

## Catalog Service

`backend/app/data/importers/catalog.py` owns the immutable v1 specification for one synthetic subject, eight topics, and forty question placeholders. It validates interaction rows against the specification before persistence and resolves only `Subject`, `Topic`, `Question`, and their `question_topics` links. It does not create datasets, imports, users, sessions, responses, or knowledge states.

CSV difficulty is parsed as `Decimal`, preserving the source token through catalog validation. Comparison removes insignificant trailing decimal zeros without rounding: `0.20` and `0.2` compare equal, while `0.20000000000000001` remains distinct. Every CSV row must reference a catalog topic and question, preserve that question's expected topic, use its stable catalog difficulty, and remain marked synthetic. The complete catalog must contain the exact eight topic IDs and forty question IDs with no duplicates.

Resolution accepts an SQLAlchemy session and caller-supplied UUIDs keyed by entity type and exact external ID. PostgreSQL resolution acquires a transaction-scoped advisory lock derived from a namespaced SHA-256 digest of the dataset key before preflight queries; the lock remains held until the caller commits or rolls back. Preflight runs with autoflush disabled. The service stages only catalog subjects, topics, questions, and their association changes; it does not flush or write unrelated caller-owned pending objects. The caller must explicitly call `session.flush()` or commit to persist and validate the staged catalog. If that flush raises, SQLAlchemy leaves the session transaction failed, so the caller must call `session.rollback()` before reusing the session. Compatible records are reused; conflicting subject/topic/question metadata or question-topic links raise `CatalogConflictError`. Repeating resolution with the same specification and UUID mapping creates no duplicate rows or links, including when repeated before the caller flushes in the same session.

## Identity Service contract

`backend/app/data/importers/identity.py` exposes `resolve_external_identities(session, dataset_id, identities)`. Each request contains one supported entity type (`subject`, `topic`, `question`, `student`, or `session`) and its exact external ID. The dataset row must already exist. The returned mapping is keyed by `(entity_type, external_id)` and uses UUIDv5 with the pinned project namespace. The UUID name is a compact ASCII-escaped JSON array containing the version tag `mindmap-ai-identity-v2`, the exact dataset key, entity type, and external ID. JSON string escaping and array boundaries make the encoding unambiguous for Unicode and delimiter characters. Exact external ID text is retained in the mapping; empty and whitespace-only values are rejected.

The v2 JSON name produces different UUIDs from the former colon-delimited name for every identity. The service uses only v2 and has no implicit fallback. Existing deployments with mappings made using the legacy name must explicitly migrate or rebuild them before adopting v2; conflicting legacy rows are rejected. Since `ExternalIdentity.internal_id` is polymorphic, changing persisted IDs may also require coordinated updates to the referenced entity primary keys and their foreign-key references. No schema migration is needed for the encoding change. The configured local database was checked read-only and contained zero external identity rows.

The identity service stages `ExternalIdentity` rows in the caller's session but does not flush, commit, or roll back. PostgreSQL resolution takes a transaction-scoped advisory lock keyed by dataset UUID before reading mappings, so unrelated datasets do not share a lock. Callers must flush or commit explicitly; after a flush failure, callers must roll back before reusing the session. The Catalog Service remains independent and accepts the returned UUID mapping through its existing function interface.

## Subject metadata

| Field | Proposed value |
| --- | --- |
| External ID | `SYNTH-MATH-001` |
| `name` | `Synthetic Mathematics Catalog 001` |
| `description` | `Container for synthetic interaction fixtures. This catalog does not represent a real curriculum, syllabus, or assessment.` |
| `is_synthetic` | `true` |

The subject external ID is preserved exactly in the dataset-scoped identity mapping. Since `subjects.code` is globally unique, the resolver derives a stable internal code from the dataset key and subject external ID instead of storing `SYNTH-MATH-001` directly there. The neutral name and description are catalog placeholders, not claims about a real course.

## Topic catalog

Each external topic ID is preserved exactly as the `topics.code` value and as the interaction CSV’s `topic_id`. Every row belongs to `SYNTH-MATH-001`, has `parent_id = null`, and has `is_synthetic = true`.

| External ID / `code` | Neutral `name` | Neutral `description` |
| --- | --- | --- |
| `topic-001` | `Synthetic Topic 001` | `Synthetic grouping label 001; no curriculum meaning is assigned.` |
| `topic-002` | `Synthetic Topic 002` | `Synthetic grouping label 002; no curriculum meaning is assigned.` |
| `topic-003` | `Synthetic Topic 003` | `Synthetic grouping label 003; no curriculum meaning is assigned.` |
| `topic-004` | `Synthetic Topic 004` | `Synthetic grouping label 004; no curriculum meaning is assigned.` |
| `topic-005` | `Synthetic Topic 005` | `Synthetic grouping label 005; no curriculum meaning is assigned.` |
| `topic-006` | `Synthetic Topic 006` | `Synthetic grouping label 006; no curriculum meaning is assigned.` |
| `topic-007` | `Synthetic Topic 007` | `Synthetic grouping label 007; no curriculum meaning is assigned.` |
| `topic-008` | `Synthetic Topic 008` | `Synthetic grouping label 008; no curriculum meaning is assigned.` |

## Question catalog structure

The external question ID is preserved exactly as `questions.code` and as the CSV’s `question_id`. For every question, set `subject_id` to the database UUID of `SYNTH-MATH-001`, set `is_synthetic = true`, and use this neutral placeholder for the required `prompt` field:

> `Synthetic placeholder for <question ID>; no real exam question is represented.`

The placeholder is not an exam item or a source-derived question. The CSV generator does not produce a prompt, so this catalog value exists only to satisfy the current non-null database field without inventing question content.

The exact IDs and difficulties below were checked against the generated CSV. Each of the forty IDs occurred in the file, and every occurrence of a given ID used the same difficulty. The generator repeats the same five-value sequence for each topic.

| Topic external ID | Question external ID (`questions.code`) | Difficulty |
| --- | --- | ---: |
| `topic-001` | `question-001-001` | 0.2 |
| `topic-001` | `question-001-002` | 0.4 |
| `topic-001` | `question-001-003` | 0.6 |
| `topic-001` | `question-001-004` | 0.8 |
| `topic-001` | `question-001-005` | 0.5 |
| `topic-002` | `question-002-001` | 0.2 |
| `topic-002` | `question-002-002` | 0.4 |
| `topic-002` | `question-002-003` | 0.6 |
| `topic-002` | `question-002-004` | 0.8 |
| `topic-002` | `question-002-005` | 0.5 |
| `topic-003` | `question-003-001` | 0.2 |
| `topic-003` | `question-003-002` | 0.4 |
| `topic-003` | `question-003-003` | 0.6 |
| `topic-003` | `question-003-004` | 0.8 |
| `topic-003` | `question-003-005` | 0.5 |
| `topic-004` | `question-004-001` | 0.2 |
| `topic-004` | `question-004-002` | 0.4 |
| `topic-004` | `question-004-003` | 0.6 |
| `topic-004` | `question-004-004` | 0.8 |
| `topic-004` | `question-004-005` | 0.5 |
| `topic-005` | `question-005-001` | 0.2 |
| `topic-005` | `question-005-002` | 0.4 |
| `topic-005` | `question-005-003` | 0.6 |
| `topic-005` | `question-005-004` | 0.8 |
| `topic-005` | `question-005-005` | 0.5 |
| `topic-006` | `question-006-001` | 0.2 |
| `topic-006` | `question-006-002` | 0.4 |
| `topic-006` | `question-006-003` | 0.6 |
| `topic-006` | `question-006-004` | 0.8 |
| `topic-006` | `question-006-005` | 0.5 |
| `topic-007` | `question-007-001` | 0.2 |
| `topic-007` | `question-007-002` | 0.4 |
| `topic-007` | `question-007-003` | 0.6 |
| `topic-007` | `question-007-004` | 0.8 |
| `topic-007` | `question-007-005` | 0.5 |
| `topic-008` | `question-008-001` | 0.2 |
| `topic-008` | `question-008-002` | 0.4 |
| `topic-008` | `question-008-003` | 0.6 |
| `topic-008` | `question-008-004` | 0.8 |
| `topic-008` | `question-008-005` | 0.5 |

## External ID to database UUID mapping

Keep the CSV IDs as external identifiers; do not parse them as UUIDs. The catalog resolver accepts UUIDs from its caller, keyed by entity kind and exact external ID. A caller can derive IDs with the pinned UUIDv5 namespace and a dataset/catalog scope, entity kind, and exact external ID. Stable inputs distinguish `synthetic-catalog-001:subject:SYNTH-MATH-001`, `synthetic-catalog-001:topic:topic-001`, and `synthetic-catalog-001:question:question-001-001`. Freeze this mapping strategy before persistence and use the same mapping on every retry.

Alternatively, persist an external-ID mapping table with a unique key `(catalog scope, entity kind, external ID)` and a UUID value. Either strategy must scope IDs by entity type and catalog so `topic-001` cannot be confused with an identifier from another source. The current models have UUID primary keys and no external-ID columns, so the importer must explicitly provide the derived UUIDs or use a mapping table; their `uuid4` defaults are not stable across runs.

## Question-topic relationship design

Create one `question_topics` association for each table row above. In this initial catalog, each question has exactly one topic. The existing many-to-many table supports this without changing the schema and leaves room for a future catalog to associate one question with multiple topics. The CSV’s observed question/topic pair is the pair to preserve; do not infer extra topic links.

## Difficulty consistency requirements

`Question.difficulty` is the canonical catalog value, not a per-response value. Before persistence, group CSV rows by catalog-scoped `question_id` and require that all rows agree with the value in this table. Compare normalized decimal text values: strip insignificant trailing zeros, preserve all other precision, and do not round. Reject conflicts; never choose a value based on row order. Also verify that the associated question code maps to the expected topic. The current inspected file had zero difficulty conflicts and zero question-to-topic conflicts.

## Synthetic-data limitations

- IDs and difficulty values are generated fixture values, not sourced curriculum metadata or calibrated item difficulty.
- Topic labels carry no subject-matter meaning; no real instructional sequence, prerequisite graph, or learning objective is represented.
- The question prompt is a neutral required-field placeholder, not question content. No answer keys or response rows are defined by this catalog document.
- Generator output is sampled with replacement. The inspected default output happened to include all forty question IDs; a smaller or differently configured output may not include every catalog item.
- Synthetic records and catalog rows must remain visibly labeled and must not be presented as real students, real questions, or research evidence.

## Future extension to real subjects and curriculum topics

Add real subjects and topics under their canonical source identifiers, with source-specific names, descriptions, citations, license terms, and provenance. Keep their external-ID scope separate from this synthetic catalog. Do not rename synthetic IDs or repurpose synthetic UUID mappings. A real question should only be marked non-synthetic when its source and permitted use are documented. If a source revises a question or its difficulty, preserve the source version and define an explicit versioning/history policy rather than silently overwriting the synthetic catalog values.

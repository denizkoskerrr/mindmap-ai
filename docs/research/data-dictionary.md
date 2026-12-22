# Interaction data dictionary

## Portable CSV interaction format

The same explicit, flat event schema is used for generator output and ingested CSV input. Database normalization is applied separately when events are persisted.

| Field | Type | Meaning / constraints |
| --- | --- | --- |
| `student_id` | string | Stable pseudonymous student identifier within a dataset; required, non-empty. |
| `session_id` | string | Session identifier associated with the student; required, non-empty. |
| `topic_id` | string | Topic identifier; required, non-empty. |
| `question_id` | string | Question identifier; required, non-empty. |
| `difficulty` | float | Normalized difficulty from 0 through 1. This is an input annotation, not an estimated model parameter. |
| `is_correct` | boolean | Whether the recorded response was correct. |
| `response_time_ms` | integer | Elapsed response time in milliseconds; zero or greater. |
| `responded_at` | ISO 8601 datetime | Timestamp of the response event. Preserve source timezone information where available. |
| `is_synthetic` | boolean | Required record-level label. Dataset provenance must agree with every row. |

Unknown and missing columns fail validation. Null values are not accepted for required event fields. Raw input is archived by content hash after full validation; processed output uses the schema's fixed column order, UTF-8 encoding, and LF line endings. Re-running ingestion on identical input and provenance produces the same processed CSV bytes.

## Relational model

See [data-model.md](../architecture/data-model.md) for table definitions and keys. The `DatasetProvenance` JSON sidecar contains `dataset_name`, `source`, `license`, `version`, an optional `retrieved_at`, `is_synthetic`, the input SHA-256, and the processing version. Retrieval time is omitted for generated data. Provenance is metadata and must be retained with any copied or transformed artifact.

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

The migration has not been applied by this project setup; a reachable PostgreSQL database is required to apply it. Offline SQL can be inspected with `alembic -c backend/alembic.ini upgrade head --sql`.

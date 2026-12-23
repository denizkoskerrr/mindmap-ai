# MindMap AI MVP Architecture

**Status:** Proposed target architecture based on the current repository. It records boundaries for an initial useful product slice; it does not claim those services or APIs have already been implemented.

## Current implementation

- Backend: Python 3.12, FastAPI, SQLAlchemy, and PostgreSQL configuration. The API currently exposes only `GET /api/v1/health`.
- Data foundation: normalized models for users, subjects, topics, questions, study sessions, responses, knowledge-state snapshots, datasets, imports, and external identities. Dataset import is a CLI flow.
- Frontend: React, TypeScript, and Vite. The current page checks API health; there is no learner dashboard or prediction UI.
- Research: no Logistic Regression, BKT, recommendation service, or optimizer is implemented. The neutral synthetic data is explicitly synthetic and does not model student learning progression.

## Architecture choice

Use a **modular monolith** for the first product slice: one backend deployment with clear domain modules and one REST API, backed by PostgreSQL. It keeps a small project operationally simple while preserving boundaries that can be tested and scaled separately if evidence later requires it. Keep the web app and API independent so a future mobile client can consume the same documented API.

```mermaid
flowchart LR
  Web[React web client]
  Mobile[Future mobile client]
  API[FastAPI REST boundary]
  Catalog[Catalog and interaction services]
  Graph[Knowledge graph service]
  Prediction[Prediction service]
  Recommendation[Recommendation service]
  Optimizer[Study-plan optimizer]
  DB[(PostgreSQL)]
  Experiments[Offline experiments and model artifacts]

  Web --> API
  Mobile -. future .-> API
  API --> Catalog
  API --> Graph
  API --> Prediction
  API --> Recommendation
  Recommendation --> Prediction
  Recommendation --> Graph
  Recommendation --> Optimizer
  Catalog --> DB
  Graph --> DB
  Prediction --> DB
  Recommendation --> DB
  Experiments -. versioned model artifact .-> Prediction
```

## Responsibilities and boundaries

| Component | Responsibility | Must not own |
| --- | --- | --- |
| API routes | Authentication/authorization checks when introduced, request validation, service invocation, response schemas, HTTP status mapping. | Model fitting, graph traversal policy, recommendation rules, or optimization internals. |
| Catalog and interaction services | Read reviewed content; persist a learner response and its event metadata; preserve dataset and question-topic provenance. | Knowledge mastery inference. |
| Knowledge graph service | Load and validate a versioned topic hierarchy and reviewed prerequisite relationships; answer graph queries. | Student response persistence or deciding which study plan to recommend. |
| Prediction service | Produce pre-response correctness probabilities or dated KC/topic-level knowledge estimates using a named model/version and permitted history; attach target and artifact lineage. | Choosing study actions or changing catalog relationships. |
| Recommendation service | Combine explicit user goals, prediction outputs, graph context, and product rules into ranked study candidates; return reasons and provenance. | Hiding an independent mastery model or treating association as a causal prerequisite. |
| Optimizer | Select a feasible study sequence given candidate activities, time budget, prerequisites, and constraints. | Generating candidate learning content or fitting a predictive model. |
| Offline experiments | Train/evaluate baselines and BKT with reproducible splits, configuration, metrics, and model artifact provenance. | Serving user requests directly or silently using production records as labels. |

Keep these as small Python packages/modules in the existing backend rather than introducing separate services or queues before they are needed. Training and online inference may have different runtime needs later; that is a measured scaling decision.

## Interaction and prediction timeline

The learner-facing workflow must preserve this order:

1. **Question selected and presented.** The client and catalog identify the item before the learner answers.
2. **Pre-response prediction generated.** The client requests an estimate for that presented question. The prediction service uses only history and metadata available before this attempt; it must not receive or infer the answer that will become the target. The probability is for observed response correctness, not a direct mastery label.
3. **Learner submits an answer.** The UI captures the attempt under the product's declared target semantics (provisionally, first-attempt correctness may be selected for TYT).
4. **Response event persisted.** The interaction service validates and stores the observed event and its source/target metadata through the caller-owned transaction.
5. **Knowledge state updated.** After successful persistence, the active stateful model (such as BKT) incorporates the new event. A stateless baseline may instead recompute features from persisted history; it must not claim a BKT state update. Response persistence and state updating have separate success statuses: once persistence is acknowledged, a later state-update failure must never roll back or remove that response.
6. **Next prediction becomes available.** The next question can be scored only after the previous response and any required state update are available. A prediction returned after step 4 is for a later question, not a retroactive prediction of the just-answered item.

### API and frontend responsibilities

The API exposes separate, typed responsibilities for catalog/question selection, pre-response prediction, response submission, and post-persistence state refresh. The prediction request contains learner/session context, question ID, and the relevant catalog/model/target versions; it does not contain the response outcome or current response time. The response endpoint persists one event and then signals/returns the outcome of state updating according to the chosen transaction design. Errors must not make the UI treat an unpersisted response as available history.

The React workflow presents an item and requests its prediction before the answer, but prediction availability must not gate answer submission. It submits the answer once, waits for the response persistence result and state-update status, then requests or presents the next item. If prediction fails, the answer control remains usable and the UI identifies the estimate as unavailable. If response persistence fails, the UI clearly says the answer was not saved. If persistence succeeds but state updating fails, the UI confirms the answer was saved and separately marks the knowledge estimate as delayed or unavailable. The current API and frontend implement only health checking; these are future responsibilities, not existing endpoints.

### Post-persistence failure and retry contract

Persistence success is acknowledged only after the response event is durable in its transaction. A later knowledge-state update runs against that durable event and cannot roll back or delete it. The API reports `response_persisted` separately from a knowledge-state status such as `updated` or `retryable_failure`; HTTP representation is left for the API contract.

Retry the **state update**, not response submission, using the stable persisted response ID and model version. The state updater must use an idempotency identity scoped to the response, model version, and KC (for a multi-KC method, one identity per response/KC application). It atomically records successful application with the corresponding state transition. A retry that finds the application recorded returns the prior success without applying the response again; a failed attempt leaves no success record and can be retried. State update must consume the persisted event rather than accepting a second copy of its answer as a new event.

The current schema has no explicit per-response/model/KC application marker. Before implementing incremental BKT state updates, choose a durable way to enforce this contract or use deterministic state reconstruction from the canonical persisted response history. That storage/replay choice is unresolved here; no queue, migration, or code is introduced by this document.

For the first BKT evaluation, use questions mapped to exactly one verified KC. Preserve multi-topic and multi-KC responses in data, but do not include multi-KC events in the primary BKT metric. Compare BKT to Logistic Regression on this same single-KC event subset; a Logistic Regression run with multi-hot topic/KC features over a broader event set is a separate analysis. Report total, single-KC, multi-KC, included, and excluded event counts per split and overall, with exclusions reconciled to totals.

## Persistence and API direction

Use existing PostgreSQL models as the source for normalized catalogs and observed events. `StudentResponse` is an observation; `KnowledgeState` is an estimate snapshot currently keyed by topic. A curriculum topic, subtopic, and Knowledge Component (KC) are distinct concepts; topic-to-KC granularity is provisional, and a curriculum topic need not equal one BKT state. `Topic.parent_id` represents hierarchy and `question_topics` represents question-to-topic assessment mapping. There is no current KC entity/question-to-KC association or persisted prerequisite-edge model. Keep the initial reviewed prerequisite graph as a versioned source-controlled artifact and resolve KC identities/mappings before claiming BKT states are curriculum-topic states. Add database support only after those contracts and query needs are established.

Keep API contracts resource-oriented and client-neutral. Likely capability groups are:

- read subject/topic catalog and reviewed graph version;
- record a learner response;
- retrieve a prediction or topic estimate with model/version metadata;
- request a study-plan recommendation with reasons.

These are capability proposals, not committed endpoint paths. The current route set is only health. Add routes incrementally with typed Pydantic request/response schemas, documented error cases, and authorization boundaries. Do not tie the API to React component shapes.

## Explainability and scientific controls

- Every estimate must be traceable to a model version and artifact digest, training dataset/release and manifest hashes, dataset license class/terms, target-definition version, training configuration and code revision, graph/catalog version, feature/split definition, and prediction timestamp.
- Keep research and product artifacts isolated by dataset/license class. Record a scoped commercial-use eligibility review for each artifact before promotion. Deleting a restricted training dataset does not automatically make derived model artifacts eligible for commercial use.
- Return observable reasons such as recent relevant responses, topic mapping, and prerequisite constraints. Distinguish a model feature attribution from a causal explanation.
- Keep synthetic and real-data evaluations visibly separate. Do not market generated metrics as evidence of learner benefit.
- Evaluate recommendation utility separately from next-response prediction. A more accurate correctness predictor does not by itself demonstrate learning gain.
- Keep a simple prevalence baseline before Logistic Regression; compare BKT on the same held-out events and target.

## Non-goals for the first MVP slice

- Microservices, event streaming, Redis, model-serving infrastructure, or a feature store without demonstrated operational need.
- Deep Knowledge Tracing before enough appropriate sequence data and an evaluation reason exist.
- Automatic graph-edge inference from the current synthetic catalog.
- Mobile UI implementation; the shared REST API is the mobile preparation.
- Copying copyrighted TYT items without permission or a licensed source.

## Open decisions

1. Authentication provider, learner identity, consent, and privacy/retention policy.
2. Product target semantics, including the first-attempt, hint, and retry policy, and source-specific research target definitions.
3. KC granularity and whether separate KC persistence is needed beyond the current topic-keyed `KnowledgeState`.
4. Storage and release policy for training artifacts, particularly when source data is non-commercial, and artifact-specific commercial eligibility review.
5. Whether prerequisite edges need queryable database persistence or can remain in a versioned graph artifact for the first product slice.
6. Cold-start behavior and how missing topic/question metadata is represented.
7. What recommendation explanation is understandable and useful to learners and educators.
8. Which durable idempotency marker or deterministic replay strategy will make post-persistence state-update retries safe with the current schema.

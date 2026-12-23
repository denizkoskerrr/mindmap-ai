# Curriculum-Independent, Multi-Subject Platform Architecture

**Status:** Architecture proposal for review only. It describes future domain boundaries and migration direction; it does not claim the proposed entities, relationships, versioning, or APIs are implemented or academically approved. No curriculum data, question mapping, KC definition, or prerequisite edge is approved by this document.

## 1. Executive summary

MindMap AI should keep the learner interaction platform independent from any one curriculum or examination system. `Subject` remains the reusable academic domain. Curriculum editions, source-defined nodes and outcomes, question crosswalks, KC definitions, graph releases, and model artifacts are versioned records that sit beside that shared core.

The recommended direction is an additive modular monolith:

- Keep users, study sessions, questions, and response events as shared platform concepts.
- Treat a curriculum as a source/framework identity and a curriculum version as an immutable published or reviewed edition. A curriculum version can include several subjects; the same subject can occur in several curriculum versions.
- Represent curriculum hierarchy as version-scoped `CurriculumNode` records that preserve the source's own node kinds and order. Do not require every system to use the same grade → topic → outcome structure.
- Keep learning outcomes as sourced statements. Link them to nodes and map them to KCs with explicit evidence; do not equate an outcome with a KC.
- Keep a stable, subject-scoped KC identity separate from its immutable definition versions. A KC can be aligned to multiple outcomes and a question can map to several KCs.
- Version question content and mappings. Freeze a `QuestionMappingSetVersion` and `KnowledgeGraphRelease` so evaluation runs can reproduce the exact curriculum, mapping, KC-definition, and model choices.
- Keep curriculum hierarchy/order, prerequisite edges, and conceptual relationships distinct.
- Keep historical interaction events as one observation per attempt. Mapping a response to several KCs never duplicates the `StudentResponse` row.

This design can carry the unchanged six TYT Mathematics prototype IDs as project-facing legacy/topic identifiers. Repository inspection found these IDs in documentation, not in backend code or the synthetic catalog. The current synthetic identifiers (`SYNTH-MATH-001`, `topic-001`–`topic-008`, and `question-001-001`–`question-008-005`) remain synthetic-only and acquire no curriculum meaning.

**2027 scope caution:** TYT is an examination context, not by itself a curriculum edition. The repository's 2027 TYT taxonomy is documented as a project working taxonomy and is not independently reverified from its source file in this review. The first product may target the 2027 TYT cycle, but the system must not represent that working taxonomy as an official curriculum version without a source and review decision.

## 2. Design goals and non-goals

### Goals

- Reuse interaction, prediction, provenance, and experiment infrastructure across mathematics, physics, chemistry, biology, Turkish, and later subjects.
- Preserve the source identity, version, wording, structure, and provenance of each curriculum and examination context.
- Permit several curriculum versions for one subject to coexist, including transition periods and different examination contexts.
- Preserve different pedagogical structures without forcing every subject into one hierarchy or KC type system.
- Keep historical responses, predictions, and evaluations reproducible when question content, mappings, KCs, or models change.
- Maintain compatibility with current topic filters, synthetic records, and local demo routes while new versioned catalog paths are introduced.
- Keep curriculum mapping, KC mapping, and prerequisite approval evidence explicit and reviewable.

### Non-goals

- Implementing models, schema, migrations, APIs, curriculum content, or a KC inventory in this task.
- Selecting or downloading a real dataset, accepting terms, or inferring permissions.
- Treating the 2018 grades 9–10 inventory, the separate 2026 common-outcomes publication, or the 2027 project taxonomy as interchangeable sources.
- Treating curriculum order, a topic hierarchy, or source-provided skill labels as learner prerequisites or KCs by default.
- Replacing the six prototype IDs or assigning meaning to synthetic topic/question IDs.
- Splitting the backend into one service per subject or curriculum.

## 3. Repository findings

The following statements come from the inspected models, schemas, routes, services, migrations, and documentation, not from a database query. No database was inspected or changed for this proposal.

### Existing reusable, curriculum-independent structures

- `User` is not tied to a subject or curriculum. `StudySession` belongs to one user, and `StudentResponse` belongs to one study session and one question. This is a useful shared event shape across subjects.
- `Question` is subject-owned and `question_topics` is a many-to-many association. A single response remains linked to one question regardless of how many topic labels are attached.
- `Dataset`, `DatasetImport`, and `ExternalIdentity` preserve dataset keys, source/license/version, raw and processed hashes, manifest snapshots, import row counts, and exact dataset-scoped external IDs. The response row has optional `dataset_import_id` and `source_row_number` lineage.
- Synthetic markers exist on learners, catalog records, sessions, responses, and knowledge-state rows. Synthetic records must continue to be identifiable independently of curriculum scope.
- UUID primary keys and dataset-scoped UUIDv5 identity resolution support stable imports. `ExternalIdentity.internal_id` is polymorphic and has no foreign key; its current allowed entity types are `subject`, `topic`, `question`, `student`, and `session`.
- The current `ExternalIdentity` check constraint does not include curricula, curriculum nodes, outcomes, or KCs. If a future curriculum-source importer needs those external identities, explicitly design a source-identity policy and migrate the supported types/constraints (or add a dedicated source mapping); do not rely on the current list implicitly.
- The demo routes use the shared question/session/response models. `GET /api/v1/questions` can filter by a current topic ID; development-only demo routes create sessions, submit server-graded answers, and return response history. They do not accept a curriculum version or graph release.

### Current structures that are not curriculum-versioned

- `Subject.code` is globally unique and `Subject` has no curriculum or version foreign key. This can remain the canonical academic subject; it should not be overloaded to mean “mathematics in one MEB edition.”
- `Topic` has one required subject, one optional `parent_id`, and a code unique within the subject. `parent_id` represents a simple hierarchy. The current FK does not enforce that a parent belongs to the same subject.
- `question_topics` has only `(question_id, topic_id)` as its composite primary key. It has no curriculum-version, source, review, mapping status, or history, and the association does not enforce that the question and topic have the same subject. It is a product/catalog relation, not a versioned curriculum crosswalk.
- `Question` stores prompt, normalized float difficulty, answer key, and optional A–E option texts on the current row. There is no immutable question-content revision. A later edit could therefore change what the current row says about an older response unless content versioning is added.
- `KnowledgeState` is keyed by `(user_id, topic_id)` fields plus probability, timestamp, and free-text-like `method`. It has no KC definition, model-version, graph-release, input-event, or evaluation-run reference. The ORM does not define a uniqueness constraint for a single state snapshot. It is not a BKT implementation and must not be interpreted as a KC state.
- `StudentResponse` does not store curriculum version, mapping release, question-content version, target-definition version, or a prediction/model reference. The user is obtained through its session. Imported response rows and live demo attempts have different idempotency fields, and both remain one event per response attempt.
- API request/response schemas expose subject and topic IDs but not curriculum version, curriculum node, mapping-set version, KC, or graph release. They do not expose the answer key in public question presentation.

### Verified compatibility details and documentation drift

- The six IDs `tyt-math-foundations`, `tyt-math-place-value`, `tyt-math-divisibility`, `tyt-math-rational-numbers`, `tyt-math-exponents-radicals`, and `tyt-math-equations-inequalities` are present in the curriculum documentation. A repository search found no occurrences in backend/frontend/test code. Treat them as fixed prototype identifiers to preserve, not as verified persisted database rows.
- The synthetic catalog code defines one synthetic subject, eight neutral topic IDs, forty placeholder questions, and one question-topic link per question. Its labels explicitly carry no curriculum meaning. The three local demo fixtures resolve the synthetic subject and do not assign curriculum topics.
- The six migration files in the repository end at revision `20261223_0006`. This is the repository migration head only; it does not establish the migration state of any database.
- `docs/architecture/mvp-architecture.md` describes the then-current API as health-only, while inspected code now also contains the question catalog and development-only demo session/response routes. This proposal records the code that exists and flags the older paragraph as documentation drift. No existing document is edited in this task.
- `docs/architecture/mindmap-ai-2026-tyt-mathematics-knowledge-graph-spec.md` exists but is empty. The 2027 working taxonomy is therefore treated only at the level and caveats documented in `tyt-mathematics-knowledge-graph.md`; it was not independently source-reconciled here.

## 4. Recommended conceptual domain model

### 4.1 Shared platform core

| Concept | Recommended responsibility | Cardinality and boundary |
| --- | --- | --- |
| `Subject` | Stable academic domain identity such as mathematics, physics, chemistry, biology, or Turkish. | One subject has many questions, KCs, and curriculum-version memberships. A subject can occur in many curriculum versions. The identity is curriculum-independent. |
| `Question` | Stable logical item identity, including its current subject and stable code. | One logical question has zero or more immutable content versions. The current subject ownership remains the initial compatibility rule. Cross-disciplinary item ownership is an open policy, not solved by duplicating the item. |
| `QuestionContentVersion` | Immutable presented content: prompt, options, difficulty metadata, answer key where permitted, source/license, and a content digest. | One `Question` has many revisions. Mapping records refer to an exact revision. New response events must identify the version actually presented. Existing responses remain marked legacy/unversioned if that cannot be reconstructed. |
| `User`, `StudySession`, `StudentResponse` | Shared learner and observed-event infrastructure. `StudentResponse` is the canonical one-attempt observation. | A user has many sessions; a session has many responses; each response references one logical question and, for new flows, its exact content version. Subject/curriculum interpretation is joined through the question and a pinned mapping release. |
| `Dataset`, `DatasetImport`, `ExternalIdentity` | Preserve dataset/release provenance and source identifiers for imported observations and catalog data. | Keep the existing entities for interaction imports. Do not treat a dataset key as a curriculum-version key. |

`Subject` is the common domain boundary; it is not an educational taxonomy. Curriculum/assessment scope belongs in the versioned content layer below. A single study session is not intrinsically one subject: questions in one session can carry their own subject and pinned presentation context if the product later supports mixed-subject study.

### 4.2 Curriculum and examination context

| Concept | Recommended responsibility | Cardinality and boundary |
| --- | --- | --- |
| `Curriculum` | Stable identity of a curriculum framework/source family, including authority and provenance. | One curriculum has many immutable versions. It is not an exam system. |
| `CurriculumVersion` | Exact source edition, publication, scope, effective/applicability notes, language, source hash/citation, and review status. | A curriculum version includes one or more subjects through `CurriculumVersionSubject`; each subject can occur in many versions. Multiple versions may be active in product configuration at once. “Active” is contextual, not a global single-current flag. |
| `CurriculumVersionSubject` | Associates a canonical subject with one curriculum version and can preserve source-specific subject label/code. | Many-to-many between curriculum versions and canonical subjects. It prevents a source-specific subject label from creating a duplicate platform subject. |
| `CurriculumNode` | Version-scoped source hierarchy nodes with preserved source code/title/order and a source-declared `node_kind` such as grade, learning area, unit, topic, or subtopic. | One node has zero or one parent and many children within the same version and subject. Do not force one universal tree vocabulary. Preserve source ordering as `curriculum_order`. |
| `LearningOutcome` | A versioned, sourced statement/code with exact source reference, normalized summary, original language/text policy, and scope notes. | Each outcome has an explicit scope through exactly one `CurriculumVersionSubject` membership; outcomes therefore cannot be ambiguous in a multi-subject curriculum version. A node may have zero or many outcomes through an explicit node-outcome link, and the node and outcome must share the same version and subject scope. If the source has one cross-subject statement, preserve its shared source reference while creating separately scoped outcome records; do not silently assign it to every subject. One outcome can inform several KCs. It is not automatically a KC. |
| `ExaminationSystem` / `AssessmentCycle` (optional context) | Identify a distinct exam system and a specific cycle/blueprint, such as a TYT examination year. | Separate from `Curriculum`. An exam cycle may reference one or more curriculum versions and has its own source/review status. Do not infer curriculum content from the exam name. Defer storage until exam-context queries are required. |

Use source-preserving node types and optional source-specific metadata rather than hard-coding one national curriculum hierarchy. A curriculum node parent relationship means containment/order only. Prerequisites are separate edges between KCs.

The `Türkiye Yüzyılı Maarif Modeli` should be represented as a curriculum identity and its verified publication versions. TYT 2027 belongs first to an examination-cycle/product target context. The project's 2027 working taxonomy can be held as a project-authored taxonomy source with explicit `working`, `needs_review`, and provenance fields; it must not be silently promoted to an official `CurriculumVersion`.

### 4.3 Concepts and Knowledge Components

| Concept | Recommended responsibility | Cardinality and boundary |
| --- | --- | --- |
| `DomainConcept` (general name instead of `MathematicalConcept`) | Optional subject-scoped mathematical/scientific/linguistic idea or representation that helps navigate reused concepts. | A domain concept can relate to many outcomes and KCs; it is not a learner-state variable. Do not require this extra entity until search, explanations, or graph queries use it. A minimal first implementation may keep concept terms/evidence in versioned source artifacts. |
| `KnowledgeComponent` | Stable identity for a proposed acquired unit of knowledge or cognitive function within a subject. | One identity has many definition versions. Keep it subject-scoped initially; do not merge cross-subject components just because names sound similar. Cross-subject equivalence requires explicit review/crosswalk. |
| `KnowledgeComponentDefinitionVersion` | Immutable name, definition, include/exclude boundary, assessable evidence, aliases, subject profile, source alignment, and review state. | Each version belongs to one KC identity. A definition may map to many learning outcomes. A major boundary change produces a new version; a real split/merge creates new identities and explicit supersession links rather than rewriting history. |
| `KCOutcomeAlignment` | Evidence-bearing many-to-many alignment between a KC definition version and one or more learning outcomes. | Zero or many alignments per KC/outcome. An alignment is not equivalence and does not imply a prerequisite. Store review/provenance and confidence separately from source outcome text. |

The common KC envelope should require only a stable identity, subject, versioned definition/boundary, assessment interpretation, provenance, and review state. It should not require all domains to share the same `component_type`, error taxonomy, or learning process. If a later subject has specific structure (for example, reading inference or a physics representation skill), add a validated typed extension only when a concrete workflow needs it. Do not start with per-subject backends or an unbounded generic JSON ontology.

### 4.4 Question mappings and graph releases

Use immutable mapping rows grouped into an immutable mapping-set version. A mapping set is scoped to one subject and, when curriculum mappings are included, one exact `CurriculumVersion`. Multiple mapping sets for different curriculum versions can point to the same logical question and reuse KC identities/definition versions where evidence supports that reuse.

| Concept | Recommended responsibility | Cardinality and boundary |
| --- | --- | --- |
| `QuestionCurriculumMapping` | Relates an exact `QuestionContentVersion` to a `CurriculumNode` and/or `LearningOutcome` in one curriculum-version context. | Many-to-many and versioned. A question can be unmapped, map to multiple nodes/outcomes, and have different mappings under different curriculum versions. Enforce exactly one target kind per row, and require the item, node/outcome, subject, and mapping-set version to agree on scope. Keep source evidence, rationale, relation role, confidence, status, reviewer, and mapping-set version. |
| `QuestionKnowledgeComponentMapping` | Relates an exact question content version to an exact KC definition version, with role such as `required` or `supporting`. | Many-to-many and release-bound. Do not treat contextual/supporting relations as required Q-matrix entries. Keep proposed/reviewed status, rationale, evidence, confidence, reviewer/date, and version. |
| `QuestionMappingSetVersion` | Immutable bundle/version of question-to-curriculum and question-to-KC mapping records for one subject/context. | A new mapping set is created when a mapping changes; prior versions remain readable. It includes mapping schema version, source artifacts/hashes, review ownership, and a digest. A mapping-set version may be referenced by multiple graph releases. |
| `KnowledgeGraphRelease` | Immutable, reproducible release of a subject-scoped graph: exact KC definition versions, relationship rows, one mapping-set version, source/curriculum context, review records, and content digest. | Each release references exactly one mapping-set version; the same mapping set can be reused by multiple releases when only graph membership or relationship content changes. Recommended first rule: one release targets one subject and at most one curriculum version (or explicitly no curriculum). Separate releases can coexist. If a later use case needs a single release spanning several curricula, make that a deliberate versioned contract rather than implicit mixing. Draft/in-review/released/retired status is distinct from mapping cardinality. |

For each question content version in a mapping set, keep three distinct dimensions independent:

- **Curriculum-mapping review state:** `unmapped`, `proposed`, `needs_review`, or `reviewed`, derived only from the question-to-node/outcome mapping records. Individual records use `proposed`, `needs_review`, `approved`, or `rejected`.
- **KC-mapping review state:** `unmapped`, `proposed`, `needs_review`, or `reviewed`, derived only from the question-to-KC mapping records. Individual records use `proposed`, `needs_review`, `approved`, or `rejected`.
- **KC cardinality:** `zero`, `single`, `multiple`, or `unknown`. In an unreviewed map this is provisional; in a reviewed map it counts distinct approved required KCs. A rejected relation does not make other valid relations disappear.

Primary BKT eligibility is derived, never stored as a vague manual tag: the event target/order are valid, KC-mapping review state is `reviewed`, KC cardinality is `single`, and exact item/release history is available. Curriculum-mapping review does not imply KC-mapping review or determine BKT eligibility. An unresolved KC map can coexist with provisional multiple cardinality. Preserve and report all three dimensions separately; cross-tab KC-mapping review state with KC cardinality, and report curriculum-mapping review independently. Keep every response as one event, and report included/excluded counts with one primary exclusion reason so included plus excluded reconciles to total.

### 4.5 Prerequisites and conceptual relationships

Represent two separate relation families:

- `KnowledgeComponentPrerequisite` is a directed claim that KC A is required before KC B for a specified learning purpose. The edge is bound to exact KC definition versions and a graph release. It stores source/target, rationale, evidence, confidence rubric, review state, reviewer, and date. Inferred edges remain `needs_review`; an educator-approved edge is distinct from source-documented dependency and from curriculum order.
- `ConceptualRelationship` connects KCs (or optional `DomainConcept` records) with an explicit semantic relation such as shared representation, analogy, or related procedure. Direction/symmetry is declared per relation type. It does not become a prerequisite unless a separate prerequisite edge is justified and reviewed.

The 2018 source order, the five prototype prerequisite hypotheses, and the 2027 working taxonomy edges are independent evidence objects. Do not collapse their counts or write them into `Topic.parent_id`.

## 5. Multi-subject and multiple-curriculum behavior

### Subject-aware shared services

The shared backend remains one modular monolith. Common services operate on stable IDs and contracts: catalog retrieval, event persistence, dataset provenance, version resolution, model execution interfaces, experiment tracking, and recommendation orchestration. A subject-aware registry can supply subject-specific features or interpretation without copying user/session/response services.

Examples of different content without different backends:

- Mathematics KC definitions may describe procedures, symbolic transformations, representations, or problem-solving strategies.
- Physics definitions may distinguish conceptual interpretation, diagram/representation use, and mathematical application.
- Turkish definitions may cover text interpretation, inference, grammar, or evidence integration.

These are illustrative families, not an approved common taxonomy. The common data contract versions a definition and its evidence; subject-specific logic owns feature extraction and explanatory phrasing. A physics or language KC should not be forced into a mathematics-specific field set. A shared algorithm interface may accept a feature/state adapter; it must not assume all subjects use BKT or the same input semantics.

### Multiple versions active at once

Each curriculum version is immutable and can have its own status/effective dates and product availability. Multiple versions may be simultaneously selectable for a cohort or analysis. A new curriculum version creates new nodes/outcomes and mappings; it does not rename or overwrite an older version. A question can therefore have different `QuestionCurriculumMapping` records for two curriculum versions while retaining one logical question identity and one exact content revision.

For example, a 2027 TYT-target release and a later Türkiye Yüzyılı Maarif Modeli release can coexist. This is a versioning example only; it does not assert that the repository currently has an approved TYT 2027 curriculum, official crosswalk, or question bank.

### Curricula covering the same subject

Use the canonical `Subject` row and versioned `CurriculumVersionSubject` memberships. Curriculum-specific Turkish labels/codes stay on the membership, node, or source record. Do not create multiple platform subjects named “Mathematics 2018” and “Mathematics 2027” solely to represent curriculum versions. If a framework genuinely defines a distinct subject domain, represent that source distinction explicitly and crosswalk only after review.

## 6. Historical consistency and reproducible evaluations

### Required immutable references

Every offline `EvaluationRun` should pin the following exact identifiers or immutable digests, in addition to the dataset/target/split metadata:

| Pinned input | Why it must be frozen |
| --- | --- |
| Curriculum version | Names the source framework/edition used for curriculum mappings; may be explicitly absent for a curriculum-independent analysis. |
| Question mapping-set version | Preserves the exact question-to-curriculum and question-to-KC judgments used. |
| KC definition-version set | Fixes the learner-state meaning and boundaries. |
| Knowledge graph release | Fixes relationship, review, mapping, and source-artifact snapshot. |
| Question content version(s) | Fixes the exact item shown/assessed and supports version-accurate item metadata. |
| Model version/artifact digest | Fixes the algorithm implementation and fitted parameters. |
| Dataset release/import IDs and hashes | Fixes the training/evaluation observations and provenance. |
| Target, feature, preprocessing, split, and configuration versions | Fixes the event label and all decisions that affect metrics. |

The graph release should reference the exact mapping set and KC definition versions. An evaluation manifest should nevertheless record the resolved IDs/digests explicitly for audit. Historical responses must never be silently reclassified with the latest graph. When the exact historical question version or graph release is unavailable, keep the response event, mark the interpretation unavailable/unknown, and exclude it from the primary BKT evaluation rather than inventing a backfill.

### Question and response versioning

Keep `Question` as stable logical identity and add immutable content versions before content editing is allowed in a version-aware flow. The served API should identify the exact `QuestionContentVersion`; on response submission the server validates and records the version actually presented rather than trusting arbitrary client metadata. If a graph release was used for pre-response prediction, the prediction record/context should retain that release and model version. A response remains one row and may reference the prediction/context record; it is not copied for curriculum or KC interpretations.

Existing `StudentResponse` rows only point to `Question.id`, not to a revision. A migration-time snapshot of current question fields cannot prove what an earlier learner saw if historical edits were not recorded. Existing rows must remain intact and be marked as legacy/unversioned unless source lineage proves the exact version. Do not falsely backfill exact historical item context.

### Model versions and knowledge states

Add conceptual `ModelVersion`/artifact lineage and `EvaluationRun` records before making comparative product claims. Each model version records family (for example, LR or BKT), implementation/code revision, configuration and seed, artifact digest, training dataset/release and license class, preprocessing/target versions, graph release, and artifact-specific commercial-use review. Deleting restricted data does not by itself make a derived artifact eligible for commercial use; preserve review lineage as required by the data strategy.

The current topic-keyed `KnowledgeState` cannot safely serve as a cross-subject/versioned model state. Recommended future behavior is an append-only `KnowledgeStateEstimate` keyed by learner, exact `KnowledgeComponentDefinitionVersion`, model version, and an explicit history cutoff/response or snapshot identity. Store estimate time and source context. A unique idempotency identity should prevent the same response/model/KC update from being applied twice. Keep the current topic-level rows as historical topic estimates; do not silently convert them to KC estimates. If a KC definition changes, recompute from allowed event history or record an explicit validated state transformation. Do not mutate an old estimate to make it appear to belong to a new model/definition.

`StudentResponse.is_correct`, a BKT latent mastery estimate, a predicted next-response probability, actual learning gain, study efficiency, and delayed retention remain different quantities. A more accurate predictor does not demonstrate learning improvement, and causal claims require an appropriate intervention design.

## 7. Knowledge-tracing and prediction compatibility

- **Logistic Regression baseline:** consumes the same version-resolved event and feature contract as the comparator. Subject-specific feature builders may contribute domain features while the core controls temporal ordering and leakage.
- **BKT:** runs over explicit, reviewed KC definitions. The primary evaluation includes only eligible events whose mapping state is `reviewed` and cardinality `single`, with valid source-specific target and event order. One response updates one KC state once.
- **Multi-KC:** preserve the response once in source data; record all reviewed/proposed KC links in the mapping release. Retain multi-KC events but exclude them from primary single-KC BKT. Do not create one pseudo-response per KC. Future multi-KC models are separate experiments and need a predeclared update/target rule.
- **Fair comparison:** LR and BKT head-to-head runs pin the same target definition, data release, temporal split, prediction time, question-content versions, mapping/graph release, and eligible event subset. A broader LR run is a separate analysis, not the direct comparator.
- **Coverage:** report total events, zero/single/multiple/unknown KC cardinality cross-tabbed by KC-mapping review state, the curriculum-mapping review state separately, reviewed single-KC events, included events, excluded events by one primary reason, and invalid/missing target/order counts. Included plus excluded must equal total. Keep synthetic software fixtures separate from learner evidence.
- **Subject-specific models:** the registry can later support BKT, LR, and justified multi-KC methods without requiring every subject to use the same model. Do not implement DKT or multi-KC algorithms in this design task.

## 8. Mermaid conceptual ER diagram

This diagram is a proposal, not an ORM reflection or migration plan. The `o|` response-to-question-version relation allows legacy rows without provable historical content versions; new version-aware response writes should require a version.

```mermaid
erDiagram
    SUBJECT ||--o{ QUESTION : scopes
    QUESTION ||--o{ QUESTION_CONTENT_VERSION : has
    USER ||--o{ STUDY_SESSION : owns
    STUDY_SESSION ||--o{ STUDENT_RESPONSE : records
    QUESTION ||--o{ STUDENT_RESPONSE : answers
    QUESTION_CONTENT_VERSION o|--o{ STUDENT_RESPONSE : was_presented_as
    DATASET ||--o{ DATASET_IMPORT : has
    DATASET_IMPORT o|--o{ STUDENT_RESPONSE : provenance
    DATASET ||--o{ EXTERNAL_IDENTITY : scopes

    CURRICULUM ||--|{ CURRICULUM_VERSION : versions
    CURRICULUM_VERSION ||--|{ CURRICULUM_VERSION_SUBJECT : includes
    SUBJECT ||--o{ CURRICULUM_VERSION_SUBJECT : participates_in
    CURRICULUM_VERSION_SUBJECT ||--o{ CURRICULUM_NODE : organizes
    CURRICULUM_NODE o|--o{ CURRICULUM_NODE : parent_of
    CURRICULUM_VERSION_SUBJECT ||--o{ LEARNING_OUTCOME : scopes
    CURRICULUM_NODE ||--o{ NODE_OUTCOME_LINK : references
    LEARNING_OUTCOME ||--o{ NODE_OUTCOME_LINK : placed_in

    SUBJECT ||--o{ DOMAIN_CONCEPT : scopes
    SUBJECT ||--o{ KNOWLEDGE_COMPONENT : scopes
    KNOWLEDGE_COMPONENT ||--|{ KC_DEFINITION_VERSION : defines
    KC_DEFINITION_VERSION ||--o{ KC_OUTCOME_ALIGNMENT : aligns
    LEARNING_OUTCOME ||--o{ KC_OUTCOME_ALIGNMENT : informs
    DOMAIN_CONCEPT o|--o{ KC_CONCEPT_ALIGNMENT : optional_link
    KC_DEFINITION_VERSION o|--o{ KC_CONCEPT_ALIGNMENT : describes

    CURRICULUM_VERSION o|--o{ QUESTION_MAPPING_SET_VERSION : context
    QUESTION_MAPPING_SET_VERSION ||--o{ KNOWLEDGE_GRAPH_RELEASE : reused_by
    KNOWLEDGE_GRAPH_RELEASE ||--o{ GRAPH_RELEASE_KC_DEFINITION : includes
    KC_DEFINITION_VERSION ||--o{ GRAPH_RELEASE_KC_DEFINITION : member_of
    QUESTION_MAPPING_SET_VERSION ||--o{ QUESTION_CURRICULUM_MAPPING : contains
    QUESTION_CONTENT_VERSION ||--o{ QUESTION_CURRICULUM_MAPPING : maps
    CURRICULUM_NODE o|--o{ QUESTION_CURRICULUM_MAPPING : target_node
    LEARNING_OUTCOME o|--o{ QUESTION_CURRICULUM_MAPPING : target_outcome
    QUESTION_MAPPING_SET_VERSION ||--o{ QUESTION_KC_MAPPING : contains
    QUESTION_CONTENT_VERSION ||--o{ QUESTION_KC_MAPPING : maps
    KC_DEFINITION_VERSION ||--o{ QUESTION_KC_MAPPING : assessed_component

    KNOWLEDGE_GRAPH_RELEASE ||--o{ KC_PREREQUISITE : releases
    KC_DEFINITION_VERSION ||--o{ KC_PREREQUISITE : prerequisite_source
    KC_DEFINITION_VERSION ||--o{ KC_PREREQUISITE : prerequisite_target
    KNOWLEDGE_GRAPH_RELEASE ||--o{ CONCEPTUAL_RELATIONSHIP : releases
    KC_DEFINITION_VERSION ||--o{ CONCEPTUAL_RELATIONSHIP : related_source
    KC_DEFINITION_VERSION ||--o{ CONCEPTUAL_RELATIONSHIP : related_target

    MODEL_VERSION ||--o{ MODEL_TRAINING_LINEAGE : trained_from
    DATASET_IMPORT ||--o{ MODEL_TRAINING_LINEAGE : training_input
    MODEL_VERSION ||--o{ EVALUATION_RUN : evaluated
    KNOWLEDGE_GRAPH_RELEASE ||--o{ EVALUATION_RUN : pinned_graph
    CURRICULUM_VERSION o|--o{ EVALUATION_RUN : pinned_curriculum
    USER ||--o{ KNOWLEDGE_STATE_ESTIMATE : estimated_for
    KC_DEFINITION_VERSION ||--o{ KNOWLEDGE_STATE_ESTIMATE : defines_state
    MODEL_VERSION ||--o{ KNOWLEDGE_STATE_ESTIMATE : produced_by
    STUDENT_RESPONSE o|--o{ KNOWLEDGE_STATE_ESTIMATE : history_cutoff
```

The optional `DomainConcept` and exam-context entities are deliberately not required for the first schema. Their use should be confirmed by concrete subject/navigation requirements.

## 9. Compatibility and migration strategy (future work only)

No migration is proposed or run here. When implementation is approved, prefer additive, reversible stages with checks against a disposable PostgreSQL database before touching any shared environment.

1. **Baseline audit and invariants.** Inventory actual `subjects`, `topics`, `questions`, `question_topics`, `student_responses`, `dataset_imports`, and demo records. Save counts and key/relationship checks. Confirm exact migration revision in the target DB separately; repository head `20261223_0006` is not evidence of DB state.
2. **Curriculum foundation.** Add `Curriculum`, immutable `CurriculumVersion`, `CurriculumVersionSubject`, version-scoped nodes, and sourced learning outcomes. Leave existing `Subject`, `Topic`, `Question`, response IDs and topic links untouched. Do not automatically assign the synthetic subject/topics/questions to a curriculum.
3. **Question versioning.** Add immutable `QuestionContentVersion`, then backfill one baseline snapshot per current question only as a snapshot of current stored fields. Mark it `legacy_snapshot`/historical fidelity unknown unless provenance proves it was exactly presented. Leave old response version FK nullable for such legacy rows; require the version for new version-aware submissions.
4. **Mapping sets and graph releases.** Add versioned question-to-curriculum/KC mappings and immutable graph releases. Do not convert `question_topics` into curriculum mappings. Any crosswalk from a prototype `Topic` or one of the six IDs to a curriculum node is a separately reviewed mapping with evidence, release, and status.
5. **KCs and relationships.** Add stable subject-scoped KC identity and definition versions, outcome alignments, and typed prerequisite/conceptual relationships. Preserve the six prototype IDs; do not use `topic-001` through `topic-008` as real curriculum IDs. No synthetic question content is reclassified as a real item.
6. **Knowledge states and model lineage.** Keep existing topic-level `knowledge_states` rows. Add a separate versioned KC estimate/model lineage path rather than changing the meaning of existing rows. Backfill only an explicitly reviewable representation; never assert a one-to-one topic/KC relation by migration.
7. **API rollout.** Keep existing `/api/v1/questions` topic filtering and local demo behavior working. Add version-aware reads/submission context additively or introduce a new API version if response semantics must change. Do not expose answer keys or let clients choose an untrusted curriculum/mapping/model version. The server resolves an allowed release and records it.
8. **Cutover only after parity review.** Dual-read and compare old/new catalog results, response counts, and mapping coverage. Preserve stable IDs and old routes until compatibility is verified. Retire legacy structures only in a separately reviewed migration after consumers and rollback needs are known.

### Existing six prototype and synthetic identities

The six `tyt-math-*` identifiers remain unchanged in the project topic/prototype namespace. They may later receive versioned crosswalk records to one or more `CurriculumNode`/`LearningOutcome` records, but no crosswalk is implied by the identifier. Repository search found no implementation records for the six IDs. If they are seeded later, preserve them as stable project identifiers and keep their relationship to source nodes in a reviewed mapping rather than mutating their codes.

The neutral synthetic subject (`SYNTH-MATH-001`), its `topic-001` through `topic-008`, forty `question-*` placeholders, imported responses, and three demo question fixtures retain their IDs, links, and `is_synthetic=true` semantics. They remain outside curriculum mappings unless a separate test-only mapping fixture is created and clearly labelled; they cannot be used as evidence for real KC definitions or model generalization. Dataset imports and physical CSV row identity stay governed by the existing import/idempotency constraints.

### Changes explicitly out of scope in this document

- **Documentation/design:** only this proposal and the paired ADR are created.
- **Future schema:** all entities in the diagram and any new constraints require a reviewed schema RFC and additive migration plan.
- **Future backfill:** no curriculum assignment, question revision, KC mapping, prerequisite approval, or state conversion is automatic. Legacy content fidelity must be labelled honestly.
- **Future API:** version-aware request/response fields, catalog filtering, prediction context, and authorization require separate contracts and compatibility review.

## 10. Trade-offs and open questions

### Important trade-offs

- **Source fidelity versus a uniform product tree:** keeping source-specific node kinds preserves meaning but requires clients to render more than one hierarchy. A universal `grade/topic/subtopic` schema is simpler initially but can misrepresent non-matching frameworks.
- **Stable logical question versus content revision:** immutable question versions protect historical interpretation and mapping validity but add version-resolution and storage work. Keeping editable fields only on `Question` is simpler but cannot reliably reproduce past item exposure.
- **One graph release per curriculum context versus one global multi-curriculum release:** per-subject/per-version releases make mappings and cardinality unambiguous; cross-framework research must compare pinned releases. A global bundle could simplify crosswalk inspection but risks mixing incompatible scopes.
- **Subject-scoped KCs versus shared cross-subject identity:** subject-scoped identities avoid accidental transfer of mastery. Truly shared competencies require an explicit equivalence/crosswalk decision and should not pool state automatically.
- **Explicit mapping/review history versus compact tags:** immutable mapping records support audit and reproducibility but increase curation workload. That cost is necessary for scientific claims about BKT eligibility and historical evaluation.
- **Additive compatibility versus eager cleanup:** retaining `Topic`/`question_topics` and current v1 APIs costs some duplicate navigation paths, but avoids relabeling historical synthetic/demo data or breaking clients.

### Open questions before implementation

1. Is there a source-backed official 2027 TYT curriculum representation, or is the initial scope only an exam-cycle target plus a project taxonomy?
2. Which official curriculum source/edition and cohort should the first product release target? How should 2018, the separate 2026 common-outcomes publication, a 2027 working taxonomy, and future Türkiye Yüzyılı Maarif Modeli versions be represented without false equivalence?
3. Should one `KnowledgeGraphRelease` always target one curriculum version, or does a concrete research task need a coordinated multi-curriculum bundle?
4. Which question-content versions can be stored and under what rights? How should legacy StudentResponse rows be excluded or used when exact presented content cannot be recovered?
5. What review roles, evidence rubric, confidence scale, and release process are required for curriculum, KC, and prerequisite mappings?
6. Does a first multi-subject product need a `DomainConcept` catalog, or can subject-specific concept terms stay in reviewed curriculum/KC metadata until a real navigation or recommendation use case exists?
7. Are there true cross-subject KCs, and what evidence would authorize identity sharing rather than a reviewed relationship/crosswalk?
8. Which state is persisted online: exact model version and graph release per response context, an immutable prediction record, or only evaluation-run metadata? The choice must preserve post-response idempotency and historical replay.
9. How should curriculum selection and changes be represented for a learner whose school curriculum, exam target, and optional study path differ?
10. What consent, privacy, retention, and production authentication controls must exist before real learner records are accepted? The demo identity is development-only.

## 11. Implementation Readiness

Do not begin a schema migration until the following are resolved in a reviewed implementation RFC:

- Define the first product's official source/curriculum context separately from the TYT examination cycle; retain explicit uncertainty where official source verification is missing.
- Approve the ownership and version lifecycle for `Curriculum`, `CurriculumVersion`, canonical `Subject`, source-specific subject labels, nodes, and outcomes.
- Decide graph-release scope, mapping-set versioning, status/cardinality semantics, release immutability, and rollback/retirement behavior.
- Define how question revisions are created, presented, and attached to new response events; specify a non-misleading policy for legacy responses with no verifiable content revision.
- Review and approve every production curriculum crosswalk, question mapping, KC definition, and prerequisite edge. `needs_review` and inferred relations must not enter the released BKT graph.
- Confirm that the six unchanged `tyt-math-*` IDs remain project aliases/prototype nodes and define whether any become a versioned curriculum-node crosswalk. Do not migrate synthetic topic IDs into them.
- Define subject-specific KC extension boundaries and the minimum shared prediction feature contract without forcing all subjects into one model.
- Decide how `KnowledgeStateEstimate` references user, KC definition version, model version, history cutoff, graph release, and idempotent response application.
- Specify model/dataset/artifact lineage, license-class isolation, and artifact-specific commercial-use review before training or promotion.
- Plan migration/backfill rehearsal on a disposable DB, with explicit row/relationship invariants and a rollback plan. No development DB or persistent volume may be used for rehearsal.
- Write and review API compatibility contracts for curriculum selection, version-aware question presentation, prediction, response persistence, and history before frontend/mobile changes.
- Establish educator review ownership and measurable mapping-quality procedures. Code/schema tests do not establish pedagogical validity.

### Recommended first implementation after review

After the above decisions are approved, start with a small RFC and additive schema slice for canonical subject-to-curriculum-version membership, source-preserving `CurriculumNode`/`LearningOutcome` records, and immutable `QuestionContentVersion` identity. Rehearse it against an isolated disposable PostgreSQL database and verify that all current synthetic/demo IDs and response counts remain unchanged. Do not add BKT state updates or fill production mappings in this first slice. Add mapping sets/graph releases and KC versions only after their review protocol and exact version-pinning contract are approved.

## 12. Sources inspected

- [Current SQLAlchemy learning models](../../backend/app/models/learning.py), [import models](../../backend/app/models/import_tracking.py), [model exports](../../backend/app/models/__init__.py), and [database session configuration](../../backend/app/db/session.py).
- [Current learning schemas](../../backend/app/schemas/learning.py), [demo schemas](../../backend/app/schemas/demo.py), [question catalog service](../../backend/app/services/question_catalog.py), [demo response service](../../backend/app/services/demo_responses.py), and [FastAPI routes](../../backend/app/api/routes/questions.py).
- Alembic revisions `20261221_0001` through `20261223_0006` under `../../backend/alembic/versions/` (repository migration definitions only; no database migration was run).
- [Data model](data-model.md), [MVP architecture](mvp-architecture.md), [MVP roadmap](mvp-roadmap.md), [TYT Mathematics graph proposal](tyt-mathematics-knowledge-graph.md), and [persistence service](persistence-service.md).
- [KC modeling proposal](../research/knowledge-component-modeling.md), [prediction problem](../research/prediction-problem.md), [TYT data strategy](../research/tyt-mathematics-data-strategy.md), [data dictionary](../research/data-dictionary.md), [synthetic catalog](../research/synthetic-catalog.md), and [learning outcomes evaluation](../research/learning-outcomes-and-evaluation.md).
- [Question and demo decisions 0001–0004](../decisions/0001-mcq-answer-contract.md), [0002](../decisions/0002-safe-question-catalog-api.md), [0003](../decisions/0003-local-demo-user-and-session.md), and [0004](../decisions/0004-demo-answer-submission.md).

# ADR 0005: Curriculum-Independent, Multi-Subject Platform

## Status

Proposed for product, academic, and engineering review. This ADR is not an approved schema decision and authorizes no migration or implementation.

## Context

MindMap AI's first target is the 2027 TYT Mathematics examination context, while the product is intended to support multiple curriculum systems, curriculum versions, examination systems, and subjects. The current backend already has reusable `Subject`, `Question`, `User`, `StudySession`, `StudentResponse`, dataset provenance, and synthetic markers. It does not have curriculum versions, sourced curriculum nodes/outcomes, immutable question revisions, versioned question mappings, KCs, or graph releases. `KnowledgeState` is currently topic-keyed and has no model or KC-definition lineage.

The six `tyt-math-*` prototype IDs remain fixed, but repository inspection found them only in documentation, not in backend or synthetic catalog code. The current synthetic `topic-001`–`topic-008` and question placeholders have no curriculum meaning. The project has not approved an official 2027 TYT curriculum mapping or selected a real dataset.

## Decision

Adopt the following direction if approved in a later implementation RFC:

1. Keep `Subject` as a stable academic-domain identity independent of curriculum edition. Keep users, sessions, and response events shared across subjects.
2. Represent `Curriculum` and immutable `CurriculumVersion` separately from examination systems/cycles. Use a many-to-many version-to-subject membership and source-preserving, version-scoped curriculum nodes/outcomes. Give each `LearningOutcome` an explicit `CurriculumVersionSubject` scope so a multi-subject edition cannot leave an outcome's subject ambiguous; preserve a cross-subject source statement with separately scoped records that retain the shared source reference. Do not force every source into one hierarchy.
3. Preserve `Question` as logical item identity and add immutable question-content versions before version-aware mappings and new response flows depend on edited content.
4. Version question-to-curriculum and question-to-KC mappings in an immutable mapping-set version. A mapping set is bound to an exact curriculum context and question-content versions. Each graph release references exactly one mapping-set version, while one mapping-set version may be reused by multiple graph releases when only graph relationships or release membership change. Different curriculum versions may map the same question differently.
5. Keep subject-scoped `KnowledgeComponent` identity separate from immutable KC definition versions. Allow a KC definition to align to multiple outcomes. Represent prerequisite and conceptual relations separately and bind both to a reviewed graph release.
6. Pin curriculum version, mapping-set version, KC-definition versions, graph release, question-content versions, model version, dataset/import release, and target/config versions in each reproducible evaluation. Never apply a current graph release retroactively to historical responses.
7. Preserve one `StudentResponse` event per attempt. Keep current synthetic IDs and existing `question_topics` relationships intact; do not reinterpret them or automatically backfill curriculum/KC meaning.
8. Keep the shared modular monolith and prediction interfaces. Subject-specific features may be supplied by domain-aware modules; separate per-subject backends and a universal subject-specific KC taxonomy are not part of this decision.

The primary BKT policy remains reviewed single-KC events only. Multi-KC responses stay intact and are excluded from that primary evaluation; LR and BKT use the same eligible event subset. Curriculum-mapping review state, KC-mapping review state, and KC cardinality are separate dimensions; only the KC-mapping review state and KC cardinality determine BKT mapping eligibility.

## Alternatives considered

### Put a `curriculum_id` on `Subject` and keep using `Topic`

Rejected as the general direction. A canonical mathematics subject can occur in multiple curriculum versions. A single mutable curriculum foreign key would either duplicate subjects or overwrite historical context. Existing `Topic` codes/parents and `question_topics` are also not versioned or provenance-bearing.

### Reinterpret `Topic` as a curriculum node and migrate the six prototype IDs

Rejected. The six IDs are fixed prototype identifiers, the 2018 inventory is separate from the 2027 working taxonomy, and the synthetic topic IDs are neutral. Rewriting or repurposing them would collapse project navigation, curriculum source structure, and synthetic fixtures into one identity.

### Build separate applications or databases for each subject/curriculum

Rejected for the current product direction. It would duplicate response, identity, provenance, evaluation, and API behavior. Subject-specific definitions and feature modules can coexist inside the modular monolith.

### Use one universal topic/KC tree and one current global graph

Rejected. Curriculum nodes, KCs, prerequisite relations, and conceptual links have different meanings and can vary by source/version. One mutable “current” graph would make historical predictions and evaluations irreproducible.

### Keep question content mutable and pin only a model version

Rejected for future version-aware flows. Model lineage alone cannot reproduce an item/mapping interpretation if the prompt, options, or intended solution path changed. Existing historical responses with no recorded content revision must remain explicitly legacy rather than receiving a falsely exact revision.

## Consequences

### Positive

- One platform can serve several subject domains and curriculum systems without duplicating learner/event infrastructure.
- Curriculum and exam scope can coexist without claiming that an examination cycle is itself a curriculum edition.
- Curriculum nodes, outcomes, KCs, mappings, and relationship types retain distinct provenance and review state.
- Immutable question/mapping/graph/model releases provide a path to reproducible historical predictions and evaluation.
- Existing synthetic and demo records can remain unchanged while real source-backed mappings are added separately.

### Costs and risks

- More version identities and review work are needed before catalog, prediction, or BKT results can be trusted.
- Immutable item versions and graph releases increase storage and API/context-resolution complexity.
- A per-curriculum graph release makes cross-framework analysis compare pinned releases rather than reading one global mutable graph.
- Subject-scoped KCs avoid accidental cross-domain state sharing but may require reviewed crosswalks for genuinely shared competencies.
- Legacy responses without exact question-content or graph context cannot support all historical reconstruction claims.
- Current docs contain some API-state drift: inspected code includes question and development-demo routes even though the MVP architecture's current-implementation paragraph says health-only. That documentation should be reconciled separately.

## Decisions still requiring product or academic approval

- Whether the first product is based on an official 2027 TYT source/blueprint, a project working taxonomy, or a later verified curriculum source. The sources must remain distinct.
- Curriculum/version ownership, effective dates, source provenance, and treatment of the Türkiye Yüzyılı Maarif Modeli alongside other versions.
- Whether one graph release is always scoped to one curriculum version and one subject.
- Question-content rights, revision policy, and the correct treatment of legacy response rows whose displayed item revision cannot be verified.
- Educator review roles, KC boundaries, question mappings, confidence rubric, prerequisite evidence, and release approval.
- Whether `DomainConcept` is needed in the first schema or can remain in reviewed source metadata until a concrete use case exists.
- Any cross-subject KC identity or mastery sharing; no sharing should be inferred from matching names.
- The exact online state/prediction record and idempotency contract for model version, graph release, history cutoff, and response update.
- Authentication, learner consent, privacy, retention, access policy, and real-data licensing/artifact eligibility.

## Implementation readiness

Do not begin schema work until these decisions are resolved in a small implementation RFC. The first additive implementation slice should establish subject-to-curriculum-version membership, source-preserving nodes/outcomes, and immutable question-content versions, then verify compatibility on a disposable PostgreSQL database. Mapping sets, graph releases, KCs, state estimates, and new API behavior should follow only after their review and version-pinning contracts are approved. No schema or data changes are part of this ADR.

## References

- [Curriculum-independent platform proposal](../architecture/curriculum-independent-platform.md)
- [Current data model](../architecture/data-model.md)
- [TYT Mathematics curriculum/graph proposal](../architecture/tyt-mathematics-knowledge-graph.md)
- [KC modeling proposal](../research/knowledge-component-modeling.md)
- [Prediction problem](../research/prediction-problem.md)
- [MVP architecture](../architecture/mvp-architecture.md)

# TYT Mathematics Knowledge Graph v1

**Status:** Research and curriculum-review proposal. This document does not define an approved or complete TYT taxonomy and does not add executable graph data, database tables, or application behavior.

## Purpose and scope

The graph should represent a versioned set of mathematics topics and explicit relationships that can support catalog navigation and, after validation, learning-state and study-planning research. It must keep curriculum evidence separate from expert hypotheses.

## Curriculum topics, subtopics, and Knowledge Components

These terms describe different things:

- **Curriculum topic** is a source-grounded organization unit used in a curriculum or exam-preparation catalog. Its label and scope must cite the curriculum edition and relevant outcome references.
- **Subtopic** is a narrower organizational unit under a curriculum topic. A subtopic refines content organization; it does not automatically define a learner-state variable.
- **Knowledge Component (KC)** is a modeling unit whose mastery or learning state a knowledge-tracing model estimates. A KC should have a coherent assessment/update interpretation and a documented mapping to curriculum content and items.

A curriculum topic may contain several KCs; several topics may also reuse a KC. Therefore a curriculum topic does not necessarily equal one BKT state. The six candidate topics below have **provisional KC granularity**: no one-to-one topic/KC mapping is assumed. Questions need a separately reviewed question-to-KC mapping. A response is eligible for the initial BKT evaluation only when its question maps to exactly one verified KC.

The current schema has no `KnowledgeComponent` entity or question-to-KC association. `question_topics` maps questions to curriculum topics, while `KnowledgeState` is keyed by `topic_id`. Treating topics as KCs would therefore be an explicit modeling decision, not a fact implied by the schema. If reviewed KCs do not match topics, a later design must define stable KC identities, question-to-KC mappings, and knowledge-state storage; no schema change is made here.

ÖSYM describes TYT's Temel Matematik Test as assessing use of fundamental mathematical concepts, relations, abstraction, and application. The 2026 test booklet contains 40 questions. Those statements establish broad test scope, not a complete official topic list. The MEB's 2024 YKS mathematics program provides more detailed outcomes, including number sets, divisibility, first-degree equations and inequalities, and exponential/radical expressions. The proposed nodes below are a bounded starting slice assembled from those sources; they are not an official TYT topic hierarchy. See the [2026 TYT booklet](https://cdn.osym.gov.tr/pdfdokuman/2026/YKS/TSK/yks_tyt_2026_kitapcik_d350.pdf) and [MEB 2024 YKS mathematics program](https://ttkb.meb.gov.tr/meb_iys_dosyalar/2024_01/24095558_2024_yks.pdf).

## Relationship types

These relationships have different meanings and must not be treated as interchangeable:

| Relationship | Direction and meaning | Current representation |
| --- | --- | --- |
| `parent_of` | Broad topic → narrower topic; organizational hierarchy only. | `Topic.parent_id` supports one parent per topic. |
| `prerequisite_for` | Topic A → topic B means evidence of A is expected before instruction or assessment of B. It is a pedagogical hypothesis unless a cited curriculum source establishes it. | No dedicated model or table. Keep proposed edges in version-controlled research documentation until review and a persistence design are approved. |
| `assesses` / question-topic mapping | Question → one or more topics the item is intended to assess. | The `question_topics` many-to-many association. This is not a prerequisite edge. |

The existing SQLAlchemy model has `Subject`, `Topic`, `Question`, and the `question_topics` association. It does not have a general graph-edge model. Do not encode prerequisite edges through `parent_id`: that would incorrectly imply a hierarchy and cannot express multiple prerequisites cleanly.

## Candidate topic slice

The following six nodes are proposals for expert and curriculum review. Stable identifiers are local MindMap identifiers, not MEB or ÖSYM identifiers. The MEB references are possible alignment points and need line-by-line verification before any node is marked `curriculum_verified`.

| Proposed ID | Working label | Candidate boundary and review note | KC granularity |
| --- | --- | --- | --- |
| `tyt-math-foundations` | Fundamental concepts | Candidate umbrella for notation, sets, and foundational mathematical operations. Check whether this is too broad and split only against cited outcomes. MEB 9.3.1 includes relationships among number sets; the label itself is not an official outcome name. | Provisional; could contain multiple KCs. |
| `tyt-math-place-value` | Place value and number representation | Candidate for base-10 digit/place reasoning. The reviewed MEB excerpts do not establish this as a TYT topic node; retain only if curriculum reviewers identify a suitable source and useful boundary. | Provisional; could contain multiple KCs. |
| `tyt-math-divisibility` | Divisibility | Divisibility rules and EBOB/EKOK applications. Candidate source alignment: MEB 9.3.2. | Provisional; could contain multiple KCs. |
| `tyt-math-rational-numbers` | Rational numbers | Rational-number representation and operations, with an explicit boundary from ratio/proportion and general number-set work. MEB 9.3.1 names rational numbers, but a separate node boundary needs review. | Provisional; could contain multiple KCs. |
| `tyt-math-exponents-radicals` | Exponents and radicals | Exponential and radical expressions and their use in equations. Candidate source alignment: MEB 9.3.4. | Provisional; could contain multiple KCs. |
| `tyt-math-equations-inequalities` | Equations and inequalities | First-degree equations, inequalities, intervals, and related applications. Candidate source alignment: MEB 9.3.3 and 9.3.5. | Provisional; could contain multiple KCs. |

This list is not a coverage claim. Geometry, data/statistics, probability, functions, and other areas are intentionally outside this first review slice; their omission must not be read as absence from TYT.

## Proposed prerequisite hypotheses

These edges are `expert_defined` hypotheses only. No model or recommendation may consume them as confirmed curriculum facts until each edge has a named reviewer, rationale, and source or explicit expert-review record.

| Prerequisite → dependent topic | Status | Rationale and scope condition |
| --- | --- | --- |
| Fundamental concepts → place value and number representation | `needs_review` | Foundational notation and number representation may support the narrower topic; confirm that both node boundaries are valid and distinct first. |
| Fundamental concepts → divisibility | `needs_review` | Basic integer and operation concepts may support divisibility work. Do not infer that all foundational content is required for every divisibility task. |
| Fundamental concepts → rational numbers | `needs_review` | Number-set and operation foundations may support rational-number work. Define which component is necessary. |
| Rational numbers → equations and inequalities | `needs_review` | May apply to equations or inequalities with rational coefficients or solutions; it should not be interpreted as a universal condition for every equation task. |
| Exponents and radicals → equations and inequalities | `needs_review` | Applies only to equation/inequality tasks that contain powers or radicals. It is not a universal prerequisite for the whole target node. |

Do not add `place value → divisibility` or `divisibility → rational numbers` without evidence. Avoid turning a plausible teaching order into an asserted prerequisite relation.

## Provenance and graph versioning

Every future edge should carry enough metadata to reproduce and review the graph:

- source topic ID and target topic ID;
- relationship type and a concise rationale;
- provenance type: `expert_defined`, `curriculum_verified`, or `data_derived`;
- source document URL, edition/revision, and relevant outcome identifier when applicable;
- review status (`proposed`, `needs_review`, `approved`, or `rejected`), reviewer identity/role, and review date;
- graph version and the version of the topic catalog used.

Data-derived edges require a separate research protocol, training-only construction, uncertainty reporting, and validation. Co-occurrence or predictive association alone does not prove a pedagogical prerequisite.

For prerequisite edges, require existing endpoints, no self-edge, no duplicate edge, consistent subject scope, a directed acyclic graph, and a recorded rationale. Parent-child hierarchy and prerequisite graph must be validated separately. A later machine-readable graph artifact should be checked into source control only after the node and edge review; it should include a schema/version and deterministic ordering.

## Database and learning-model implications

- Use `Topic.parent_id` only for an approved topic hierarchy.
- Preserve question-to-topic mappings through `question_topics`; one response still has one correctness outcome even if its question maps to several topics.
- There is no current database storage for prerequisite edges. Persisting reviewed edges later would require an explicit schema and migration decision; this documentation alone does not justify a migration.
- For the initial BKT comparison, use questions mapped to exactly one verified KC. Keep every response event, including multi-KC and unmapped events, in the source dataset. Report per split and overall: total response events, single-KC events, multi-KC events, events included in BKT evaluation, and events excluded, with exclusion reasons. Counts must reconcile so included plus excluded equals total. Do not duplicate a response as several independent observations. Later compare an explicitly specified multi-KC approach on the same held-out events.
- A Logistic Regression baseline may use pre-response multi-hot topic features while retaining exactly one target row per response.

The current synthetic catalog's eight `topic-001`…`topic-008` labels are neutral placeholders. They must not be mapped to this proposed TYT graph or used as curriculum evidence.

## Review and extension steps

1. Freeze the intended exam/curriculum edition and collect source-specific outcome references.
2. Have a mathematics educator review topic inclusion, boundaries, aliases, and prerequisite rationales.
3. Mark nodes and edges independently; a verified topic does not make its proposed edges verified.
4. Add omitted curriculum areas and finer-grained nodes only when source mapping and product/research needs justify them.
5. Version all changes; do not silently rename or reuse stable IDs after they have been referenced by catalog items or learner histories.

## Limitations

This is a documentation proposal based on public documents, not an official endorsement, complete syllabus, or empirically validated prerequisite graph. Official exam material is copyrighted; this document does not reproduce questions. Curriculum mappings, the six-node scope, KC granularity and question-to-KC mappings, all proposed edges, multi-KC BKT handling beyond the primary restriction, and the eventual persistence format remain subject to review.

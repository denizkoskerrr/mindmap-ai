# TYT Mathematics Data Strategy

**Status:** Research and product-data plan. No external dataset has been downloaded or accepted by this document.

## Research goal

Evaluate whether models can predict an upcoming response and whether a knowledge graph can help organize topic-level estimates and study recommendations. The project must distinguish predictive accuracy from learning gain: response prediction alone does not establish that a recommendation improves learning.

The current [prediction problem](prediction-problem.md) defines the initial target as the probability of a correct next response, scored before observing that response. Keep its event unit and leakage rules unless a source-specific protocol documents a deliberate change.

## Keep three data assets separate

1. **Research interaction data** supports offline model development and evaluation. Every source needs its own label, sequence, privacy, and license review.
2. **Curriculum and content catalog** contains versioned subjects, topics, outcomes, question metadata, and reviewed mappings. Curriculum documents are not automatically a license to copy exam questions.
3. **Product interaction data** comes from MindMap AI users under a documented lawful basis, clear notice/consent where required, access controls, retention rules, and a privacy review. Do not treat public research records or synthetic fixtures as product-user events.

Do not join these assets just because identifiers or topic names look similar. Keep source IDs dataset-scoped and record every mapping's provenance and confidence.

## Source review

### Turkish curriculum and exam references

- The [MEB 2024 YKS mathematics program](https://ttkb.meb.gov.tr/meb_iys_dosyalar/2024_01/24095558_2024_yks.pdf) provides outcome and explanation references that can seed topic definitions. Record the edition, grade/outcome code, and the exact mapping rationale.
- The [ÖSYM 2026 TYT booklet](https://cdn.osym.gov.tr/pdfdokuman/2026/YKS/TSK/yks_tyt_2026_kitapcik_d350.pdf) confirms the Basic Mathematics test has 40 items, but its questions are copyrighted. Do not scrape, copy, or redistribute the booklet. Obtain written permission or use separately licensed item content before placing official questions in the product catalog.

Neither source establishes a complete graph of topic prerequisites. Treat graph edges as hypotheses until reviewed.

## Source-specific prediction targets

Keep the future TYT product target, research-source targets, and normalized database boolean distinct:

| Context | Proposed/observed target | Required interpretation |
| --- | --- | --- |
| Future TYT product | The product may define the target as **first-attempt correctness**: whether the learner's initial submitted answer to the presented item is correct. Before implementation, specify how hints, answer reveal, retries, and unanswered items affect the label. | A product decision, not a property of the current synthetic data or an external research source. |
| FoundationalASSIST | `discrete_score` is the dataset's own **unassisted first-try outcome**. The source sets it to 1 only for correct first try without support; hints, answer viewing, or multiple tries can yield 0 even if the entered answer is correct. | Do not relabel it as raw correctness or assume it is identical to the future product's first-attempt target. |
| EdNet KT1 | Correctness is **derived** by matching the recorded answer to the validated answer key in the corresponding question metadata. | Validate question-key joins, answer normalization, invalid or missing choices, and unmatched question IDs. Retain the derivation version and exclusion counts. |
| ASSISTments 2009–10 | The `correct` field is source-defined as correct on first attempt; 0 also covers help requested. | Preserve this assistance-sensitive semantics and separately handle answer types such as `open_response`, whose values are always marked correct by the source. |

These labels are not interchangeable. A cross-source comparison is valid only when a separately justified harmonization rule makes the target constructs comparable; otherwise evaluate and report each source-specific target independently.

For every experiment and normalized dataset release, record a **target definition** with at least: stable `target_definition_id` and version; source/release and raw source field(s); event/attempt unit; positive-class meaning; assistance/hint policy; answer-key derivation and normalization version where applicable; missing, invalid, and unmatched-row policy; repeat-attempt selection; and counts before and after exclusions. Keep the raw label and derivation trace where permitted. Store this in research/import metadata and experiment configuration; the current SQLAlchemy event model is not being changed by this documentation revision.

### Candidate interaction datasets

| Candidate | Potential fit | Verified cautions and restrictions | Current recommendation |
| --- | --- | --- | --- |
| [FoundationalASSIST](https://huggingface.co/datasets/ASSISTments/FoundationalASSIST) | Strong knowledge-tracing structure: the current card describes 1,722,169 interactions from 5,000 students, 3,395 problems and 224 skills, with student/problem identifiers, skill links, answers, and timestamps. | The card's `discrete_score` is a platform score: a hint, answer view, or multiple attempt can produce 0 even when the submitted answer is correct. Access is gated and requests agreement to non-commercial use, secure storage, no unauthorized sharing, and deletion/return when research ends. Student answer text may contain sensitive content. US grade 6–8 Illustrative Mathematics is not TYT. | Best structural candidate for an offline KT pilot **only if** its current access and non-commercial conditions are accepted and the label is named accurately. Not approved for commercial product training. |
| [ASSISTments 2009–10 combined dataset](https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/combined-dataset-2009-10) | Has user and problem IDs, chronological `order_id`, first-response time, attempts, correctness-like labels, and skill IDs. Skill mappings may be multi-label. | `order_id` is an ordering key, not a wall-clock timestamp. `correct=0` can mean incorrect on first attempt or help requested; `open_response` is always marked correct. The official page asks for citation; linked [data-use terms](https://sites.google.com/site/assistmentsdata/termsofuseforusingdata) include purpose/privacy and sharing restrictions. Confirm terms for the exact file before use. | A possible event-sequence baseline candidate after exact license/terms and outcome normalization review. Do not manufacture timestamps. |
| [EdNet](https://github.com/riiid/ednet) KT1 | Per-student question-solving sequence with timestamp, question ID, answer choice, elapsed time, and solving/session ID. Question metadata in the Contents files can supply answer keys and expert tags. | Repository documents shifted timestamps, question bundles, 784,309 student files, and KT1 size of 1.2 GB compressed / 5.6 GB extracted. Correctness must be derived through a checked answer-key join. It states CC BY-NC 4.0; the non-commercial condition and large footprint matter. Multiple tags require an explicit multi-KC policy. | Later scale-up candidate, not a first download. Use only after license review, small-sample plan, and source-specific label tests. |
| [OULAD](https://research.stem.open.ac.uk/ouanalyse/dataset/) | Anonymized data across seven selected course modules with student, course, assessment, and VLE activity tables; the Open University says it is available under CC BY 4.0. | Its VLE activity is daily/course-resource interaction data and assessment outcomes, rather than a clean item-by-item question/KC response sequence. It is not a direct BKT dataset and does not represent Turkish high-school mathematics. | More permissive candidate for broader learning analytics or pipeline work, not the primary next-response knowledge-tracing benchmark without a defensible event definition. |

“Publicly available,” “available for research,” and “openly licensed for commercial reuse” are different. This table is not legal advice or an acceptance of terms. Re-check the exact current release, source terms, access conditions, and derived-artifact rules before use.

## Recommended selection and normalization policy

Do not select one dataset for all goals. For the next offline knowledge-tracing pilot, evaluate FoundationalASSIST as the first structural candidate, conditional on non-commercial use being acceptable for the research artifact and its access/storage/deletion obligations being operationally supportable. If those conditions do not fit the project's intended use, do not bypass them; return to ASSISTments or EdNet for a separate terms review. OULAD is a distinct alternative for course-level outcome research, not a drop-in replacement.

Before ingestion, create a source-specific normalization plan that states:

- the response/attempt unit and exact target definition;
- whether the label means raw correctness, first-attempt correctness, or correctness without assistance;
- student, session, question, and topic identifiers and any multi-topic mapping;
- available event ordering and whether it is a true timestamp or only a sequence number;
- missing/invalid response handling, repeated attempts, answer-key join logic, and duplicate-row policy;
- whether response-time is an elapsed duration or an absolute timestamp;
- what item metadata is fixed before the response and what must be estimated within training folds;
- privacy screening, permitted storage, retention, redistribution, citation, and model-artifact restrictions.

Do not force a source into the current `responded_at` datetime field by inventing dates from a relative `order_id`. Do not map non-equivalent source scores directly to `StudentResponse.is_correct` without preserving their semantics. Preserve multi-topic mappings; do not multiply one response into multiple independent response events.

## Licensing, privacy, and provenance gates

Before any external file is downloaded or imported, record a reviewed manifest containing canonical source/release, retrieval date, citation, license and terms URLs, permitted uses, transformation version, raw and processed hashes, row counts, and synthetic status. Add a human decision noting access restrictions and whether derivatives or trained artifacts may be retained or used commercially. Keep raw data out of Git by default.

Every trained artifact must have immutable lineage to the training dataset and exact release, dataset license class and applicable terms, source/processed manifest hashes, target-definition version, graph/catalog version, feature and preprocessing versions, train/validation/test split IDs, training configuration and random seed, code revision, model family/implementation version, artifact version and digest, and creation time. Record a scoped commercial-use eligibility review (for example, `not_reviewed`, `eligible_for_stated_use`, or `not_eligible`) with reviewer, date, rationale, and the use that was reviewed. This is a review record, not a legal conclusion for every future use.

For learner records, document the legal basis/consent assumption, de-identification, re-identification risk, role-based access, encryption and backup expectations, retention/deletion date, and incident contact. Do not store free-text student answers unless they are needed, permitted, and screened for personal information. A pseudonymous ID is not by itself proof of anonymity.

Keep source data and results separated by dataset, license class, and synthetic/real status. Do not combine restricted non-commercial data into a product model or a model artifact intended for commercial use until rights have been reviewed. Report research results with source, release, label semantics, and license context.

Deleting a restricted dataset does **not** by itself make a model artifact, checkpoint, derived feature set, or evaluation output commercially eligible. Eligibility must be reviewed for the specific artifact, source terms, training use, intended deployment, and applicable obligations. Maintain separate artifact namespaces and access controls by license class until that review is complete; do not promote a research artifact into the product path based only on data deletion.

## Evaluation data policy

- Use the existing synthetic dataset for schema, pipeline, determinism, and test-fixture checks only. Its generator does not model learner-specific learning progression, so synthetic model metrics are not evidence of real-world performance.
- For the primary Logistic Regression/BKT head-to-head comparison, freeze one source-specific target definition and use the same permitted **single-KC event subset**, temporal split, topic/KC map, and prediction time for both models. A Logistic Regression run over multi-KC events may be reported as a separate analysis, not compared directly with BKT on the narrower subset. Do not pool distinct label constructs as if they were one target.
- BKT v1 evaluation should use questions mapped to exactly one verified KC. Retain multi-KC events but exclude them from this primary BKT score; later test a predeclared multi-KC alternative against the same held-out events.
- For every split and overall, report total response events, single-KC events, multi-KC events, events included in BKT evaluation, and events excluded, including exclusion reasons. Include zero/unresolved-KC and invalid/missing-target counts so included plus excluded reconciles to total.
- Hold out by learner for a separate cold-start generalization analysis where data size permits. Do not describe within-learner temporal evaluation as unseen-student generalization.
- Do not use TYT synthetic catalog topics as if they were real curriculum or as evidence for prerequisite edges.

## Open decisions

1. Whether project/research use can comply with FoundationalASSIST's non-commercial and gated-access conditions.
2. The future product's first-attempt correctness policy, including hints/retries, and which source-specific research target is used for each dataset. Any cross-source harmonization remains unresolved.
3. Which source offers a defensible order and topic map without inventing timestamps or labels.
4. Whether the eventual product has a commercial pathway that rules out NC-licensed sources for training or artifacts, and who can make the artifact-specific eligibility review.
5. Who reviews Turkish curriculum alignment and the copyrighted-content policy before any official item is stored.
6. Which privacy, consent, retention, and access controls must be in place before collecting product-user interactions.

## Sources

- [ÖSYM 2026 TYT question booklet](https://cdn.osym.gov.tr/pdfdokuman/2026/YKS/TSK/yks_tyt_2026_kitapcik_d350.pdf)
- [MEB 2024 YKS mathematics program](https://ttkb.meb.gov.tr/meb_iys_dosyalar/2024_01/24095558_2024_yks.pdf)
- [FoundationalASSIST dataset card and access terms](https://huggingface.co/datasets/ASSISTments/FoundationalASSIST)
- [ASSISTments 2009–10 combined dataset](https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/combined-dataset-2009-10) and [data-use terms](https://sites.google.com/site/assistmentsdata/termsofuseforusingdata)
- [EdNet official repository](https://github.com/riiid/ednet)
- [OULAD official overview](https://research.stem.open.ac.uk/ouanalyse/dataset/) and [Open University license announcement](https://blog.stem.open.ac.uk/oulad-open-data-for-learning-analytics-released-2/)

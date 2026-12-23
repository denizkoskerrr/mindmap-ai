# Prediction Problem and Data Evaluation

**Status:** Phase 2.1 research specification. No prediction model is implemented or evaluated in this document.

## Research question

Can a model use a learner's observed interaction history and the identity and known metadata of the next question to estimate the probability that the learner will answer that question correctly? The first empirical comparison should test whether Logistic Regression provides a useful, calibrated baseline and whether Bayesian Knowledge Tracing (BKT) provides comparable predictions when the same response history is represented by latent states for explicitly mapped Knowledge Components (KCs). A curriculum topic or source-provided skill label is not automatically one KC.

This is an offline prediction question. A predictive result alone would not show that a study recommendation improves learning. That later claim requires a separate intervention or recommendation evaluation.

## Prediction target and timing

### Unit and target

The prediction unit is one upcoming response event for one learner and one question. Immediately before response event `i`, predict:

```text
p_i = P(Y_i = 1 | learner history strictly before i, question known for i,
        metadata available before i)
Y_i = 1 when the source records the response as correct; otherwise 0.
```

The target is **observed response correctness**, represented by `InteractionRecord.is_correct` in the portable CSV and `StudentResponse.is_correct` in the database. It is not a direct observation of mastery.

This is a common event-level target shape, not a claim that all source labels mean the same thing. A future TYT product may define correctness as whether the learner's first submitted answer is correct; its hint/retry policy still needs a product decision. FoundationalASSIST `discrete_score` is that dataset's unassisted first-try outcome, which can be 0 after support or multiple attempts even when an answer is correct. EdNet KT1 correctness must be derived by validated matching of `user_answer` to the question's answer key. These labels are not interchangeable. Compare Logistic Regression and BKT on one fixed source-specific target; compare across sources only if a documented harmonization is justified.

Every evaluation run must identify a versioned target definition: source and release, source field(s) or answer-key derivation, response/attempt unit, positive-class meaning, assistance policy, normalization/derivation version, repeat-attempt rule, missing/invalid/unmatched-row policy, and counts excluded under those rules. Keep the source label and derivation trace where permitted. `StudentResponse.is_correct` is only the normalized event field; the existing model does not store this experiment metadata.

The database `KnowledgeState.mastery_probability` is a model-produced estimate for a user and topic. It is a distinct latent-state quantity, not a ground-truth label and not an input unless it was computed only from the history available at prediction time.

### Prediction time and interaction order

The prediction is made after the next question has been selected or otherwise identified, but before the learner answers it. The interaction order is:

1. Select and present a question.
2. Generate the pre-response prediction for that question using only prior history and pre-response metadata.
3. The learner submits an answer.
4. Persist the response event.
5. Update the knowledge state after successful persistence, if the active model maintains one; for a stateless model, make the new persisted event available to history-derived features.
6. Make the next prediction available only after the new event and required state update are available.

The initial target therefore conditions on the question being attempted. A probability computed after step 4 cannot be presented as the pre-response prediction for that just-answered event. If a future study planner must choose among questions before knowing which one will be attempted, it should score each eligible candidate question and then evaluate the selection policy separately.

For the initial event-level task, the question identity and its catalog topic association are known at prediction time. A question difficulty value may be used only when it is genuine, fixed metadata available before the response. Synthetic difficulty is a generator input and is not a calibrated measurement of real question difficulty.

### Mapping to Logistic Regression and BKT

Both models can be evaluated on the same binary target and the same held-out response events:

- **Logistic Regression** estimates the probability of a correct response from pre-response features such as question metadata and summaries of the learner's prior responses.
- **BKT** maintains a posterior probability of latent mastery for a reviewed knowledge component (KC) from prior responses and uses that state, plus its slip/guess assumptions, to predict the next observed response's correctness. Curriculum topics and source-provided skill tags are candidate mappings, not KCs by default.

BKT's hidden mastery probability and the common evaluation target must not be conflated. The fair comparison is between their pre-response probabilities for the same response event, not between Logistic Regression output and BKT's latent mastery state. Each model must use the same training, validation, and test events and must not update on the current response before emitting its prediction.

## Input and output definition

### Verified project fields

The actual `InteractionRecord` schema contains:

| Field | Current meaning for prediction work |
| --- | --- |
| `student_id` | Dataset-scoped learner key; required to form history and split learners. It is not a default predictive feature. |
| `session_id` | Dataset-scoped session key; may delimit a sequence or support prior-session features. |
| `topic_id` | External curriculum-topic identifier in the CSV. It is not necessarily a KC. A versioned source/question-to-KC mapping may associate a curriculum topic with zero, one, or several KCs. |
| `question_id` | External question identifier. |
| `difficulty` | `Decimal` in the runtime Pydantic schema, constrained to `[0, 1]`; the data dictionary currently calls it a float. It is an input annotation. |
| `is_correct` | Boolean response outcome; current row is the target, earlier rows may form history features. |
| `response_time_ms` | Nonnegative elapsed-time observation; current row is post-response and unavailable at prediction time. |
| `responded_at` | Response-event timestamp used to establish sequence order. |
| `is_synthetic` | Provenance marker. Use it to identify or filter data, not as a learner predictor. |

The normalized database represents these fields across `StudentResponse`, `StudySession`, `Question`, `Topic`, and `question_topics`. `StudentResponse` has correctness, response time, timestamp, synthetic marker, question and session foreign keys, and optional dataset-import lineage; it does not store a topic directly. Question-topic data must be joined through the many-to-many relation. The current schema has no KC entity or question-to-KC association, and `KnowledgeState` is keyed by topic; do not infer a one-to-one topic/KC mapping. `Question.difficulty` is stored as a float. A question may map to multiple topics in the database even though the initial synthetic catalog maps each question to exactly one.

The current event schema has no attempt ordinal or explicit event UUID. A source with multiple attempts per problem needs a stated event/attempt policy before mapping its rows to this target. Preserve physical duplicate response rows as distinct events unless the source specification says they are duplicate exports.

### Feature specification

Only values available before the target response may be used. Candidate features for a later baseline implementation are:

| Feature family | Examples | Availability rule |
| --- | --- | --- |
| Question/catalog | question ID, topic/KC IDs, verified question difficulty | Catalog version and item metadata must be available before the response. Use a separate cold-start protocol for unseen questions. |
| Learner history | prior response count and prior accuracy overall and for the target KC; prior attempts at the same question; recent correctness; time since last interaction | Compute from strictly earlier events only. The current outcome is excluded. |
| Session/history context | prior session count, current session position, prior response-time summaries | Use only prior observations. The current `response_time_ms` is unavailable at prediction time. |
| Temporal context | elapsed time since prior response, optionally time since prior session | Derive from past timestamps. Absolute dates should not be treated as meaningful calendar signals without domain justification. |
| BKT state | pre-response posterior mastery for the mapped KC and model parameters | Update from earlier response outcomes only; emit prediction before incorporating the current outcome. |

`student_id` is a history join key and a split/grouping key. Avoid using its arbitrary encoded value as a feature in the main comparison. If a later experiment adds learner fixed effects, label it as a seen-learner setting and do not compare it directly with a new-learner result.

## Leakage prevention

1. Construct each feature row from history strictly preceding the target event. Sort by the source's valid event order; do not sort only by learner ID or by the globally interleaved file order.
2. Exclude current `is_correct`, current response time, later outcomes, and aggregates that include the current or future rows.
3. Do not update BKT with the current response before scoring that response. In an online test sequence, update after prediction and only then expose the observed response to predict the next event.
4. Fit imputation, scaling, feature selection, item statistics, and any learned difficulty estimates on training data only. Apply the fitted transformations to validation/test data.
5. Do not calculate per-question correctness rates or target-topic mastery using validation/test labels. Historical rates for a learner may use that learner's earlier, permitted context only.
6. Keep repeated rows from the same learner in one temporal partition at a time. Never use a random row split as the primary evaluation.
7. Do not infer real curriculum meaning, graph edges, KC granularity, or calibrated item difficulty from the neutral synthetic catalog. For primary BKT, include only response events whose question maps to exactly one verified KC; retain but exclude multi-KC events rather than duplicating one response as independent outcomes. Define any later multi-KC update rule in advance.
8. For equal timestamps, preserve a source-defined event order if one exists. If the source provides no reliable tie-break order, treat tied events as simultaneous for feature construction or exclude the tie group from within-timestamp updating. CSV row order is not automatically causal order.
9. Keep synthetic and real results labeled and reported separately. A synthetic performance score is not evidence of real learner prediction quality.

## Current dataset assessment

### Inspected artifact and descriptive findings

The processed artifact inspected read-only was `datasets/processed/synthetic-student-interactions-393b6017bf2b.csv`, with sidecar `datasets/processed/synthetic-student-interactions-393b6017bf2b.manifest.json`. The manifest names `synthetic-student-interactions`, records generator seed `42`, declares `is_synthetic: true`, and lists SHA-256 `393b6017bf2b3f8d0aeffb2cd16e97a57979ae1bfd82ff1a83638b42ecbfd8a2`.

| Measure | Observed value in this local CSV |
| --- | ---: |
| Response rows | 400 |
| Students | 20; exactly 20 rows per student |
| Sessions | 40; exactly 10 rows per session |
| Topics | 8; counts range from 39 to 61 |
| Questions | 40; counts range from 5 to 21 |
| Correct responses | 203 (50.75%) |
| Incorrect responses | 197 (49.25%) |
| Missing values | 0 in every one of the 9 CSV columns |
| Synthetic marker | All rows are synthetic |
| Timestamps | Strictly increasing in file order, unique, UTC; from 2025-01-01 00:00:01 to 00:06:40 |

Every expected question and topic appears, but the per-question and per-topic counts are unequal because the generator samples questions with replacement. The fixed timestamp sequence is created by incrementing a global event counter by one second; the file is grouped by student, then session. This provides deterministic ordering for this artifact, not realistic calendar time or a realistic multi-student activity stream.

### What the generator represents

The default generator creates 20 students, 8 topics, 5 questions per topic, 2 sessions per student, and 10 interactions per session. It samples each question with replacement. For each response, it generates correctness using `max(0.1, min(0.95, 0.9 - 0.75 * difficulty))`; the probability depends on question difficulty, not on a student-specific ability or prior learning history. Response time is drawn from a difficulty-dependent Gaussian expression with a 250 ms floor. All rows are explicitly synthetic.

The generator does not implement a student mastery state, transition/learning effect, skill prerequisite relation, or individualized response propensity. Student-level differences in a small sample can occur by random variation, but they are not generated as a learning trajectory. The dataset is therefore suitable for pipeline validation, schema/feature plumbing, deterministic split checks, and synthetic unit tests. It is not suitable as evidence that either model learns real student progression or generalizes to real learners. Any score on it would primarily reflect the generator's difficulty-to-correctness rule and sampling variation.

The analysis script currently reports counts, correctness ratio, missing values, response-time summaries, interactions per student, and whether all rows are synthetic. It does not evaluate sequence progression, split data, or train a model.

## Evaluation protocol

### Primary: within-learner temporal prediction

For an initial pilot, sort each student's interactions by `responded_at` and a source-valid tie breaker, then split **within each student** into the first 60% for training, the next 20% for validation, and the final 20% for test. The current balanced fixture would yield 240/80/80 events; that count is descriptive only and is too small for a credible performance claim. For a real dataset, define minimum history and test coverage before fitting, and use multiple chronological cut points or rolling-origin evaluation if the dataset supports it.

Fit model parameters on the training portion. Use validation data for feature/model choices, BKT parameter choices, and any probability threshold. Freeze choices before evaluating the final test portion. For each test event, emit a probability from the learner's permitted prior history; after scoring, the observed event may enter history for the next prediction in a prequential/online evaluation. Report that protocol explicitly. A second, fixed-context protocol that never exposes test outcomes can be added if the intended deployment is batch prediction from a frozen history.

The global timestamp of the current synthetic file follows file generation order, so a single global timestamp cut is inappropriate: it would confound time with student blocks. Partition within student for this artifact.

### Student-level generalization

As a secondary question, hold out entire students so no response from those learners is used to fit global model parameters. With only 20 synthetic students, estimates will be unstable and this split is feasibility-only. On held-out students, distinguish:

- **Cold start:** predict without any response history for that student.
- **Warm start:** allow a declared initial context window from the held-out student to update per-student historical features or BKT state, but never use that context to fit population-level parameters. Score only later responses.

Do not mix these results with the primary seen-learner temporal evaluation. Report the number of learners and events in every split, and prefer learner-level aggregation or uncertainty summaries so a student with a longer sequence does not dominate.

### Fair Logistic Regression and BKT comparison

- Use the same eligible single-KC response events, target definition, temporal cutoff, warm/cold context, and item/KC map for the primary head-to-head comparison.
- Tune Logistic Regression only on training/validation data. For BKT, fit or select priors, learning, guess, and slip parameters without test outcomes; share or pool parameters where per-topic data are too sparse.
- Both models predict the same `is_correct` event before seeing its outcome. BKT probabilities are response probabilities derived from its latent state, not direct labels of mastery.
- The primary Logistic Regression/BKT head-to-head uses the same source-specific target and the same single-KC event subset. Logistic Regression may also have a separate multi-KC/all-event analysis, but its scores on that broader set are not directly comparable to BKT scores on the restricted subset.
- Report, overall and separately for each split: total response events, events mapped to exactly one KC, multi-KC events, BKT events included, and BKT events excluded with reason counts. Also expose zero/unresolved-KC and invalid/missing-target counts. Included plus excluded must reconcile to total. These coverage counts describe filtering and are not model-performance metrics.
- Include a simple training prevalence predictor as a reference. If useful, add a smoothed learner-history or item-history baseline, computed without leakage.
- Report aggregate event metrics and a per-learner summary. Include the split construction and class prevalence with all scores. Do not claim one method is better from a single small split.

### Metrics

Report:

- **ROC-AUC** for ranking; state when a split lacks both classes, in which case ROC-AUC is undefined.
- **Accuracy, precision, recall, and F1** at a threshold fixed before final testing (default 0.5, or selected using validation only). Identify correctness as the positive class.
- **Brier Score** for probability quality/calibration; lower is better.
- Class prevalence and confusion-matrix counts so threshold metrics can be interpreted.
- Where data volume supports it, calibration plots and confidence intervals based on resampling learners rather than treating correlated events as independent.

The synthetic file has both target classes and an approximately balanced marginal rate, but that does not make it representative of real class balance or establish a useful baseline.

## Research dataset strategy

The repository's current source note lists ASSISTments, EdNet, and Junyi as leads only. No external data was downloaded for this assessment. “Publicly downloadable,” “available for research,” and “openly licensed for unrestricted reuse” are different claims. Verify the exact release, terms, citation, and permitted handling before accepting data; do not place data in this repository by default.

### Candidate A: FoundationalASSIST

The current ASSISTments Foundation dataset card reports 1,722,169 interactions from 5,000 students, 3,395 problems, and 224 skills, with student IDs (`user_xid`), problem IDs, answer text, timestamps, and problem-to-skill links. That makes it a strong candidate for a skill-level next-response study and a more informative source than the current synthetic fixture. The card's `discrete_score` is FoundationalASSIST's **unassisted first-try outcome**: it is 1 only for a correct first attempt without support and can be 0 even when the submitted answer is correct. It is not automatically the same as raw correctness, ASSISTments 2009–10 `correct`, or a future TYT product's first-attempt correctness. The data card also notes possible PII typed into free-text answers.

The card declares CC BY-NC 4.0 and requires acceptance of responsible-use guidelines before file access. Treat it as research/educational use with non-commercial and access conditions, not unrestricted open data; review the full terms and data-handling conditions first. Validate the currently downloadable release and files before ingesting. Sources: [FoundationalASSIST dataset card](https://huggingface.co/datasets/ASSISTments/FoundationalASSIST), [ASSISTments public datasets page](https://www.etrialstestbed.org/data-sets/publicly-available-data-sets).

### Candidate B: ASSISTments 2009–10

The official combined-dataset page documents `user_id`, `problem_id`, `correct`, `attempt_count`, `ms_first_response`, chronological `order_id`, and semicolon-delimited skill IDs/names. These fields are useful for binary response prediction and KC mapping, but `order_id` is relative order rather than a wall-clock timestamp. Do not manufacture timestamps to satisfy the current `responded_at` field. The source defines `correct` as correct on the first attempt versus incorrect **or asked for help**, so the outcome semantics need review before calling it plain correctness. Skill lists can associate one problem with multiple KCs, which requires an explicit BKT update policy.

The dataset page asks users to cite the exact release, but does not show a permissive data-license grant. The linked ASSISTments data terms include privacy duties, a restriction on sharing data with others, use only for the stated purpose, and a publication/source-code condition for TestBed data. Confirm the terms that apply to this exact 2009–10 download before use; do not redistribute the raw data. Sources: [official 2009–10 combined dataset documentation](https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/combined-dataset-2009-10), [ASSISTments data terms](https://sites.google.com/site/assistmentsdata/termsofuseforusingdata).

### Candidate C: EdNet-KT1

The official EdNet repository documents per-student interaction files with `timestamp`, `solving_id`, `question_id`, `user_answer`, and `elapsed_time`; timestamps are shifted from their real values. Its separate Contents archive supplies each question's `correct_answer` and one or more expert tags. EdNet correctness must be derived only after validated answer-key matching, with explicit normalization of answer tokens and handling/counting of invalid, missing, and unmatched values; do not treat it as a source-provided correctness field. The repository reports 131,441,538 interactions, 784,309 students, 13,169 problems, and 293 skill tags. KT1 alone is listed as 1.2 GB compressed and 5.6 GB extracted across 784,309 files, so it is a later scale-up candidate rather than a first automatic download. The documented `solving_id` is a session/bundle identifier; question bundles and multiple tags need deliberate mapping.

The repository states CC BY-NC 4.0 for research purposes. The non-commercial condition matters for project and deployment plans. A small, documented sample may be considered only after license review; never download it automatically. Source: [official EdNet repository README](https://github.com/riiid/ednet).

### Other lead: Junyi Academy

Junyi remains a lead in the existing `dataset-sources.md`, but its DataShop record was not accessible for direct verification during this review. No recommendation about its current fields, size, license, or permitted use is made here. Reassess it only from the current provider record and applicable terms: [Junyi Academy at PSLC DataShop](https://pslcdatashop.web.cmu.edu/DatasetInfo?datasetId=1198).

### Data-model compatibility checklist

Before mapping any source to the current importer/model:

1. Preserve source student, item, topic, and session keys as dataset-scoped external identities.
2. Define the correctness construct and attempt unit from the source documentation; derive labels from answer keys only when the source supports a defensible derivation.
3. Map source skills/tags to `Topic` and question-to-KC links. Preserve multi-KC relationships; do not collapse them without a documented rule.
4. Convert timestamps to timezone-aware UTC only when actual timestamps exist. A relative sequence number can preserve order but is not an observed datetime.
5. Keep elapsed response time distinct from absolute response timestamp. Do not impute question difficulty as if it were source metadata; omit it or estimate it within training folds if later justified.
6. Retain license, source version, retrieval date, transformation version, source/processed hashes, and synthetic status in provenance. Restrict local access and avoid committing raw data.
7. Document any residual PII risk, lawful basis/consent assumptions, access and retention limits, and whether derivatives or trained artifacts have restrictions.

## Known limitations

- The current 400-row dataset is synthetic and encodes correctness directly from question difficulty, without learner-specific learning progression.
- There are only 20 students, 40 questions, and 8 neutral topics. Per-question counts range from 5 to 21, which is too sparse for stable item-specific or topic-specific parameter estimates.
- The 1-second monotonically increasing timestamps reflect deterministic generation order, not real elapsed time, learning sessions, or calendar patterns.
- All responses and catalog questions are synthetic. The topics have no curriculum meaning, and no prerequisite/knowledge graph is represented.
- The database allows multiple topic links per question, while the current synthetic catalog uses one topic per question. Topic-to-KC granularity remains provisional. The primary BKT restriction is single-KC events; a validated multi-KC update method remains open.
- Some candidate datasets define correctness differently from `StudentResponse.is_correct`, omit wall-clock timestamps, or need labels derived from answer keys. A common target requires careful source-specific normalization.
- Public release does not imply unrestricted sharing, commercial use, or absence of student privacy risk. The candidates above have non-commercial, access, privacy, or no-redistribution conditions.

## Open decisions

1. Define the future TYT product's first-attempt correctness policy, including hints and retries, and keep it separate from each research source's target definition. Define whether any sources can be harmonized.
2. Confirm whether the known question is always part of the prediction input; recommendation-policy evaluation is separate if it is not.
3. Define how tied timestamps and missing timestamps are ordered without inventing event chronology.
4. Define curriculum-topic/subtopic-to-KC granularity and a versioned question-to-KC mapping. The initial BKT evaluation includes exactly-one-KC events; multi-KC treatment is a later experiment.
5. Decide the primary real-data candidate after license/terms, data semantics, and access review. FoundationalASSIST is a promising candidate but its non-commercial license, access conditions, PII risk, and score semantics require explicit acceptance.
6. Prespecify minimum history, split windows, repeated split strategy, threshold selection, and uncertainty reporting once the real dataset is selected.
7. Decide how to handle unknown question difficulty. Do not reuse the synthetic difficulty distribution as a real-data prior without evidence.
8. Clarify the CSV documentation type discrepancy: `data-dictionary.md` calls `difficulty` a float while the runtime `InteractionRecord` field is `Decimal`.

## Recommended next steps

1. Resolve the target label and candidate dataset access/licensing before downloading anything.
2. Write a source-specific normalization and provenance plan, especially for timestamps, attempts, and multi-KC questions.
3. Extend the descriptive analysis to summarize per-learner temporal sequences, tied timestamps, repeat-question attempts, and target prevalence by split.
4. Only then implement the Logistic Regression baseline and its leakage-controlled evaluation; implement BKT against the same split and target after defining the KC/update policy.
5. Keep all synthetic metrics explicitly labeled as software/pipeline checks and report real-data results separately.

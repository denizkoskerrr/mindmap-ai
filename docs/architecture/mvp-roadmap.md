# MindMap AI MVP Roadmap

**Status:** Proposed sequence. Phases are gated by evidence and review, not calendar promises. No future code in this plan is represented as implemented.

## Phase A — Research contracts and scope

**Goal:** agree on what is being predicted, what the topic graph means, and which data is permitted.

**Deliverables:**

- [Prediction problem](../research/prediction-problem.md) with event target, prediction time, leakage rules, and evaluation split.
- [Learning outcomes and evaluation](../research/learning-outcomes-and-evaluation.md) defining the three separate product outcomes and a future intervention-evaluation framework.
- [TYT Mathematics Knowledge Graph v1 proposal](tyt-mathematics-knowledge-graph.md), distinguishing curriculum topics, subtopics, KCs, hierarchy, question-topic mapping, and provisional KC granularity.
- [Data strategy](../research/tyt-mathematics-data-strategy.md) with source-specific target definitions, terms, model lineage, and privacy/commercial-use gates.
- This architecture and roadmap proposal.

**Exit gate:** a human reviewer confirms the intended exam/curriculum edition, primary target, permitted data path, and graph-review owner. The current synthetic topic labels remain excluded from TYT mapping.

## Phase B — Reviewed TYT catalog slice

**Goal:** make a small, honest, source-traceable content catalog.

**Deliverables:** reviewed node definitions, aliases, inclusion/exclusion examples, source outcome references, graph/catalog version, and licensed or original practice items. Each question has explicit topic mapping and provenance. Review whether each curriculum topic contains one or several KCs and create a versioned question-to-KC map; do not silently make a one-topic/one-KC assumption.

**Exit gate:** every included node and question has an approved source/provenance status; proposed prerequisite edges are reviewed independently and form a valid acyclic graph. Official ÖSYM questions are not copied absent permission.

## Phase C — Measurable baseline

**Goal:** evaluate a simple next-response baseline on a permitted, source-understood dataset.

**Deliverables:** reproducible source normalization with a versioned target definition, descriptive analysis, a prevalence baseline, Logistic Regression, temporal and (where feasible) student-held-out evaluation, and ROC-AUC, threshold metrics, and Brier score with split counts. Keep first-attempt product correctness distinct from source-specific research outcomes such as FoundationalASSIST `discrete_score` or EdNet correctness derived from answer keys.

**Exit gate:** train/validation/test separation is frozen before final test evaluation; no current/future outcome leakage; all results identify source, label definition, split, and license context. Synthetic data is used for software checks only.

## Phase D — BKT comparison

**Goal:** determine whether a topic-level latent-state model adds useful prediction evidence under the same conditions.

**Deliverables:** BKT parameter protocol, one response update per single-KC event, the same single-KC event subset, source-specific target, and splits for the primary Logistic Regression/BKT comparison, calibration and uncertainty reporting, and explicit multi-KC treatment. For every split and overall, report total response events, single-KC events, multi-KC events, events included in BKT evaluation, and events excluded with reasons; included plus excluded must equal total. Any Logistic Regression result over a broader event set is separate from the head-to-head comparison.

**Exit gate:** baseline and BKT score the same pre-response held-out events. Multi-topic questions are not duplicated into independent targets. Any model difference is reported with uncertainty and limitations; no “better” claim from one unstable split.

## Phase E — First end-to-end learner slice

**Goal:** deliver one small user-visible loop rather than a broad dashboard with disconnected features.

**Proposed flow:** (1) an item is selected and presented; (2) the API generates a pre-response prediction for that item from prior history; (3) the learner submits an answer; (4) the response event is persisted; (5) the active stateful model updates knowledge state after persistence; and (6) a prediction becomes available for the next item. The system must not score the just-submitted response after seeing its outcome and describe that score as a pre-response prediction.

**Deliverables:** typed API contract, response persistence and validation, loading/empty/error states in the React client, privacy/auth foundations, and an audit trail linking the output to model/catalog versions. Report response-persistence status separately from knowledge-state-update status. A post-persistence update retry uses the stable response ID and model version with an idempotency check; it retries the state update without submitting or counting the response event again. A prediction failure remains non-blocking for answer submission.

**Exit gate:** a test learner can complete the ordered loop; the pre-response request contains no current outcome; prediction unavailability does not prevent answer submission; failed persistence is shown as “not saved”; a successful persisted response remains available when state update fails; that failure is reported separately and a retry cannot apply the same response twice; the next prediction uses the updated event history; explanations do not overstate certainty.

## Phase F — Study recommendations and constrained planning

**Goal:** turn evaluated estimates and reviewed graph relationships into useful study choices.

**Deliverables:** candidate activity definitions, recommendation rules with measurable objectives, prerequisite handling, a small feasible schedule, and explanations for selections/exclusions.

**Exit gate:** compare recommendations with a transparent non-optimized baseline and verify time and prerequisite constraints. Do not claim learning improvement without an intervention or suitable outcome evaluation.

## Phase G — Pilot and evidence

**Goal:** learn whether the complete experience is useful and safe with appropriately authorized participants.

**Deliverables:** approved protocol, recruitment/consent and data plan, usability and accessibility review, monitoring for recommendation errors, and a preregistered or otherwise documented analysis plan.

**Exit gate:** report participation, missingness, limitations, and adverse or confusing outcomes. Separate usability, prediction quality, recommendation utility, and learning gain as different outcomes.

## Cross-phase rules

- Keep a working end-to-end path ahead of dashboard breadth; add one vertical slice before polishing a large interface.
- Preserve reproducible seeds, configurations, data hashes, and model versions.
- Keep licensed research data isolated from commercial product paths until rights are checked.
- Preserve model lineage to source/release, license class, target definition, training config, model version, artifact digest, and scoped commercial-use eligibility review. Dataset deletion alone does not establish artifact eligibility.
- Do not add Deep Knowledge Tracing unless scale, sequence quality, and a clear comparison question justify it.
- Revisit scope when a gate fails; document the decision rather than quietly weakening the gate.

## Immediate next steps

1. Review the six candidate graph nodes and edge hypotheses with a mathematics educator.
2. Decide whether FoundationalASSIST's gated non-commercial terms fit the intended research path; otherwise review an alternative before downloading.
3. Define one source-specific label and event-order policy.
4. Complete the smallest baseline evaluation plan, then implement only that experiment.
5. Use the evidence and permissions from those steps to choose a first learner-facing vertical slice.

# Learning Outcomes and Evaluation

**Status:** Approved product outcomes with a proposed future evaluation framework. No intervention, participant study, external dataset, or learning result is reported here.

## Product goal

MindMap AI is an adaptive learning and study optimization platform. Its ultimate purpose is to help learners improve TYT Mathematics performance, improve faster, and reach learning goals with less study time. Next-response correctness prediction and knowledge-state estimation are intermediate capabilities that may support that purpose; neither is itself proof of learning benefit.

The three primary product outcomes are complementary and must be evaluated separately:

1. **Exam performance improvement** — better performance on a valid TYT Mathematics assessment.
2. **Study-time efficiency** — reaching a given performance level with less active study time.
3. **Long-term learning retention** — maintaining acquired knowledge after a meaningful delay.

Do not collapse them into one score by default. A future decision that prioritizes one outcome or combines them must state the trade-off and justify it before examining results.

## Constructs that must stay distinct

| Construct | What it represents | Suitable evidence | What it does not establish |
| --- | --- | --- | --- |
| **Observed response correctness** | Whether a learner's answer to one presented item meets a source/product-specific scoring rule. | The recorded response outcome with a declared attempt and assistance policy. | General topic mastery, learning gain, future exam performance, study efficiency, or retention. |
| **Estimated knowledge state** | A model's latent estimate for a topic or reviewed KC at a particular time. | A versioned model output derived from prior events; predictive calibration can be checked against later responses. | Ground-truth mastery. An estimate is not independently observed learning and can be wrong or miscalibrated. |
| **Actual learning gain** | Change in demonstrated knowledge or skill between a valid baseline assessment and a later assessment. | Comparable pre- and post-intervention assessments, ideally with a comparison condition. | A causal effect of MindMap AI without a credible intervention design and counterfactual comparison. |
| **Study-time efficiency** | The time or effort needed to reach a prespecified performance level, considered alongside achieved performance. | Reliable active-study logs plus a common, prespecified performance criterion and outcomes for learners who do not reach it. | A benefit from fewer clicks or less recorded app time if learning is lower or substantial off-platform study is unmeasured. |
| **Delayed retention** | Knowledge/skill still demonstrated after a declared delay, potentially including transfer to new but relevant items. | A delayed, valid assessment with intervening learning opportunities recorded. | Immediate learning, or retention uncontaminated by further study unless intervening exposure is controlled or measured. |

For the response-level prediction task, a pre-response probability concerns the next observed answer. `KnowledgeState.mastery_probability` is an estimate. A common posttest score is an observed performance measure. Improvement relative to a baseline is a learning-gain outcome. A delayed score is a retention outcome. These quantities answer different questions.

## Outcome definitions and candidate measures

### 1. Exam performance improvement

**Question:** Does assignment to adaptive recommendations improve performance on TYT Mathematics relative to a transparent non-adaptive study baseline?

Candidate primary measure: the between-condition difference in post-intervention score on the same secure, curriculum-aligned assessment or equated parallel forms, adjusted for a pre-intervention score. Report raw score distributions and an interpretable standardized effect with uncertainty where instrument properties permit. Record assessment blueprint, content coverage, scoring rule, reliability/equating evidence, and form assignment. If an actual TYT result is available and consented, it can be a separate outcome with its own confounding and timing limitations; do not substitute it silently for the common study assessment.

This can show comparative performance on the selected assessment under the study design. An immediate posttest alone does not show durable retention. Practice items shown repeatedly in the adaptive arm are not a fair sole outcome because exposure and difficulty differ by design. A score change within one arm alone cannot attribute the change to the recommendations.

### 2. Study-time efficiency

**Question:** Can learners reach a given performance criterion with less study time while preserving the achieved performance outcome?

Candidate measures:

- time from the start of the study period to the first attainment of a prespecified performance criterion on comparable checks;
- proportion reaching that criterion within the defined study period;
- final performance and active study minutes reported together;
- as a secondary summary, learning-score gain per active minute, with its numerator, denominator, uncertainty, and failures to reach the criterion shown separately.

Set the performance criterion, study window, stopping rule, and active-time definition before the study. Base the criterion on curriculum/expert review and assessment reliability, not a convenient result. Treat learners who do not attain it as not attained or appropriately censored at the common observation limit; do not calculate time-to-target only among successful learners. Report both the time outcome and performance so lower time cannot conceal lower learning. Ratios can be unstable and can hide this trade-off, so they are not a standalone success metric.

This measures efficiency only to the extent that app and off-platform study time are captured consistently. It does not establish delayed retention unless a delayed outcome is also measured.

### 3. Long-term learning retention

**Question:** Is knowledge demonstrated after study still available after a prespecified delay?

Candidate measures: delayed score on a secure parallel-form assessment, topic/KC-level retention where mapping and reliability support it, and change from immediate posttest to delayed test. Include transfer items that assess applying learning to unfamiliar but curriculum-relevant problems when validated. Report the delay between intervention and assessment and any study or instruction during that interval.

This measures performance at follow-up and its change from the immediate assessment. It does not isolate forgetting from subsequent study unless later exposure is controlled or measured. A state model's predicted retention is not itself observed retention.

## How relevant factors affect evaluation

- **Baseline ability and prior knowledge:** Measure them before assignment using an aligned pretest and, where appropriate, prior course/exam history. They strongly affect posttest scores and time to a criterion. Randomization can balance them in expectation; prespecified blocking/stratification and baseline-adjusted analyses can improve precision. Predeclare any subgroup analysis rather than searching for favorable subgroups after seeing results. Avoid interpreting raw change without considering baseline and measurement error.
- **Prior study and goals:** Record prior preparation, recent instruction, target score/goals, and previous exposure to the item pool when feasible. These affect the starting point and response to recommendations. Do not use post-assignment behavior as if it were a baseline covariate.
- **Study duration and dose:** Log active and elapsed time, sessions, idle time, recommendation exposure, answer attempts, help use, and completion. Measure off-platform study if the outcome concerns total study time. The assigned intervention's intention-to-treat effect should remain primary; comparisons limited to high-usage learners can be biased because usage is self-selected and may be affected by treatment.
- **Question difficulty and assessment form:** Use a common blueprint, secure parallel forms, or defensible equating. Record item exposure and form allocation. Adaptive recommendations may change the practice questions and their difficulty; therefore common outcome assessments must not simply repeat the intervention's selected items. Do not use difficulty estimates learned from the test outcomes being evaluated.
- **KC/topic prior knowledge:** A topic or source skill is not automatically a KC. Use a versioned, reviewed mapping. For model studies, distinguish cold-start from learners with history. For intervention outcomes, provide a common pretest and report topic coverage so aggregate gains do not reflect different content exposure alone.

## Proposed future intervention evaluation

Offline model evaluation and a real learner intervention answer different questions:

1. **Offline capability evaluation:** On a permitted, source-understood dataset, evaluate next-response probabilities and knowledge-state behavior using the existing leakage-controlled protocol. Report source-specific target semantics, temporal and learner-level splits, calibration, and BKT event coverage. This tests whether a model predicts recorded responses under that data-generating context. It does not test whether recommendations improve performance, reduce study time, or improve retention.
2. **Intervention evaluation:** When an appropriate TYT content set and participant safeguards exist, compare adaptive recommendations against a transparent non-adaptive baseline. A randomized between-learner design is preferred when feasible. Stratify or block assignment using pre-intervention performance/prior knowledge if prespecified. If assignment must occur by class or another cluster to limit sharing/contamination, account for that cluster design and its sample-size requirements. If randomization is not feasible, use a prespecified credible quasi-experimental design and state that residual confounding prevents a strong causal claim.

The comparison should keep constant the practice-item pool, explanations/feedback, interface access, assessment opportunity, and study window as much as possible. Define the only intended difference as the recommendation policy. The non-adaptive baseline should be a clear, documented rule (for example, a fixed curriculum sequence or transparent balanced schedule), not an intentionally weak condition. Record what each condition actually received and its dose. These are standard transparency requirements for interpreting an intervention/comparison contrast; [IES WWC author guidance](https://ies.ed.gov/ncee/wwc/Docs/ReferenceResources/WWC_Author_Guide_Jul2021.pdf) calls for reporting intervention components, timing, duration/dose, and what the comparison condition received.

Collect an aligned pre-intervention assessment, common immediate post-intervention assessment, active/elapsed study logs, item exposure and recommendation/acceptance logs, and a delayed assessment at a follow-up interval chosen for the learning context. Record additional instruction and study between posttest and follow-up. Prespecify outcome definitions, analysis populations, primary contrasts, exclusions, missing-data handling, and sample-size/power rationale before inspecting outcome differences. Report assignment, actual use, attrition, deviations, uncertainty, and adverse or confusing experiences. The IES guidance describes randomized and quasi-experimental designs for intervention evaluation; [CDC training evaluation guidance](https://www.cdc.gov/training-development/php/about/evaluate-training-measuring-effectiveness.html) also distinguishes pre/post evidence of change from a posttest-only proficiency snapshot and recommends delayed follow-up when retention is the question. These are methodological references, not evidence about MindMap AI.

Analyze assigned groups first (intention to treat). Keep usage-adherence analyses secondary and label their selection limitations. Pretest-adjusted posttest contrasts are preferable to treating within-group score changes as causal effects. If multiple schools/classes are used, handle clustering; if forms differ, document equating; if follow-up attrition differs between arms, report it and assess sensitivity. A causal claim requires a credible comparison and assumptions; a randomized assignment supports causal inference only when implementation and attrition do not undermine it. No study design or result is being claimed as completed here.

## Why prediction accuracy is not learning improvement

Accuracy, ROC-AUC, and Brier score assess how well a model predicts observed answers on the evaluation distribution. They do not estimate a counterfactual: how the same learners would perform if they received adaptive recommendations versus the non-adaptive baseline. A model can predict which learners or questions are easy without helping anyone learn. Recommendations can also change what questions learners see, how long they study, and which topics they practice; those treatment effects are not measured by an offline prediction score.

Prediction accuracy also depends on the target label, item mix, baseline ability, class balance, and data source. Better prediction can support a recommendation system, but it is an intermediate model capability. Demonstrating product benefit requires valid outcome measures and an intervention/comparison design; demonstrating retained benefit additionally requires delayed assessment. Do not infer causal learning improvement from correlations between app use and scores, pre/post change without a comparison, or prediction metrics alone.

## Data required by outcome

| Outcome/evidence | Required data |
| --- | --- |
| Response correctness prediction (intermediate) | Source-specific target definition and raw label/derivation; response event and item ID; question/KC mapping version; learner history strictly before response; valid event order; item metadata available before response; train/validation/test membership. |
| Estimated knowledge state (intermediate) | Above event history plus KC identity/mapping; model and state-update version; history cutoff; estimate timestamp; calibration/validation outcomes. The estimate must remain identified as model output. |
| Exam performance improvement | Pretest and common/equated posttest scores; test blueprint/form, scoring and reliability information; randomized assignment or comparison variables; baseline ability/prior knowledge; treatment exposure and attrition. |
| Study-time efficiency | Start/stop and active/idle study-time logs; sessions and interruptions; time to criterion; criterion and assessment versions; final performance; item difficulty/exposure; out-of-app study estimates; non-attainment/censoring information. |
| Long-term retention | Immediate and delayed assessment scores/forms; delay; topic/KC coverage; intervention assignment and exposure; intervening instruction, practice, and other study; follow-up completion/attrition. |

Participant data collection requires an approved privacy, consent/lawful-basis, access, retention, and security plan. Dataset selection remains postponed. Do not download external datasets or infer permissions from availability. The existing synthetic dataset is restricted to pipeline, schema, and software testing; it is not evidence of real learner improvement or generalization.

## Trade-offs between outcomes

The outcomes can move in different directions:

- Intensive practice on likely exam content may lift immediate performance while displacing spaced review that could support retention.
- A plan that minimizes recorded study minutes may omit difficult or broader content and lower exam performance.
- A plan that maximizes short-term score may increase time spent or favor recently practiced items over durable learning and transfer.
- A broad retention plan can require more time now while improving delayed performance.
- Different learners may face different trade-offs because of baseline knowledge, study goals, available time, and accessibility needs.

Report the three outcome estimates and uncertainty separately. A Pareto view or a prespecified multi-objective decision rule may be useful later, but any weights or priority order must be agreed with learners/educators before examining outcomes. No single composite is approved here.

## Limitations and threats to validity

- **Construct validity:** A test may not represent the full TYT blueprint, calibrated difficulty, transfer, or retained knowledge. Practice accuracy and a latent estimate are not substitutes for external assessment.
- **Confounding and selection:** Prior knowledge, motivation, access to tutoring, device/connectivity, and study goals affect both use and outcomes. Observational use-score associations are not causal.
- **Intervention fidelity and contamination:** Learners may ignore recommendations, share materials, use external tutoring, or receive different instruction. Record implementation and actual exposure.
- **Time measurement:** App-active time omits paper study, pauses, distractions, and other preparation. Self-report introduces recall error. Lower logged time may not mean lower total effort.
- **Assessment effects:** Repeated testing can itself support learning; repeated items create familiarity; unequal form difficulty and item exposure can bias comparisons.
- **Attrition and missingness:** Learners missing a delayed test may differ systematically. Report differential attrition and use prespecified sensitivity analyses rather than assuming missing outcomes are harmless.
- **Generalizability:** A study's participants, school context, content bank, language, and exam edition may not represent all TYT learners or future product use.
- **Model and graph uncertainty:** Topic/KC mappings, difficulty, predictions, and recommendations may be wrong or drift. Show model and graph versions and avoid overconfident explanations.
- **Multiplicity and trade-offs:** Three primary outcomes, multiple subgroups, topics, and timepoints increase false-positive risk and can encourage selective reporting. Predeclare outcome hierarchy and report all approved primary outcomes.
- **Synthetic-data limits:** Synthetic rows do not represent authentic learning trajectories and cannot establish generalization, intervention effects, or any of the three product outcomes.

## Open decisions

1. Which secure, curriculum-aligned assessments and parallel-form/equating approach can measure TYT Mathematics performance without unauthorized question use?
2. What externally justified proficiency criterion and common study horizon will define time-to-target efficiency?
3. What follow-up interval and intervening-study tracking are meaningful for retention?
4. What population, study setting, randomization unit, comparator details, and power assumptions are feasible and ethically approved?
5. How will total study time, including off-platform work, be measured consistently?
6. Which outcome is primary for each future study, and how will the three outcome estimates be presented without an unvalidated composite?
7. What participant data and privacy/consent safeguards are required?

## Research references

- [IES What Works Clearinghouse Reporting Guide for Study Authors](https://ies.ed.gov/ncee/wwc/Docs/ReferenceResources/WWC_Author_Guide_Jul2021.pdf) — intervention/comparison conditions, implementation, duration/dose, and transparent study reporting.
- [CDC Evaluate Training: Measuring Effectiveness](https://www.cdc.gov/training-development/php/about/evaluate-training-measuring-effectiveness.html) — pre/post versus post-only assessment and delayed follow-up as one general evaluation reference. Its workplace-training context is not direct TYT evidence.
- [IES What Works Clearinghouse Evidence Standards](https://ies.ed.gov/ncee/wwc/Docs/referenceresources/wwc_version1_standards.pdf) — examples of randomized and quasi-experimental intervention designs. The document's standards/version are referenced as design guidance, not as a claim that a future study meets WWC standards.

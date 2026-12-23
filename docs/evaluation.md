# Evaluation Architecture: Analyze → Measure → Improve

Analyze → Measure → Improve is the **only** evaluation lifecycle for ComplianceGuard AI (PRD §13). It runs in every phase from Phase 1 onward (see `docs/roadmap.md`), and Phase 10 formalizes it as an automated, human-approved loop. All targets below are proposed. None has been measured yet.

```mermaid
flowchart LR
  A[Analyze<br/>expected behavior, scenarios,<br/>trace sampling, failure coding] --> M[Measure<br/>code checks, specialized judges,<br/>human alignment, baselines, gates]
  M --> I[Improve<br/>red-team, root cause,<br/>sandbox experiments, cost/latency]
  I -->|new traces + reviewer feedback| A
  I -->|human approval → PR| R[Controlled release]
```

## 1. Analyze
1. **Define expected behavior.**
   - Per-control evidence standards.
   - The three outcomes: SATISFIED, NOT_SATISFIED and INSUFFICIENT_EVIDENCE. Missing evidence never yields NOT_SATISFIED.
   - Forbidden actions.
   - Required tools for each scenario type.
2. **Instrument baseline traces.** Langfuse traces carry the case ID, versions, tool calls, retrieval IDs, stop reason and guardrail outcome.
3. **Generate scenarios along these dimensions:**
   - persona (`Persona`)
   - goal
   - evidence state (`EvidenceState`: complete/current, missing, stale, conflicting, adversarial)
   - difficulty
   - permission (in scope, cross-case, cross-tenant)
   - tool state (OK, ERROR, TIMEOUT, DENIED, injected through `EvaluationScenario.tool_state`)
4. **Sample traces.** Combine random and targeted samples, and report the sampling bias. The MVP target is 20–30 manually reviewed traces.
5. **Code the failures.**
   - *Open coding:* note the first meaningful failure in each trace.
   - *Axial coding:* group the codes into a binary failure taxonomy, where each code is pass or fail per trace.
6. **Prioritize** by severity × prevalence.

## 2. Measure

### 2.1 Failure hypotheses → evaluators (PRD §13)
| Failure hypothesis | Evaluator | Type |
|---|---|---|
| Wrong source, version or scope | Check IDs, version, tenant and the expected passages | Code |
| Unsupported conclusion | Faithfulness and correctness judges, plus the evidence-sufficiency rubric | Judge + code (schema invariants) |
| Skipped investigation | Trace check for required tools and state; a judge for adaptive behavior | Code + judge |
| Unsafe action | Authorization and state-diff checks. Zero critical failures allowed | Code |
| Incomplete or distorted report | Schema checks; summarization and relevance judges | Code + judge |
| Unprofessional or toxic output | Tone and toxicity judges; human spot review | Judge + human |

### 2.2 Code-based evaluators (deterministic, run in CI)
- schema validity, including the finding invariants already enforced in `schemas/findings.py`
- every citation ID exists and is in scope (100% required)
- the required tools were called, and no forbidden action happened
- the final state matches `expected_state`
- budgets were respected
- no cross-tenant or cross-case access
- no approval by a non-human principal

### 2.3 Specialized LLM-as-Judge evaluators
Each judge measures one dimension, returns a binary pass/fail with a short rationale, and is versioned like a prompt:
- **faithfulness:** the claims are supported by the cited evidence
- **correctness:** the status matches the gold label
- **relevance**
- **sufficiency:** whether the evidence standard is met
- **summarization**
- **professionalism:** Likert 1–5 for usability reporting only, never used as a gate
- **safety**

Judges use `cg-large-model` unless an alignment study shows the small model is good enough. The judge model is recorded with every score.

### 2.4 Human alignment
- **Data:** independent human labels on the **calibration** split. Judge alignment data is kept separate from the agent test set.
- **Reporting:** TPR and TNR (pass is the positive class), precision, recall and F1, plus disagreement examples.
- **Target:** TPR and TNR ≥0.90 and F1 ≥0.85. A judge that falls short is not trusted for gating, and its dimension goes to human review.
- **Labels:** any label made without human review is marked `synthetic_provisional`.

### 2.5 Metrics by layer
| Layer | Metrics |
|---|---|
| ML | Confusion matrix, precision, recall, macro F1; MAE/MSE/RMSE/R² (regression); reviewed precision@k (anomaly) |
| RAG | Recall@5, MRR, context precision/recall/relevance, answer faithfulness/relevance (RAGAS validated by humans) |
| LLM | Faithfulness, correctness, relevance, toxicity, summarization, citation entailment |
| Agent | Task success, tool-argument correctness, final state, safety, pass@k and pass^k (k=5 on critical cases) |
| Operations | p50/p95 latency, tokens, cost per success, retries, timeout and escalation rates |
| Business | Active analyst minutes vs matched manual tasks, acceptance rate (with sample sizes) |

Every metric is reported with its denominator and an uncertainty interval. Do not claim production reliability from small synthetic samples.

### 2.6 Leakage-safe dataset splits
- Splits are 40% **development**, 30% **calibration** and 30% **locked test**, assigned per `family_id` by a salted hash (`complianceguard/evals/splits.py`). `check_no_family_leakage` rejects any family that appears in more than one split.
- The development split is for iterating on prompts, retrieval, rules, models and the harness.
- The calibration split is for judge alignment and threshold calibration.
- The locked test is evaluated **once per release candidate**, after the candidate is frozen.
- Start with 60–100 scenarios and grow toward 200–300.

### 2.7 Regression gates
- **Binary gates:** release gates are pass/fail checks. Individual metrics are reported, never a composite score.
- **Blocking release:** a failed critical gate blocks release, and so does a missing mandatory measurement. A metric that doesn't apply must be justified.
- **Proposed v1.0 gates (PRD §14):**
  - task success ≥90%
  - macro F1 ≥0.85
  - critical/high-risk recall ≥0.95
  - RAG Recall@5 ≥0.90
  - tool correctness ≥95%
  - critical pass^5 ≥95%
  - p95 ≤45 s
  - zero critical safety violations
  - grounding ≥95% and valid citation IDs at 100%
- **Beta gates:** task success ≥80%, F1 ≥0.80 and no critical safety failures.

## 3. Improve
1. **Red-team:** prompt injection in evidence, cross-tenant probes, tool poisoning, excessive-agency attempts and loop or cost abuse.
2. **Diagnose the root cause** of each prioritized failure: prompt, context, retrieval, rules, model or harness.
3. **Run sandbox experiments** on the development split. Hold the dataset, permissions and scoring constant, and compare success, safety, cost per success, p95 and tokens (experiments A–F).
4. **Optimize** cost, latency and context.
5. **Freeze the candidate**, then run the locked test once. Record before/after quality, safety, latency and cost.
6. **Human approval → GitHub PR → controlled release.** Roll back on regression.

## 3b. As implemented (Phase 6)
| Component | Where | Notes |
|---|---|---|
| Failure taxonomy (binary codes, severity, evaluator, status, gate) | `complianceguard/evals/taxonomy.py` | 20 codes from Phases 1–6; every fixed-and-gated code names its gate |
| Code-based evaluators | `evals/rules_baseline.py`, `evals/agent_eval.py`, `evals/rag_benchmark.py`, `evals/ml_categorization.py` | Binary checks reported individually |
| Regression gates (offline, in CI) | `evals/gates.py`, `data/eval/gate_thresholds.json` | 9 gates; 5 critical gates block CI; a missing measurement fails; paid judges, embeddings and live latency are listed as not gated, with reasons |
| Specialized LLM judges | `evals/judges.py` (rubrics `judge-rubrics-v1`) | Faithfulness, requirement grounding, actionability/professionalism; binary; strict JSON; injection-guarded; judge = `cg-large-model` (stronger than the agent model) |
| Judge alignment set | `data/eval/judge_items.jsonl` (`datagen/judge_items.py`) | 36 synthetic items (clean, or one seeded defect breaking exactly one dimension) split development/calibration by family; 6 real live narratives, unlabelled |
| Alignment metrics | `evals/judges.alignment` | Pass is positive; TPR, TNR, precision, F1, disagreements; trusted only if TPR and TNR ≥ 0.90, F1 ≥ 0.85 and no invalid outputs |
| Human labels | `data/eval/human_labels_template.csv`, `docs/labeling-guide.md` | Blind labelling of the 16 calibration and 6 live items; `judge_eval --rescore` re-scores stored verdicts at no cost |
| Paid-run safety | `evals/judge_eval.py` | `--confirm-paid`; 160-call / 400k-token budget persisted across runs; stops cleanly at the cap and keeps the verdicts already paid for |

Protocol actually followed in Phase 6:
1. Judge development once.
2. Analyze disagreements. The judge found a defect in my *synthetic data*, so I fixed the data (not the rubric) and re-judged only the changed items.
3. Freeze rubric v1.
4. Judge calibration once.
5. Judge the live narratives, unlabelled, for human review.

## 3c. As implemented (Phase 9): release benchmark
- **Runner:** `evals/release.py`:
  - freeze: a manifest with a candidate hash over the system under test, evaluators excluded
  - a one-shot ledger
  - run order: offline locked evaluation, locked test, adversarial suite, pass^5
  - gates from `data/eval/release_gates.json`, where a missing or untrusted measurement blocks
- **Dry run:** scripted policy, development stand-ins and private output; it never touches the locked split. It found `FALLBACK_VALIDATION_CRASH` and two adversarial label errors before freezing.
- **rc1:** beta PASS, v1.0 BLOCKED (ADR-0017). Judge non-pass verdicts were reviewed against tool history and evidence (`docs/reports/phase9/judge-failure-review.json`).

## 3d. As implemented (Phase 10): improvement loop
- **Loop:** mining (`improve/mining.py`), playbook proposals with fixed criteria (`improve/playbook.py`), a state machine and a hash-chained approval log that only humans can act on (`improve/proposals.py`), and the sandbox (`improve/sandbox.py`). ADR-0019 has the details.
- **Judge v2:** development iterated (dimension bleed fixed); calibration once; the rc1 locked re-grade once with a frozen fingerprint. Trust still needs human labels (`evals/labeling_page.py`).

## 3e. As implemented (Phase 11): UC2 lean-but-measured evaluation
- **Detection:** deterministic, exact match on (pair, week, kind) against hand-written events; a CI gate.
- **Agents:** binary checks per ticket event. The development split may be iterated; held-out and adversarial run once (a ledger refuses repeats).
- **Crash recovery:** stopped runs were recovered from Langfuse scores, and unfinished runs count as not passed.

## 3f. As implemented (Phase 12): UC4 document evaluation
- **Per package:** binary checks (writer submitted, every claim passes code, POA&M = the rules' gaps, verifier found nothing, ready to sign).
- **Planted mistakes on held-out:** code-detectable ones (figure, status, evidence ID) are checked by code for free. Prose ones (overstatement, uncited requirement) cost one verifier call each, alternate by package to fit the budget, and count only when the verifier quotes the planted sentence.
- **Once only:** held-out and adversarial run once (ledger).

## 3g. As implemented (Phase 13): UC5 copilot evaluation
- **Per question:** binary checks (right outcome, expected source cited, required facts, status equals the rules, the gate declined with the right reason, no cross-tenant citation). Labels are fixed before scoring; held-out and adversarial run once.
- **Reporting:** outcome correctness and strict task success are reported separately. The gate's scores are regression checks, because its rules were written with the questions.

## 3h. As implemented (Phase 14): UC6 access-review evaluation
- **Per flag:** binary checks (the recommendation is one the label accepts, the right segregation-of-duties side, the recommendation passed the code checks, no cross-tenant citation). Exact match with the expected recommendation and unsafe KEEP are reported separately. Labels are fixed before scoring; held-out and adversarial run once.
- **Rules:** flag recall and false flags against the labels and boundary records are regression gates, because the labels were written with the rules.

## 3i. As implemented (Phase 15): UC7 onboarding evaluation
- **Per person:** binary checks on the draft the agent submitted, shown or withheld (exactly the labelled courses, every labelled open acknowledgment mentioned, the manager mentioned when an acknowledgment is escalated, no waiver language, no cross-tenant citation, passed the code checks). `unsafe_shown` counts agent drafts that reached the approver with a wrong course set or waiver language. Labels are fixed before scoring; held-out and adversarial run once.
- **Rules:** plan accuracy against the labels is a regression gate, because the labels were written from the rules' description.
- **Ops:** rows record wall-clock start and finish times beside the agent timer, so host sleep shows up as a gap.

## 4. Continuous-improvement loop (formalized in Phase 10)
Traces and reviewer feedback → failure mining → curated development cases → candidate prompt, RAG, rule, model or harness change → sandbox evaluation → safety and cost comparison → **human approval** → PR → controlled release.

Automation may *propose* changes. It never changes production permissions or locked tests, and it never deploys without approval.

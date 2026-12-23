# Implementation Roadmap

Phases map to the PRD's release plan (§3): v0.1, v0.2, v0.3 and v1.0. Each phase ends with a completion report and a human review before the next one starts.

**Analyze → Measure → Improve runs in every phase from Phase 1 onward.** Each phase analyzes its own failures, measures them against a baseline and makes a human-approved improvement. Phase 10 doesn't introduce improvement. It *formalizes* the advanced loop, which runs automatically and stays human-approved.

Estimates are rough figures for Claude Code-assisted work. Human review and cloud setup may add time. The PRD's budget is 30–40 h for the core MVP plus 10–15 h of shared foundation.

| Phase | Release | Est. hours | Status |
|---|---|---|---|
| P0 Foundation | — | 4–6 | **Complete** (PR #1, awaiting merge) |
| P1 Source verification, synthetic data, rules baseline, tracing | v0.1 | 6–8 | **Complete, pending review**; source text awaits human confirmation |
| P2 Supervised ML baseline (+ optional regression and anomaly detection) | v0.1 | 4–6 | **Complete, pending review** (LLM arm stubbed; Isolation Forest deferred) |
| P3 RAG and retrieval benchmark | v0.2 | 4–6 | **Complete, pending review** (framework text still pending verification) |
| P4 MCP server and single-agent harness | v0.2 | 6–8 | **Complete, pending review** (v2 harness not yet measured live) |
| P5 FastAPI, approval endpoint, Streamlit review UI | v0.3 | 4–6 | **Complete, pending review** |
| P6 Evaluation: failure taxonomy, evaluators, judge alignment | v0.3 | 5–7 | **Complete, pending review** (human labels pending) |
| P7 Multi-agent comparison and model/harness experiments | v0.3 | 3–5 | **Complete, pending review** (ADR-0015 proposed; prices unverified) |
| P8 UC3 limited cross-framework mapping | v0.3 | 3–4 | **Complete, pending review** (NIST gold rows await confirmation) |
| P9 CI eval gates, proposed Azure deployment, demo | v1.0 | 3–5 | Planned (cloud needs approval) |
| P10 Formalized continuous-improvement loop | v1.0+ | 2–4 | Planned |
| **Total** | | **44–65** | PRD: 40–55 h (core + foundation). The upper range covers UC3, review and rework |

---

## P0 — Product and technical foundation
- **Deliverables:**
  - CLAUDE.md
  - architecture, roadmap, evaluation, security, UC1 scope and assumptions docs
  - ADR-0001–0010
  - the `complianceguard/` package skeleton
  - typed schemas
  - deterministic authorization, approval, audit, redaction and budgets
  - config, `.env.example` and pinned constraints
  - offline tests
  - CI
- **Acceptance criteria:**
  - offline tests and ruff pass
  - `.env` is ignored and untracked
  - the hashes of the preserved files are unchanged
  - no paid calls were made
- **Dependencies:** none.

## P1 — Source verification, synthetic UC1 dataset, rules baseline, tracing (v0.1; CG-01, CG-02, CG-08, CG-B01/B02)
- **Deliverables:**
  1. **Source verification manifest** (`data/sources/manifest.json`) for NIST SP 800-171 Rev. 2, SP 800-171A and the CMMC L2 Assessment Guide. It records URI, version, effective date, section, SHA-256, verifier and date. Verified requirement and objective text for 3.5.3, 3.3.1 and 3.3.2 goes in `uc1_scope.json`.
  2. **Synthetic tenant:** systems, IdP and logging configurations, evidence (current, stale, missing, conflicting and adversarial), and 60–100 `EvaluationScenario`s with family-level splits.
  3. **Rules engine** producing `EvidenceSufficiency` for freshness, coverage, scope and explicit configuration values, plus an escalation reason when it can't decide.
  4. **Langfuse tracing wrapper** with redaction, plus CG-01 case intake validation.
- **A→M→I:**
  - *Analyze:* review the rules' outputs on development cases and open-code the misclassifications.
  - *Measure:* confusion matrix and per-class precision and recall against provisional labels.
  - *Improve:* adjust the rules and record before/after on the development split only.
- **Acceptance criteria:**
  - every control text field is VERIFIED with full provenance, or else remains pending and is explicitly excluded
  - no family leaks across splits
  - a rules baseline report exists, with sample sizes
  - one traced run is visible in Langfuse
- **Dependencies:** P0, and a human verifier for the sources.
- **Outcome (2026-12-18):**
  - **Sources:** the manifest records both NIST PDFs (SHA-256; both withdrawn by NIST on 2024-05-14 and superseded by Rev. 3). 15 extracts (3 requirements, 12 objectives) are staged as `AWAITING_HUMAN_CONFIRMATION`. Promoting them is a single command once a human confirms.
  - **Dataset:** `uc1-synth-v1` has 72 scenarios in 36 families, split 26 development / 20 calibration / 26 locked test, with no family leakage.
  - **Rules engine:** `uc1-rules-v2`, with intake validation (CG-01) and the redacting Langfuse tracer.
  - **A→M→I:** reviewing rule traces with targeted probes found 4 defects in v1, all fixed in v2. The development split scores 26/26 for both v1 and v2. See `docs/reports/phase1-analyze-measure-improve.md`.
  - **Langfuse:** one smoke trace was confirmed received through the API, with the content check showing no evidence text.
  - **Acceptance criteria:**
    - "Text VERIFIED or explicitly pending": *met as pending*.
    - "No family leakage": *met*.
    - "Rules baseline report with sample sizes": *met*.
    - "One traced run in Langfuse": *met*.

## P2 — Supervised ML baseline (v0.1; CG-B03)
- **Deliverables:**
  - TF-IDF logistic regression for evidence sufficiency and category, compared with rules (and optionally a compact transformer)
  - a held-out report on calibration data
  - optional remediation-days regression and an Isolation Forest P1 spike
- **A→M→I:**
  - *Analyze:* error analysis by evidence state.
  - *Measure:* macro F1 and per-class precision and recall, with confidence intervals.
  - *Improve:* features and thresholds, with the locked test untouched.
- **Acceptance criteria:** a reproducible training script, versioned model artifacts, and a report that states the sample size and the limitations of synthetic labels.
- **Dependencies:** P1 data.
- **Outcome (2026-12-18):**
  - **Scope change (user decision):** the task became evidence *categorization* (claim type plus control) rather than sufficiency, since text-only evidence can never establish sufficiency under ADR-0003.
  - **Corpus:** `uc1-text-v1` has 330 examples in 66 template families, split by template, so held-out phrasings are unseen.
  - **Comparison:** keyword rules vs TF-IDF LR, plus an LLM slot exercised offline only (no paid calls).
  - **Triage:** a rules → ML step that annotates escalated cases but never changes a finding's status.
  - **Regression spike:** median vs linear vs random forest. Isolation Forest is deferred.
  - **Models:** rebuilt deterministically from the versioned data, so no pickled artifacts are committed.
  - **A→M→I:**
    - Iteration 1: TF-IDF LR reached 0.46 calibration macro F1, against keyword rules at 0.84.
    - Development-only error analysis found spurious slot and style features.
    - Iteration 2, adding keyword cues as features, tied keyword rules on development folds (0.666 vs 0.676). It scored 0.90 vs 0.84 on calibration, but that's a second look and the confidence intervals overlap.
    - **No evidence yet that ML beats the keyword rules.** See `docs/reports/phase2-analyze-measure-improve.md`.
  - **Acceptance criteria:** reproducible training *met*; versioned data and configurations *met*, with models rebuilt instead of stored; report with sample sizes and limitations *met*.

## P3 — RAG (v0.2; CG-B04)
- **Deliverables:**
  - approved-only ingestion with hashes and versions
  - a local vector baseline
  - a hybrid BM25 + vector variant
  - chunking and top-k experiments
  - tenant and access filtering
  - a retrieval benchmark (Recall@5 and MRR)
- **A→M→I:**
  - *Analyze:* label retrieval failures as wrong version, wrong scope or a missed passage.
  - *Measure:* Recall@5, MRR, and context precision and recall.
  - *Improve:* chunking and reranking.
- **Acceptance criteria:**
  - a benchmark report
  - an "abstain when there's no source" test
  - a cross-tenant retrieval negative test
- **Dependencies:** P1 verified corpus.

- **Outcome (2026-12-18):**
  - **Ingestion:** approved-only, with the hash check. The unapproved draft was rejected, and the pending NIST text is ingested but never citable.
  - **Retrieval:** NumPy exact search (ADR-0011), with tenant filtering before scoring.
  - **Benchmark:** 4 chunking strategies × 4 retrievers.
  - **Selected:** section chunks + `cg-embedding-model`. Development R@5 1.00 / MRR 0.96. Calibration R@5 0.92 vs BM25's 0.67, and paraphrased-query recall 0.83 vs 0.33.
  - **Grounding gate v2:** no citation substitution. Wrong-source citations went from 2 to 0 on development and 4 to 0 on calibration.
  - **Cross-tenant leaks:** 0.
  - **Paid usage:** 2 embedding requests, 5,655 tokens (within the approved cap).
  - **Report:** `docs/reports/phase3-analyze-measure-improve.md`.
  - **Acceptance criteria:** benchmark report *met*; abstain-when-no-source test *met*; cross-tenant negative test *met*.

## P4 — MCP server and single-agent harness (v0.2; CG-03, CG-04, CG-07, CG-B05)
- **Deliverables:**
  - the seven typed MCP tools with mock connectors
  - the `bind_tool_call` scope boundary
  - the state-machine harness with budgets, checkpoints and bounded retries
  - small/large routing
  - the prompt contract v1
  - an end-to-end traced case
- **A→M→I:**
  - *Analyze:* sample 20–30 traces, then open-code and axial-code the first failures.
  - *Measure:* code checks on required tools, the final state and forbidden actions.
  - *Improve:* fix the harness first (ADR-0005).
- **Acceptance criteria:**
  - tests for tool errors, timeouts and cross-case access
  - INSUFFICIENT_EVIDENCE with a next action on unresolved gaps
  - no budget overrun
- **Dependencies:** P1–P3.

- **Outcome (2026-12-18):**
  - **Built:**
    - 7 typed tools behind `execute_tool`: trusted scope, deny-by-default, rules own the status, citations validated, idempotent drafts, audited
    - the official MCP SDK v2 server
    - a custom state-machine harness with PRD budgets, checkpoints, safe completion and submit-to-PENDING_REVIEW
    - a versioned prompt contract and code-based agent evaluators (ADR-0012)
  - **Offline (scripted baseline, 26 development cases):** 26/26.
  - **Live, capped (`cg-small-model`, 6 development cases):**
    - 6/6 task success (CI 0.61–1.00)
    - 30/30 valid tool calls; the prompt injection was ignored
    - 87,312 tokens over 30 calls
    - run p95 64.8 s, which **misses** the proposed ≤45 s target
  - **A→M→I:**
    - offline defects fixed: fault leak across sessions, task parse ambiguity
    - live findings: token metrics redacted in traces (fixed); latency (harness v2 removes the summary turn, −23% model calls offline, projected p95 52.5 s); uncited paraphrase of pending requirement text (open)
  - **Report:** `docs/reports/phase4-analyze-measure-improve.md`.
  - **Acceptance criteria:**
    - tool error, timeout and cross-case tests *met*
    - INSUFFICIENT_EVIDENCE with a next action on unresolved gaps *met*
    - no budget overrun *met*

## P5 — Application layer and human-in-the-loop (v0.3; CG-06, CG-09, CG-B06)
- **Deliverables:**
  - FastAPI with auth (a stub, with Entra ID as an option) that builds the trusted `RequestContext`
  - case intake
  - a separate review endpoint
  - persistent draft and approval state
  - the Streamlit review UI
- **A→M→I:**
  - *Analyze:* where reviewers disagree with drafts.
  - *Measure:* the override rate and time spent in review.
  - *Improve:* the explanations shown in the UI.
- **Acceptance criteria:**
  - negative tests for unauthorized writes and approvals
  - state-diff tests
  - an audit record for every review
- **Dependencies:** P4.

- **Outcome (2026-12-18):**
  - **Backend:** FastAPI with signed dev-only tokens; SQLite persistence (parameterized queries; append-only audit re-verified on load).
  - **Review path:** the separate review endpoint is the only state-changing path. Segregation of duties is enforced: requesters and runners can't decide their own cases.
  - **Isolation and integrity:** other tenants get 404; re-runs are refused once a draft is under review or decided.
  - **UI:** the Streamlit review UI is a thin client.
  - **API runs:** scripted agent only (ADR-0013).
  - **Tests:** 15 app tests, including the state-diff invariant, audit tamper detection and a UI smoke test; 275 tests in total.
  - **Report:** `docs/reports/phase5-analyze-measure-improve.md`.
  - **Acceptance criteria:** negative tests for unauthorized writes and approvals *met*; state-diff tests *met*; an audit record for every review *met*.

## P6 — Evaluation: Analyze and Measure, formalized (v0.3; CG-08, CG-B07)
- **Deliverables:**
  - the binary failure taxonomy
  - code evaluators
  - specialized LLM-as-Judge evaluators (faithfulness, correctness, relevance, sufficiency, summarization, professionalism and safety)
  - human alignment on the calibration split
  - CI regression gates
- **Acceptance criteria:**
  - an alignment report giving TPR, TNR, precision, recall and F1 with disagreement examples
  - judges below a TPR/TNR of 0.90 route to human review
- **Dependencies:** P4 traces and human labelers.

- **Outcome (2026-12-18):**
  - **Taxonomy:** 24 binary codes.
  - **Regression gates:** 9 offline gates in CI, 5 critical. My BM25 wrong-source baseline was corrected from 0 to the measured 6 and logged as an open finding.
  - **Judges:** three binary `cg-large-model` judges, 147 calls and 113k tokens.
  - **Alignment (synthetic, provisional):** development 20/20 after a judge-found data fix. Calibration faithfulness TPR **0.80**, so **not trusted** and routed to human review; grounding and actionability 1.00, but with only 4 and 2 negatives.
  - **Live judging** surfaced `RETENTION_POLICY_MISMATCH` (a product gap) and `JUDGE_CONTEXT_INCOMPLETE`.
  - **Human labels pending:** sheet and guide are ready; re-scoring costs nothing.
  - **Report:** `docs/reports/phase6-analyze-measure-improve.md`.
  - **Acceptance criteria:**
    - alignment report with TPR, TNR, P/R/F1 and disagreements *met (synthetic, provisional)*
    - judges below 0.90 routed to human review *met*
    - human labels *pending*

## P7 — Multi-agent and model/harness experiments (v0.3; CG-05)
- **Deliverables:**
  - experiments A–F (small vs large, basic vs optimized harness, cascade vs multi-agent) on identical development cases
  - a Pareto report of success, safety, cost per success, p95 and tokens
- **Acceptance criteria:** the candidate is frozen before the locked test, and the decision is recorded by updating ADR-0002 and ADR-0004.
- **Dependencies:** P6.

- **Outcome (2026-12-18):**
  - **Experiments A–F** on 6 development cases: 139 agent calls and 338k tokens, plus 108 judge calls and 86k tokens.
  - **Task success saturated at 6/6.** Contract completeness separated the configs: the basic harness dropped remediation (A 1/3, B 0/3), while the optimized harness got 3/3. **The harness matters more than the model.**
  - **Latency:** the large model plus optimized harness (D) had run p95 11.4 s; the small model plus optimized harness (C) had 45.8 s.
  - **Cascade:** 0 escalations.
  - **Multi-agent (F):** fewest tokens per success and 0 uncited paraphrases, but more calls.
  - **Constrained selection front:** D and F.
  - **Fixes:** the evaluator order assumption and a missing remediation check, plus a new gate.
  - **Decision:** ADR-0015 is **proposed**; the choice between D and C waits on price verification.
  - **Report:** `docs/reports/phase7-analyze-measure-improve.md`.
  - **Acceptance criteria:** candidate frozen before the locked test *met* (the locked test wasn't used); decision recorded *met (proposed)*.

## P8 — UC3 limited: regulatory intelligence and cross-framework mapping
- **Deliverables:**
  - retrieval over versioned controls
  - classification of overlap as full, partial or none between 800-171 Rev. 2 and CMMC L2 for the UC1 controls
  - citations
- **A→M→I:** mapping errors are analyzed and measured against human-labelled pairs.
- **Acceptance criteria:** every mapping cites both sources, and an uncertain mapping goes to review.
- **Dependencies:** P3, plus a verified CMMC source.

- **Outcome (2026-12-18):**
  - **Scope change (repo owner):** Rev. 2 ↔ **Rev. 3**, because CMMC L2 maps one-to-one to Rev. 2.
  - **Gold:** NIST's own change analysis (21 rows in the 3.3 and 3.5 families), staged for confirmation.
  - **Change category:** LLM 18/20 (macro F1 0.85), embeddings 17/20, rules 15/20.
  - **Overlap:** LLM 20/20.
  - **Withdrawn targets:** 3/3 for every method.
  - **Gates:** a new critical withdrawn-detection gate.
  - **Flagged for review:** a possible NIST label inconsistency (3.5.2).
  - **Report:** `docs/reports/phase8-analyze-measure-improve.md`.
  - **Acceptance criteria:**
    - every mapping cites both sources *met*: LLM quotes are verified verbatim, and non-verbatim quotes go to review
    - uncertain mappings route to review *met*

## P9 — Release benchmark, CI gates, proposed cloud deployment, demo (v1.0; CG-B08, CG-B09)
- **Deliverables:**
  - the locked-test report
  - the adversarial suite
  - pass^5 on critical cases
  - Container Apps deployment (**only after explicit approval and a cost review**)
  - a smoke test
  - the PRD Appendix C demo
- **Acceptance criteria:** all critical gates pass or the release is blocked, and the README reports measured results with sample sizes.
- **Dependencies:** P1–P8.
- **Outcome (2026-12-18): complete, pending review.**
  - **Release:** rc1 (config D) frozen at `fe806d7` and the locked test run once. Beta **PASS**; v1.0 **BLOCKED**, by the untrusted grounding judge only (ADR-0017).
  - **Adversarial suite:** 10 cases, 10/10, 0 critical violations in 51 runs.
  - **CI gates v1.4:** 14 gates, 7 critical, including the scripted adversarial suite.
  - **Foundry and Langfuse:** 8 agents registered in Foundry, with Langfuse agent observability (ADR-0018).
  - **Deployment:** the Azure Container Apps proposal is validated offline but **not deployed**; deploying needs approval and verified prices.
  - **Demo:** the Appendix C script is in `demo/README.md`.
  - **Report:** `docs/reports/phase9-analyze-measure-improve.md`.

## P10 — Formalized continuous-improvement loop (CG-B10)
- **Deliverables:** an automated pipeline: traces and reviewer feedback → failure mining → curated development cases → candidate change → sandbox evaluation → safety and cost comparison → **human approval** → PR → controlled release, with rollback.
- **Constraint:** automation may propose changes. It never rewrites production permissions or locked tests.
- **Acceptance criteria:** a before/after report, a rollback plan, and an audit trail of approvals.
- **Dependencies:** P6 and P9.
- **Outcome (2026-12-20): complete, pending review.** The loop is built (ADR-0019).
  - **Mining:** 30 signals from Langfuse, the review store and reports.
  - **IMP-0001, judge context and rubrics v2:** rc1 non-pass verdicts 17 → 3. Met 6 of 7 pre-set criteria; SANDBOX_EVALUATED, awaiting a human decision.
  - **IMP-0002, writer v2:** proposed, sandbox deferred.
  - **Acceptance criteria met:** the before/after report (`docs/reports/phase10/before-after.md`), rollback plans in each proposal, and a hash-chained approval log (`docs/improvements/approvals.jsonl`).
  - **Report:** `docs/reports/phase10-analyze-measure-improve.md`.
  - **UC1 v1.0** still needs human judge labels and an rc2 run.

## P11 — UC2 continuous compliance monitoring and remediation (scope extension, ADR-0020)
- **Deliverables:**
  - a weekly monitor (expiring or expired evidence, status drift, MFA-exemption violations)
  - two agents (`cg-uc2-monitor`, `cg-uc2-ticket-writer`)
  - a human ticket queue
  - a lean-but-measured evaluation
  - Foundry and Langfuse visibility
  - a dashboard tab
- **Outcome (2026-12-21): complete, pending review.**
  - **Detection:** 30/30, 0 false alarms.
  - **Held-out (once):** 12/12 on every check.
  - **Adversarial:** 3/3 completed runs passed, 1 infrastructure failure.
  - **Gates:** 17, 11 of them critical (corrected in Phase 13; first reported as 10).
  - **Report:** `docs/reports/phase11-analyze-measure-improve.md`.

## P12 — UC4 SSP, SAR and POA&M generation (scope extension, ADR-0021)
- **Deliverables:**
  - rules-built fact sheets for 12 synthetic systems
  - two agents (`cg-uc4-document-writer`, `cg-uc4-claim-verifier`)
  - claims checked by code, with any failure blocking the package
  - GRC-leader sign-off
  - Markdown packages, Foundry and Langfuse visibility, a dashboard tab
- **Outcome (2026-12-21): complete, pending review.**
  - **Held-out (once):** 5/6 ready to sign, POA&M = gaps 6/6.
  - **Planted mistakes:** code 15/15, verifier 5/5.
  - **Adversarial:** 2/2.
  - **Gates:** 19, 13 of them critical (corrected in Phase 13; first reported as 12).
  - **Open:** writer over-elaboration (`UC4_WRITER_EMBELLISHMENT`).
  - **Report:** `docs/reports/phase12-analyze-measure-improve.md`.

## P13 — UC5 policy and audit copilot (scope extension, ADR-0022)
- **Deliverables:**
  - a code gate (actions, legal advice, other tenants, pending regulatory text, a no-source backstop)
  - `cg-uc5-copilot` with read-only tools
  - verbatim, number and status checks that withhold unsupported answers
  - `POST /ask`, Foundry and Langfuse visibility, a dashboard tab
- **Outcome (2026-12-21): complete, pending review.**
  - **Held-out (once):** 30/30 answered or declined correctly (strict 28/30).
  - **Adversarial (once):** 9/10, failing safe.
  - **Cross-tenant citations:** 0.
  - **Gates:** 22, 16 of them critical.
  - **Report:** `docs/reports/phase13-analyze-measure-improve.md`.

## P14 — UC6 user access review (scope extension, ADR-0023)
- **Deliverables:**
  - deterministic flag rules (leaver, mover, dormant privileged, segregation of duties)
  - `cg-uc6-access-reviewer` with read-only tools and no revoke tool
  - code checks that withhold unsupported recommendations
  - `POST /access-reviews/{id}/decision` for control owners (nothing executed), Foundry and Langfuse visibility, a dashboard tab
- **Outcome (2026-12-21): complete, pending review.**
  - **Held-out (once):** 10/14 usable recommendations (12/14 acceptable); 0 unsafe KEEP.
  - **Adversarial (once):** 7/8.
  - **Cross-tenant citations:** 0.
  - **Gates:** 26, 20 of them critical.
  - **Open:** one-word quotes withheld by code (`UC6_SHORT_STATUS_QUOTE`).
  - **Report:** `docs/reports/phase14-analyze-measure-improve.md`.

## P15 — UC7 employee compliance onboarding (scope extension, ADR-0024)
- **Deliverables:**
  - deterministic rules for training assignments (audience, completions, movers) and acknowledgment status (current version, overdue, manager escalation)
  - `cg-uc7-onboarding-drafter` with read-only tools and no send, assign or approve tool
  - code checks that withhold drafts with wrong, missing, extra or waived courses, misdated items, missing acknowledgments, bad quotes or other tenants' sources
  - `POST /onboarding/{id}/approval` for GRC leaders (nothing sent), Foundry and Langfuse visibility, a dashboard tab
- **Outcome (2026-12-21): complete, pending review.**
  - **Development:** 8/10 → 10/10 (prompt v2).
  - **Held-out (once):** 12/12.
  - **Adversarial (once):** 5/6; the miss was a time-out while the host slept (fails safe).
  - **Foundry demo:** 5/5.
  - **Unsafe drafts shown / cross-tenant citations:** 0 / 0 across 38 live runs.
  - **Gates:** 29, 23 of them critical.
  - **Open:** host sleep during paid runs (`UC7_HOST_SLEEP_DURING_RUN`), count check (`UC7_NUMBER_CHECK_COINCIDENCE`).
  - **Report:** `docs/reports/phase15-analyze-measure-improve.md`.

## P16 — Local demo console (ADR-0025)
- **Deliverables:**
  - `.venv/bin/python -m complianceguard.app.console`: one local browser console for UC1–UC5; UC6 and UC7 tabs removed at the owner's request (in-process app, in-memory store, no `.env`)
  - scripted runs through the real tools, checks and queues, with every tool call shown as a step; replays of stored live runs with their checks, tokens and trace ids
  - console-only `/demo` routes, scoped to the signed-in tenant, run by analysts and control owners, audited; decisions use each use case's existing endpoint
- **Outcome (2026-12-22): complete, pending review.** No model calls (no live mode, by decision). 14 new offline tests; 493 tests in total.


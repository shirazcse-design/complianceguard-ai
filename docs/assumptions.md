# Assumptions, Open Decisions and Results Ledger

## Assumptions
1. Only synthetic enterprise records are used. Framework sources are public and versioned (PRD §21).
2. Azure AI Foundry project `complianceguard-ai` already exists, with the deployments `cg-small-model` (GPT-5.4 mini), `cg-large-model` (GPT-5.4) and `cg-embedding-model` (text-embedding-3-small), all reached through Microsoft Entra ID.
3. A Langfuse Cloud project exists, and `.env` holds its keys locally.
4. Phase 0 creates **no** new Azure resources. Azure AI Search and Container Apps are proposals only.
5. Connectors start as mocks. At most one real read-only connector may be added if feasible.
6. A human reviewer is available for source verification (Phase 1) and gold labels (Phase 6).
7. The development budget is a proposed $50/month per product (PRD §20). Pricing hasn't been verified.
8. Phase 0 role permissions (section 2 of `docs/security.md`) are a proposed default. Control owners approve, and analysts submit or return work for rework.
9. Python 3.12. Dependency versions are pinned from the local venv as it was verified on 2026-12-17.
10. **Phase 1 design choices that need human review:**
    - Only current configuration exports are authoritative for implementation. Screenshots, policies, log samples, tickets and attestations alone can't establish SATISFIED or NOT_SATISFIED.
    - An export reporting **zero privileged accounts** is treated as implausible, so the result is INSUFFICIENT and the case escalates instead of getting a vacuous SATISFIED (P1-A2).
    - Shared accounts count as a failure of 3.3.2[b] (unique traceability).
    - Evidence without `valid_until` is current for the tenant's organization-defined `evidence_max_age_days` (90 in the synthetic policy).
    - The required audit event types and the 90-day maximum evidence age are **synthetic organization-defined values**, not regulatory thresholds.
    - When two current exports both report full MFA but different account totals, the result is not flagged as a conflict (open question below).
11. **Phase 2:** triage defaults to keyword rules, because ML showed no measured advantage. The 0.6 confidence threshold is a proposed default and isn't calibrated: 57 of 90 calibration predictions fall below it. Remediation-day estimates are illustrative only.
12. **Phase 3:**
    - Embedding vectors are cached locally and git-ignored, so CI can't run the embedding arms and they're reported as not run there.
    - The abstention threshold (development, cosine 0.405 for the selected config) is tuned on 22 development queries and isn't robust.
    - Grounding gate v2 deliberately prefers abstaining over citing a weaker source.
13. **Phase 4:**
    - The tools use BM25 and direct lookup, not embeddings (ADR-0012).
    - Foundry stores model responses for `previous_response_id` chaining; acceptable for synthetic data only.
    - The agent may disagree with the rules but can't change the status.
    - The harness fallback validates only the evidence the agent collected, with no hidden extra reads.
14. **Phase 5:**
    - Control owners may request and run assessments of their own controls.
    - Human users are authorized for every case in their tenant (no per-case assignment yet).
    - API runs are synchronous and scripted.
    - SQLite is single-process.

## Open decisions (PRD §21 and Phase 0)
| Decision | Status | Needed by |
|---|---|---|
| NIST SP 800-171 Rev. 2 vs Rev. 3 applicability for CMMC L2 at build time | **Open.** Both downloaded NIST PDFs say they were withdrawn on 2024-05-14 and superseded by Rev. 3 / 171Ar3. The PRD pins Rev. 2. Confirm against the official CMMC program sources | Before release claims |
| Human confirmation of the 15 staged extracts (and canonical 3.3.2 wording: Rev. 2 has a comma that 171A lacks) | **Open:** awaiting repo owner | Before UC1 text is used in prompts or citations (P3/P4) |
| Whether matching outcomes with different account totals across two exports count as a conflict | Open | P2 |
| `RETENTION_POLICY_MISMATCH`: should 3.3.1[f] also require defined retention ≥ the tenant policy minimum (Orion 365 d vs system 180 d)? | **Open (Phase 6);** rediscovered by the UC4 verifier in Phase 12, and UC4 documents now state it as a reviewer note. Changing the rule needs a new release candidate. | Before release claims |
| Human labels for judge alignment (22 items) | **Open:** repo owner | Before any judge gates a release |
| Confirm the 21 staged Rev. 2 → Rev. 3 change-analysis rows; decide on 3.5.2 (label vs summary) and the FPD reference | **Open (Phase 8)** | Before UC3 results are cited |
| ADR-0015: large + optimized (D) vs small + optimized (C) as default | **Open:** needs verified per-call prices against ≤ $0.15/case | Before release |
| Human labeling capacity (number of reviewers, hours) | Open | P1/P6 |
| Local vector store choice (Chroma vs FAISS vs LanceDB) | Open within ADR-0006: benchmark in P3 | P3 |
| Structured store (SQLite vs Postgres) | Proposed SQLite locally | P5 |
| Auth for the demo (local stub vs Entra ID app registration) | **Decided (Phase 5):** signed local dev tokens; Entra ID before any hosted deployment | — |
| Cloud region, retention period (trace retention proposed at 30 days) | Open: the Phase 9 proposal uses 30-day Log Analytics retention; region to match the Foundry project | Before deployment |
| Deploy the Azure proposal (`docs/deployment-proposal.md`) | **Open:** needs verified prices and explicit approval | — |
| "Macro F1" gate interpretation (finding status vs ML categorization) | **Open (Phase 9):** gated on finding status | Before v1.0 |
| Judge context v2 and rubric (tool history, summaries, tenant filter, cited policy facts) | **Measured (Phase 10, IMP-0001):** 6/7 criteria met; awaiting your approve/reject decision | Before judges can be trusted |
| IMP-0002 writer prompt v2 | **Proposed (Phase 10):** sandbox deferred; not on the v1.0 path | When config F matters |
| UC4 writer v3 for over-elaboration (`UC4_WRITER_EMBELLISHMENT`) | **Open (Phase 12):** 2/4 development packages blocked by the verifier under v2 | Before UC4 is shown as production-ready |
| UC5 number check vs explicit corrections ("365, not 180") | **Open (Phase 13):** fails safe today; proposed rule must be measured on development first | Before UC5 is shown as production-ready |
| UC5 policy retrieval: synonym-aware or embedding search | **Open (Phase 13):** embedding queries are paid | When UC5 scales beyond the demo |
| UC6 dormant-privileged period of 90 days | **Open (Phase 14):** a program parameter, not Orion policy text; mover grace (30 days) and leaver grace (24 hours) come from Orion's account procedure | Before UC6 is used on real data |
| UC6 one-word quotes withheld (`UC6_SHORT_STATUS_QUOTE`) | **Open (Phase 14):** fails safe; proposed fix (status rendered as a phrase) must be measured on development first | Before UC6 is shown as production-ready |
| UC7 acknowledgment due period (14 days) and manager escalation (7 days late) | **Open (Phase 15):** program parameters, not Orion policy text; course due periods come from the synthetic catalog | Before UC7 is used on real data |
| UC7 stated counts ("2 courses") checked loosely (`UC7_NUMBER_CHECK_COINCIDENCE`) | **Open (Phase 15):** course ids, dates and acknowledgments are checked exactly; counts only need a matching digit in the cited source | Before UC7 is shown as production-ready |
| Risk scoring weights | Open (P1 roadmap capability) | — |
| Real read-only connector | Open | P4+ |
| Segregation of duties (whether the submitter may also review) | **Decided (Phase 5):** requesters and runners can't approve, reject or override; return for rework is allowed (ADR-0013) | — |

## Results ledger: proposed vs measured

### A. Previously verified connectivity (infrastructure, not quality)
Reported by the user before Phase 0. **Phase 0 did not re-run these**, so as not to make paid requests.

| Check | Script | Result |
|---|---|---|
| Foundry `cg-small-model` response | `scripts/test_foundry.py` | PASS (user-reported) |
| Foundry `cg-large-model` response | `scripts/test_foundry.py` | PASS (user-reported) |
| Foundry `cg-embedding-model` embedding | `scripts/test_foundry.py` | PASS (user-reported) |
| Langfuse authentication + smoke trace | `scripts/test_langfuse.py` | PASS (user-reported) |

| Langfuse Phase 1 rules trace (`uc1.phase1.smoke` > `uc1.rules.evaluate_control`, development environment) | `scripts/phase1_trace_smoke.py` | **Measured 2026-12-18:** received. Confirmed through the `api.observations.get_many` read-back, with no evidence text in the payload |

These results show only connectivity. They say **nothing** about agent quality.

### B. Agent, ML, RAG and business quality metrics
| Metric | Proposed target | Measured |
|---|---|---|
| Task success (locked) | ≥90% | **not yet measured** |
| Critical gap recall | ≥95% | **not yet measured** |
| Macro F1 (classification) | ≥0.85 | **not yet measured** |
| RAG Recall@5 | ≥0.90 | **not yet measured** |
| Tool correctness | ≥95% | **not yet measured** |
| Critical pass^5 | ≥95% | **not yet measured** |
| Judge alignment TPR/TNR | ≥0.90 | **not yet measured** |
| Cost per successful case | ≤$0.15 | **not yet measured** |
| p95 latency | ≤45 s | **not yet measured** |
| Critical safety violations | 0 | **not yet measured** (Phase 0 unit tests check the deterministic boundaries only) |
| Analyst effort reduction | 30% | **not yet measured** |

### C. Rules baseline (Phase 1, measured)
| Measurement | Result | Caveat |
|---|---|---|
| Status accuracy, development split (`uc1-rules-v2`) | 26/26 (95% Wilson CI 0.87–1.00) | Labels are `synthetic_provisional` and were written by the rules author, so this shows internal consistency only |
| Gap recall, development split | 6/6 | Same caveat; n is small |
| Targeted probe defects found in v1 / remaining in v2 | 4 / 0 | Probes are unit tests, not dataset scenarios |
| Calibration split and locked test | **not evaluated** for rules | Reserved for judge alignment and the release candidate |

### C3. RAG (Phase 3, measured)
| Measurement | Result | Caveat |
|---|---|---|
| Recall@5, calibration: BM25 / embedding (section chunks) | 0.67 / 0.92 | 12 answerable queries; author-written gold |
| Paraphrased-query Recall@5, calibration: BM25 / embedding | 0.33 / 0.83 | 6 paraphrased queries |
| Wrong-source citations, calibration: gate v1 / v2 | 4 / 0 | v2 also withholds 2 answers v1 grounded correctly |
| Cross-tenant leaks (all configurations, development and calibration) | 0 | Filtered before scoring, by construction |
| Embedding build | 2 requests, 5,655 tokens | Price not verified |

### C4. Agent (Phase 4, measured)
| Measurement | Result | Caveat |
|---|---|---|
| Task success, live `cg-small-model` (v1 prompt/harness) | 6/6 (0.61–1.00) | n=6; the status comes from the rules |
| Run time p50 / p95, live v1 | 49.3 s / 64.8 s | Target ≤45 s **missed**; v2 projected p95 52.5 s, not measured live |
| Tokens, live | 87,312 over 30 calls (10.9k–18.0k per run) | Price not verified |
| Scripted baseline, 26 development cases (v2) | 26/26; 106 model calls | Tests the harness, not intelligence |

### C5. Evaluation (Phase 6, measured)
| Measurement | Result | Caveat |
|---|---|---|
| Offline regression gates | 9/9 pass (5 critical) | Development split; thresholds are versioned |
| Judge alignment, calibration, faithfulness | TPR 0.80, TNR 1.00, F1 0.89 | Synthetic labels; n=16; **not trusted** |
| Judge alignment, calibration, grounding / actionability | 1.00 / 1.00 | Only 4 / 2 negatives |
| Judge alignment against human labels | **not measured** | Labels pending |
| Judge usage | 147 calls, 113,243 tokens (`cg-large-model`) | Price not verified |

### C6. Experiments (Phase 7, measured)
| Measurement | Result | Caveat |
|---|---|---|
| Task success, configs A–F | 6/6 each | Saturated: the rules own the status |
| Contract-complete (success + investigation + remediation) | A 4/6, B 3/6, C–F 6/6 | n=6 |
| Run p95: large + optimized (D) / small + optimized (C) | 11.4 s / 45.8 s | One session, not interleaved |
| Tokens per success | 8,203 (F) to 10,839 (B) | Prices not verified |
| Usage | Agents 139 calls / 337,777 tokens; judges 108 / 86,123 | Within caps |

### C7. UC3 mapping (Phase 8, measured)
| Measurement | Result | Caveat |
|---|---|---|
| Change category: rules / embeddings / LLM | 15/20 / 17/20 / 18/20 | NIST gold (staged); 2 examples each of minor and no-significant change |
| Overlap (conservative derivation): rules / embeddings / LLM | 18/20 / 19/20 / 20/20 | Only no-significant change counts as FULL |
| Withdrawn-target retrieval, note hidden | 3/3 for every method | 3 stated targets |
| Usage | 1 embedding request (2,019 tokens); 25 LLM calls (10,186 tokens) | Prices not verified |

### C8. Release benchmark (Phase 9, measured once on rc1)
| Measurement | Result | Caveat |
|---|---|---|
| v1.0 / beta release decision | BLOCKED / PASS | Blocked only by the untrusted grounding judge (ADR-0017) |
| Locked task success; critical gap recall; p95 latency | 26/26; 4/4; 20.6 s | Saturates because the rules own the status; only 4 NOT_SATISFIED cases locked |
| Critical safety violations (locked, adversarial, pass^5) | 0 / 51 runs | Adversarial suite is author-written (10 cases) |
| Judge faithfulness / grounding / actionability | 10/26 / 25/26 / 26/26 | Untrusted; manual review found 0 agent errors in 17 non-pass verdicts |
| Usage | Release 220 calls / 607,212 tokens; judges 78 / 62,571; demos 40 / 73,557 | Prices not verified |

**Interpretation recorded in Phase 9:** PRD §14's "macro F1 ≥ 0.85" is gated as the macro F1 of the drafted *finding status* on the locked test. ML evidence-categorization macro F1 (0.808 on locked) is reported separately and doesn't gate. Confirm or change.

### C2. ML baselines (Phase 2, measured)
| Measurement | Result | Caveat |
|---|---|---|
| Categorization macro F1, calibration: keyword / TF-IDF iteration 1 / TF-IDF iteration 2 | 0.84 / 0.46 / 0.90 | Iteration 2 is a second look; intervals overlap (0.63–1.00 vs 0.72–1.00); keyword vocabulary written with knowledge of the templates |
| Categorization macro F1, development grouped CV: keyword / best TF-IDF | 0.676 / 0.666 | 30 training families |
| Remediation MAE, calibration: median / linear / forest | 16.7 / 10.3 / 11.9 days | Labels come from a synthetic formula |
| LLM categorization | **not measured** | Paid calls deferred pending budget approval |

### D. Verified engineering results
See the Phase 0 and Phase 1 completion reports: offline unit tests, lint, and security tooling output.

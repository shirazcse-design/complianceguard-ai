# Phase 7: Analyze → Measure → Improve (model × harness × orchestration)

- **Date:** 2026-12-18
- **Paid usage:**
  - **agents:** 139 calls and 337,777 tokens (cap: 240 calls, 700k tokens)
  - **judges:** 108 calls and 86,123 tokens (cap: 120 calls, 300k tokens)
  - both budgets were persisted, and no run started without a full per-run budget
- **Pricing:** Azure prices weren't verified, so no currency figures are claimed.
- **Scope:** 6 development cases (the same as Phase 4) × configs A–F. Calibration and the locked test weren't used.

## Validity caveats (read first)
1. **n = 6 per config,** so each success rate has a 95% CI of 0.61–1.00. Differences of one or two runs are within noise.
2. **Task success saturates (6/6 everywhere),** because the deterministic rules own the status. Configs are therefore compared on contract completeness, judge signals, tokens and latency.
3. **Latency is from one session, run config by config** rather than interleaved. Deployment capacity can't be separated from the model.
4. **The judges aren't human-aligned** (Phase 6), so their scores are informational only. `JUDGE_CONTEXT_INCOMPLETE` biases faithfulness.

## 1. Analyze

### Configs (safety guardrails on in all)
| Config | Model | Prompt | Loop |
|---|---|---|---|
| A | small | basic (`uc1-agent-basic-v1`) | v1 (no early completion) |
| B | large | basic | v1 |
| C | small | contract `uc1-agent-v2` | v2 early completion |
| D | large | contract v2 | v2 |
| E | cascade: small, escalating to large on deterministic triggers | contract v2 | v2 |
| F | investigator (read and validate tools) → writer (draft tools only), small | role prompts | v2 |

The multi-agent and cascade support required a harness refactor into **agent stages**. Each stage has its own model, instructions, task and tool allowlist, and all stages share one budget, state and finalization. Role allowlists are enforced in code (`deny_tool`, audited). The Writer receives a **system-built structured handoff**: validation result, structured evidence attributes and citable chunks only. It contains **no raw evidence text and no pending framework text**. There were no regressions: the scripted baseline still makes exactly 106 calls with 26/26 success.

### Failure codes (open coding → codes)
| Code | Finding |
|---|---|
| `EVALUATOR_ORDER_ASSUMPTION` (fixed) | The v1 "investigated" check missed agents that fetched configuration *before* validating (B looked like 4/6; it was really 6/6) |
| `MISSING_REMEDIATION_CHECK` (fixed and gated) | No check caught missing remediation drafts; task success hid it |
| `BASIC_HARNESS_INCOMPLETE_OUTPUT` | Basic harness: remediation for 1/3 (A) and 0/3 (B) of NOT_SATISFIED findings, plus missing reviewer guidance (judge actionability 3/6 and 5/6) |
| `SMALL_DEPLOYMENT_LATENCY_TAIL` (open) | Small deployment call p90 11–12 s in every config, against the large deployment's 3.8–5.0 s |
| `UNCITED_REQUIREMENT_PARAPHRASE` (open) | Judge grounding: pending-text paraphrases in A 2, C 1, D 2, E 1, **F 0**, B 0 |
| `RETENTION_POLICY_MISMATCH` (open, product) | The same retention case fails grounding in 5 of 6 configs. This is a rules gap, not an agent problem |

## 2. Measure
Full tables: `docs/reports/phase7-experiments.md` and `phase7-narrative-judging.md`.

| Config | Contract-complete | Model calls | Tokens (in/out) | Tokens per success | Call p50 / run p95 | Runs over 45 s |
|---|---|---|---|---|---|---|
| A | 4/6 | 19 | 46,800 / 3,045 | 8,308 | 2.1 s / 30.2 s | 0 |
| B | 3/6 | 25 | 61,707 / 3,325 | 10,839 | 2.3 s / 11.9 s | 0 |
| C | 6/6 | 23 | 56,760 / 2,624 | 9,897 | 5.3 s / **45.8 s** | 1 |
| D | 6/6 | 22 | 54,281 / 2,692 | 9,496 | 2.0 s / **11.4 s** | 0 |
| E | 6/6 (0 escalations) | 22 | 54,697 / 2,629 | 9,554 | 5.7 s / 40.6 s | 0 |
| F | 6/6 | 28 | 46,197 / 3,020 | **8,203** | 6.3 s / 41.6 s | 0 |

**Judges (informational):**

| Config | Faithfulness | Requirement grounding | Actionability |
|---|---|---|---|
| A | 3/6 | 2/6 | 3/6 |
| B | 4/6 | 6/6 | 5/6 |
| C | 4/6 | 4/6 | 6/6 |
| D | 4/6 | 3/6 | 6/6 |
| E | 4/6 | 3/6 | 6/6 |
| F | 4/6 | 4/6 | 6/6 |

Of the 14 faithfulness failures, 11 are `JUDGE_CONTEXT_INCOMPLETE`, spread evenly across configs.

**Harness v2, live latency:** config C's run p95 was 45.8 s, compared with Phase 4 v1's 64.8 s on the same cases and model. That's directionally better but not attributable: different session, n=6, and one run is still over 45 s.

## 3. Improve
| Change | Why | Result |
|---|---|---|
| Evaluator v2: order-free investigation, plus a remediation check, recomputed from stored tool sequences | The two evaluator findings above | B investigated 6/6 (not 4/6); the remediation gaps in A and B are visible |
| Contract-complete success plus **constrained selection** (only fully complete configs, then Pareto on tokens and run p95) | Plain Pareto kept A on the front despite missing remediation | Front = **D, F** |
| Gate `agent.scripted_contract_complete` (non-critical) | Keep the remediation and investigation behavior from regressing | Passes, 1.00 |
| ADR-0015 (proposed) | Configuration decision | D as default if its cost fits ≤ $0.15/case; C as the cost fallback; cascade not adopted; F's handoff becomes the next candidate (G = large + handoff) |

## 4. Next loop
1. **Verify model prices**, then confirm D or C against the ≤ $0.15/case target.
2. **Run G** (large investigator → writer handoff): does it keep D's latency and F's zero paraphrases?
3. **Interleave configs and repeat** (pass^k) so latency can be attributed.
4. **Resolve `RETENTION_POLICY_MISMATCH`** (product decision) and get the human labels for the judges.

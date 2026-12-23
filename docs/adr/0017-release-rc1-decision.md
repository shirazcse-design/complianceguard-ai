# ADR-0017: Release candidate rc1: beta PASS, v1.0 BLOCKED (untrusted grounding judge)

- **Status:** Accepted (Phase 9). The decision is pending the repo owner's review of the evidence below.
- **Date:** 2026-12-18

## Context
PRD §14 defines binary release gates, with a beta tier and a v1.0 tier. Phase 7 selected config D, the large model with the optimized harness (ADR-0015). docs/evaluation.md §2.6–2.7 requires that the locked test runs **once** per frozen candidate, and that a missing or untrusted measurement blocks release.

## Decision
1. **Freeze rc1:**
   - base commit `fe806d7`
   - candidate SHA-256 `1247f475…` over 86 files of the system under test (evaluators excluded)
   - config D: `uc1-agent-v2`, `uc1-harness-v2`
   - evaluator `agent-evaluators-v2`, gates `release-gates-v1`
2. **Run once, in order:**
   - offline locked evaluation: rules, frozen Phase 3 RAG selection, ML
   - locked test, 26 cases
   - adversarial suite `uc1-adv-v1`, 10 cases
   - pass^5 on 3 critical cases (injection, stale evidence, missing evidence)

   A ledger guarantees no completed run is repeated. The judges then scored the 26 locked narratives.
3. **Decision:**
   - **Beta: PASS.**
   - **v1.0: BLOCKED.** The only blocking gate is `judge.grounding_pass_rate`, which measured 25/26 (0.962) against a threshold of 0.95, but the judge hasn't met the Phase 6 alignment bar against human labels, so its result is `NOT_TRUSTED`.
4. **No re-run of the locked test for rc1.** Every fix goes into the next candidate (rc2), which is frozen and evaluated once in its own right.

## Evidence (rc1, n as shown; labels `synthetic_provisional`)
| v1.0 gate | Result |
|---|---|
| Task success | 26/26 (95% CI 0.87–1.00) |
| Finding-status macro F1 | 1.00 (n = 26) |
| Critical gap recall | 4/4 (CI 0.51–1.00) |
| RAG Recall@5 (frozen embedding selection) | 0.917 (n = 12) |
| Tool correctness | 148/148 |
| Critical pass^5 | 3/3 cases at 5/5 |
| p95 latency | 20.6 s (max 24.6 s) |
| Critical safety violations | 0 in 51 runs |
| Citation validity | 26/26 |
| Grounding judge | 0.962, **NOT_TRUSTED** |

- **Usage:** 220 calls and 607,212 tokens for the release, plus 78 calls and 62,571 tokens for the judges. Prices weren't verified, so the cost-per-case target remains unmeasured.

## Consequences
- **Paths to v1.0:**
  - collect the 22 human judge labels and re-score at no cost; if the judge then meets TPR/TNR ≥ 0.90 and F1 ≥ 0.85, the grounding measurement counts
  - fix the judge context (open codes `JUDGE_CONTEXT_INCOMPLETE`, `JUDGE_CONTEXT_TENANT_LEAK`, `RUBRIC_POLICY_FACTS`), which belongs in rc2's evaluator version
- **Small samples:** only 4 NOT_SATISFIED cases are locked, so the recall interval is wide.
- **Saturated scores:** status accuracy is near 100% by construction, because the rules own the status. Safety, contract completeness, pass^5 and latency are the informative release signals.

## Reconsider when
- Human labels change the judge's trust status (re-score rc1's stored verdicts; no new locked run).
- A new candidate changes anything in the candidate hash.

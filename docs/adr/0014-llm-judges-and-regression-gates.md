# ADR-0014: LLM-as-judge design and offline regression gates

- **Status:** Accepted (Phase 6, repo owner's choices on labels, judge budget and CI gates)
- **Date:** 2026-12-18

## Context
PRD §13 asks for code-based evaluators, specialized LLM judges aligned with human labels, leakage-safe splits and automated regression gates, all under the Analyze → Measure → Improve lifecycle. Constraints:
- the judges are paid
- human labelling capacity is limited
- CI must stay credential-free

## Decisions
1. **Narrow binary judges, one per dimension:** faithfulness, requirement grounding, and actionability/professionalism. Each rubric is short and explicit about what to ignore. Output must be strict JSON, and an invalid output is an error, never a pass.
2. **The judge model is `cg-large-model`,** a stronger model than the agent's `cg-small-model`, which reduces self-preference bias.
3. **Alignment set with controlled defects:** each synthetic item is clean or carries exactly one seeded defect that breaks exactly one dimension. That makes the provisional labels unambiguous and every defect type measurable in both splits. The 6 real live narratives are judged but left unlabelled, for human review.
4. **Protocol:** iterate on development only. Fix *data* defects found by judges without changing the rubric. Freeze the rubric, run calibration once, then the live items.
5. **Trust rule (PRD):** a judge can gate a release only with TPR ≥ 0.90, TNR ≥ 0.90, F1 ≥ 0.85 and no invalid outputs, **measured against human labels**. Synthetic-label alignment is provisional.
6. **Budget control:** a call and token budget persisted across runs, checked before each call. The run stops cleanly at the cap, and the verdicts already paid for are kept. Paid runs must never run concurrently.
7. **Offline regression gates in CI:**
   - thresholds live in a versioned file, each with its baseline and reasoning
   - critical gates block the build, and a missing measurement fails its gate
   - judges, embeddings and live latency are explicitly listed as not gated, with reasons
   - thresholds are never loosened to pass; an honest baseline plus an open taxonomy code is used instead

## Consequences
- **Results (synthetic labels, provisional):**
  - development: 20/20 agreement on all dimensions (after the data fix)
  - calibration: faithfulness TPR 0.80 (two false FAILs, so not trusted, and it goes to human review); grounding and actionability perfect, but with only 4 and 2 negatives
- **Live judging** surfaced a real product gap (`RETENTION_POLICY_MISMATCH`) and an evaluator gap (`JUDGE_CONTEXT_INCOMPLETE`).
- **The gates exposed an error in my own baseline:** BM25 wrong-source citations are 6, not 0, now tracked as an open finding.

## Reconsider when
- **Human labels arrive:** re-score at no cost and decide which judges can gate.
- **Rubric v2:** fix dimension bleed and context misreads, add tool-trace context, and validate on development plus fresh calibration items.
- **Judge scale-up:** the judge cost per release candidate exceeds the budget. Then consider the small judge for screening and the large judge for adjudication.

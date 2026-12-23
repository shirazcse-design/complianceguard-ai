# ADR-0015: UC1 agent configuration selection (model × harness × orchestration)

- **Status:** Proposed (Phase 7). Needs the repo owner's decision on cost, because model prices weren't verified.
- **Date:** 2026-12-18
- **Updates:** ADR-0002 (single vs multi-agent), ADR-0004 (small vs large model), ADR-0005 (model vs harness).

## Context
Phase 7 ran PRD §11's experiments A–F.
- **Held constant:** the same 6 development cases, tools, rules, permissions, per-run budget and evaluators.
- **Spend:** 139 agent calls and 337,777 tokens, plus 108 judge calls and 86,123 tokens.
- **Saturated metric:** because the rules own the finding status, **task success was 6/6 for every config**. Selection therefore relies on contract completeness, judge signals (informational), tokens and latency.

## Evidence (n = 6 per config; synthetic; development only)
| Config | Contract-complete | Tokens | Run p95 | Judge: actionability / grounding (informational) |
|---|---|---|---|---|
| A small + basic | 4/6 | 49,845 | 30.2 s | 3/6 / 2/6 |
| B large + basic | 3/6 | 65,032 | 11.9 s | 5/6 / 6/6 |
| C small + optimized | 6/6 | 59,384 | 45.8 s | 6/6 / 4/6 |
| D large + optimized | 6/6 | 56,973 | **11.4 s** | 6/6 / 3/6 |
| E cascade (0 escalations) | 6/6 | 57,326 | 40.6 s | 6/6 / 3/6 |
| F investigator + writer (small) | 6/6 | **49,217** | 41.6 s | 6/6 / 4/6 (**0 uncited paraphrases**) |

**Constrained selection:** keep only configs with every run contract-complete, then take the Pareto front on tokens and run p95. That gives **D and F**.

## Decisions
1. **Harness over model (ADR-0005 confirmed).** The optimized harness (prompt contract v2 plus early completion) is required. With the basic harness, *both* models dropped remediation drafts and reviewer guidance. Changing the model didn't fix it.
2. **Recommended default: D, the large model with the optimized harness,** *if* its per-case cost fits the PRD's proposed ≤$0.15. It's the only configuration that met the ≤45 s p95 target comfortably (11.4 s), with the same completeness and a similar token count. **C** (small, optimized) is the cost fallback, at the edge of the latency target.
3. **Cascade (E) is not adopted.** Its deterministic triggers never fired on these cases, so it behaved like C with extra machinery. Revisit it with harder cases.
4. **Multi-agent (F) isn't the default yet, but its structured handoff is adopted as the next candidate.** F was contract-complete, used the fewest tokens per success, and produced **no** uncited requirement paraphrases, because its Writer never receives pending text. But it needed more calls (28 vs 22) and carries the small model's latency tail. The next experiment is **G: the large model with the investigator → writer handoff**.

## Caveats
- **Small n:** six runs per config. Differences of one or two runs are within noise.
- **Latency isn't fully attributable:** configs ran sequentially, in one session, not interleaved. The small deployment's tail (call p90 11–12 s, against the large model's 3.8–5.0 s) was consistent across configs, but deployment capacity and model can't be separated.
- **The judges aren't human-aligned** (Phase 6), and faithfulness failures are dominated by the `JUDGE_CONTEXT_INCOMPLETE` bias.
- **Prices weren't verified,** so there's no cost per success in currency.

## Reconsider when
- Model prices are known, or the latency target changes. Then choose between C and D.
- G (large model plus handoff) is measured.
- Human-aligned judges exist.
- Harder cases make the cascade triggers fire.

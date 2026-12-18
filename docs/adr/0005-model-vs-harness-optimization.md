# ADR-0005: Model vs harness optimization

- **Status:** Accepted
- **Date:** 2026-12-17

## Context
Quality can improve either by using a stronger model or by improving the harness: filters, schemas, retries, deterministic checks, context selection and tool design. PRD §11 defines the experiments.

| Exp | Configuration |
|---|---|
| A/B | Small vs large model, basic harness |
| C/D | Small vs large model, optimized harness |
| E/F | Cascade vs multi-agent on the same cases |

## Decision
**Optimize the harness first.** Run A–F on the development split, holding the dataset, permissions and scoring constant. Choose the Pareto-efficient candidate, freeze it, and evaluate it once on the locked test.

## Rationale
- **Durable and auditable:** harness fixes are deterministic, cheaper and auditable, and they survive model changes.
- **Diagnosis first:** failure analysis (Analyze) usually shows harness-addressable causes, such as skipped tools, missing context or schema drift.

## Tradeoffs
- More engineering effort up front.
- Risk of over-fitting the harness to the development cases. Mitigated by the calibration and locked splits.

## Reconsider when
- C vs D shows the optimized harness can't close the gap to the large model on critical cases. Then route those cases to the large model.
- Failures look like reasoning limits rather than harness gaps.

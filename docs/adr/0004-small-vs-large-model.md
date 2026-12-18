# ADR-0004: Small model vs large model

- **Status:** Accepted (initial routing), final choice by measurement in Phase 7
- **Date:** 2026-12-17

## Context
Two deployments are available: `cg-small-model` (GPT-5.4 mini) and `cg-large-model` (GPT-5.4). The targets are ≤$0.15 per successful case and p95 ≤45 s, both proposed.

## Options
Large model only, small model only, or the small model by default with escalation on uncertainty.

## Decision
- **Default:** the small model.
- **Escalation:** to the large model, or to a human reviewer, when there's low confidence, conflicting evidence, schema-repair failure or high-risk controls.
- **Judges:** the large model, unless alignment shows the small one is enough.
- **Final routing:** chosen from the **measured Pareto frontier** of success, safety, cost per success and p95 (PRD §6, experiments A/B and C/D).

## Rationale
Most UC1 steps are structured extraction and classification inside a strong harness. Speed, accuracy and size are tradeoffs to measure, not a fixed rule.

## Tradeoffs
- Escalation adds routing complexity and latency on hard cases.
- The small model may need more harness support: schemas, retries and filters.

## Reconsider when
- The small model fails safety or grounding gates.
- The large model's cost per success comes within about 20% of the small model's at higher success.
- Foundry pricing or model availability changes. Pin versions where possible.

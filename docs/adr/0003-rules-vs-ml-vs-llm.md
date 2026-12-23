# ADR-0003: Rules vs ML vs LLM

- **Status:** Accepted
- **Date:** 2026-12-17

## Context
Compliance assessment mixes exact checks (expiry, thresholds, authorization), varied language (evidence descriptions, policy wording) and multi-step investigation.

## Options
Use one approach for everything (all rules, all ML or all LLM), or route each task to the cheapest approach that is reliable for it.

## Decision
Route by task (PRD §1):

| Task | Approach |
|---|---|
| Exact thresholds, expiry, authorization, state transitions | **Rules**: deterministic, cheap, auditable |
| Evidence semantics and categorization | **Supervised ML** (TF-IDF LR baseline) or **LLM**, chosen by measurement |
| Unusual historical patterns | **Unsupervised ML**: candidate signals only, never proof |
| Multi-step investigation | **Agent** (LLM in harness) |
| Changing requirements | **RAG** with versioned citations |

Rules always run first. Escalating to ML or an LLM records `decision_path` and `escalation_reason` (CG-02). The schema requires a reason whenever escalation happens.

## Rationale
Exact checks must never depend on probabilistic output. ML is cheaper and easier to reproduce than an LLM for stable classification, and the LLM handles ambiguity and planning.

## Tradeoffs
- There are three components to maintain and evaluate.
- Routing logic itself needs testing.

## Reconsider when
- The Phase 2 comparison shows the LLM beats ML on macro F1 by a material margin at acceptable cost. Then route classification to the small model.
- Rules coverage turns out to be under 30% of cases, which is a sign the rules are over-engineered.

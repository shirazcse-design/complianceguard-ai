# ADR-0002: Single-agent vs multi-agent orchestration

- **Status:** Accepted (initial), to be revisited in Phase 7
- **Date:** 2026-12-17

## Context
PRD §7 lists five roles: Orchestrator, Requirements, Evidence investigator, Assessment and Remediation/verification. It also says to start with one agent and compare specialized agents only if they improve success or cost at equal safety (CG-05).

## Options
1. A single agent with typed tools and deterministic transitions.
2. A multi-agent setup with an orchestrator and specialists from the start.
3. A cascade: rules → small model → large model → human.

## Decision
Start with **a single agent inside a deterministic harness, using a cascade for routing**. In Phase 7, compare a bounded multi-agent variant on identical development cases, with the dataset, permissions and scoring held constant.

## Rationale
- **Fewer failure modes:** a single agent has fewer handoffs, so there's less room for context loss and duplicated tool calls.
- **Cheaper, simpler traces:** lower token cost and simpler traces for failure analysis.
- **Multi-agent has to earn its place:** it needs measured evidence first.

## Tradeoffs
- One context window carries requirements, evidence and the assessment together, so the context budget is tighter.
- There's less separation of concerns for verification. That's mitigated by deterministic checks and a separate verification step in code.

## Reconsider when
- Multi-agent improves locked-case task success by ≥5 points, or lowers cost per success by ≥20%, with no safety regression.
- Context budgets are routinely exceeded on complex cases.

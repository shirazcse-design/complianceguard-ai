# ADR-0001: Agent framework selection

- **Status:** Accepted (Phase 0, user-approved)
- **Date:** 2026-12-17

## Context
The harness has to:
- enforce deterministic transitions, budgets (12 tool calls, 8 steps, 90 s, 24k tokens), allowlists and approval boundaries
- checkpoint state and record auditable traces
- call Azure AI Foundry models through Entra ID
- support a later single-agent vs multi-agent comparison on identical cases (CG-05)

## Options
| Option | Pros | Cons |
|---|---|---|
| **Custom Python state machine** over the OpenAI SDK through Foundry | Full control over transitions and budgets; minimal dependencies; easy to unit test; transparent for interviews | We build checkpointing, retries and the multi-agent plumbing ourselves |
| Microsoft Agent Framework | Azure-native, Foundry Agents integration | Younger API surface with churn; less direct control over transitions; adds hosted state |
| LangGraph | Mature graph/state machine, built-in checkpointing | LangChain dependency surface; its abstractions can hide control flow |
| OpenAI Agents SDK | Lightweight, handoffs and guardrails | Its guardrail semantics differ from our deterministic requirements; less control over budgets |

## Decision
Build a **custom Python state-machine harness**: `AgentPhase` transitions, typed tools, and code-enforced budgets and authorization.

## Rationale
The product's main promise is bounded, auditable autonomy, so control flow must be explicit and testable without a model. The workflow is a known, linear-with-loops pipeline (PRD §4), which a small state machine expresses directly.

## Tradeoffs
- More code to maintain for checkpointing and parallel reads.
- Less built-in tooling for multi-agent handoffs.

## Reconsider when
- The Phase 7 multi-agent experiment needs dynamic handoffs that would cost more than about 1 day to build by hand.
- A framework offers deterministic transition enforcement plus Foundry-native tracing that measurably cuts the code we maintain.
- We move to Foundry hosted agents for the cloud deployment.

At that point, run a spike of Microsoft Agent Framework or LangGraph against the same locked cases.

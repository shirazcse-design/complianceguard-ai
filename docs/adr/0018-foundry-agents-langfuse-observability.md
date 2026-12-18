# ADR-0018: Register agents in Azure AI Foundry; agent observability in Langfuse

- **Status:** Accepted (Phase 9, at the repo owner's request: "all agents created in Foundry and agent observability done in Langfuse")
- **Date:** 2026-12-18

## Context
The custom harness (ADR-0001) runs agents locally against Foundry model deployments, so nothing appeared as an *agent* in the Foundry portal. Traces were generic spans, so Langfuse's agent views (generations with model and usage, tool calls, sessions, scores) stayed empty. Both are needed to demonstrate the system.

## Decisions
1. **Registry** (`agents/foundry_registry.py`): 8 Foundry agents, defined from the same versioned constants the code runs:
   - `cg-uc1-assessor` (config D), `cg-uc1-investigator`, `cg-uc1-writer`
   - `cg-uc3-change-classifier`, `cg-uc3-withdrawn-target`
   - three `cg-judge-*`
   - **Idempotent:** a new version is created only when the definition's SHA-256 changes.
   - **No dangerous tools:** a test forbids approval, rejection, remediation-execution and permission tools.
2. **Tools stay client-side:** a Foundry agent's function calls return to the harness and run through `mcp.tools.execute_tool` with a trusted `RequestContext`. Scope never comes from the model, the rules own the status, and budgets apply as before.
3. **`FoundryAgentModel`:** routes harness turns to a registered agent (`agent_reference`) and **refuses to run if the harness's instructions and tools differ from the registered definition**.
4. **Measured path stays inline:** the release benchmark keeps the measured Responses API call path (option A), so the rc1 result stays comparable to Phase 7. The Foundry agents are used for the demo.
5. **Langfuse agent observability** (`observability/tracing.py`):
   - typed observations: `agent` (run or stage), `guardrail` (scope check), `generation` (model plus token usage), `tool` (arguments, status, result), `evaluator` (judges)
   - one session per run, plus tags
   - scores on traces: rules status, gold match, pending review, agreement, NIST match, judge verdicts, task success, critical safety violation
   - **redaction:** all payloads, attributes, tags and score comments pass through `redact()`

## Evidence
- **Registration:** all 8 agents are live, and a second run returns `unchanged`. The live definitions match the repo (models, tool lists, prompt versions).
- **Live traced demo** (session `cg-foundry-demo-20261218T191823Z`):
  - 9 traces, 56 observations (8 agent, 4 guardrail, 20 generation, 21 tool, 3 evaluator), 22 scores
  - tokens recorded in Langfuse: 36,710, equal to the budget ledger for that run
- **Release benchmark:** traced to sessions `cg-release-rc1-{locked,adversarial,pass5}`.

## Consequences
- **Re-register on change:** prompt or tool changes need a re-registration; the `unchanged` check makes drift visible.
- **Playground limitation:** the Foundry playground can't execute the tools, because they're client-side. Live demos go through `agents.foundry_demo`.
- **Stored conversations:** Foundry keeps the agent conversations. That's acceptable with synthetic data, but the open decision on stored responses applies before any real data is used.

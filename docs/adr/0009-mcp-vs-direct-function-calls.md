# ADR-0009: MCP vs direct function calls

- **Status:** Accepted
- **Date:** 2026-12-17

## Context
PRD §10 specifies seven MCP tools with typed, scoped inputs and validated results. The server enforces identity and tenant scope independently of the model, and there's no approval tool. CG-07 requires exposing the MCP tools and testing tool errors and cross-case access.

## Options
| Option | Pros | Cons |
|---|---|---|
| **MCP server** | Standard protocol; a process boundary that enforces scope server-side; reusable across clients and products | Protocol overhead; more moving parts |
| Direct in-process function calls | Simple, fast, easy to test | No enforcement boundary separate from the agent; not reusable |

## Decision
Expose the tools through an **MCP server** (`complianceguard.mcp`). Tool functions are plain typed Python behind it, and a **direct-call adapter** invokes the same functions in-process for unit tests and the offline harness. Both paths go through `guardrails.authorization.bind_tool_call`.

## Rationale
- **Product boundary:** the security boundary belongs to the product, and the shared foundation is reused across products (PRD §20).
- **Offline tests:** the adapter keeps tests offline and fast.

## Tradeoffs
- The two invocation paths have to stay equivalent. A shared test suite runs against both.

## Reconsider when
- MCP overhead pushes p95 past budget.
- The MCP SDK can't express the needed auth context. Then fall back to the direct calls with the same guard layer.

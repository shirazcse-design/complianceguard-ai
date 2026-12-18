# ADR-0012: Agent harness runtime: MCP SDK v2, offline tool retrieval, stored model responses

- **Status:** Accepted (Phase 4). Implements ADR-0001, 0002 and 0009, and records two deviations.
- **Date:** 2026-12-18

## Context
Phase 4 built the seven MCP tools and the single-agent harness. Four runtime choices weren't fixed by earlier ADRs:
- which MCP SDK version to use
- which retriever the requirement tools call
- how the model's conversation state is kept
- what the agent may decide

## Decisions
1. **MCP SDK:** the official `mcp` 2.3.0 (`MCPServer`, stdio transport), pinned `>=2.3,<3`. Tool logic lives in plain typed Python (`complianceguard/mcp/tools.py`). The MCP server and the in-process adapter both call `execute_tool`, and a contract test checks the two paths agree.
2. **Tool retrieval (deviation from ADR-0011):**
   - `get_control_requirements` does a direct lookup of the control's framework sections, plus a fixed per-control BM25 query over tenant policies.
   - `search_controls` uses BM25.
   - The embedding retriever chosen in ADR-0011 isn't used inside tools yet, because every free-text query would need a paid embedding call.
   - The no-substitution citation rule is enforced again in `create_assessment_draft` (pending chunks aren't citable; only retrieved chunks can be cited).
3. **Model state:** the Foundry model runs through the Responses API, chained with `previous_response_id`, so each response is **stored in the Foundry project**. That's acceptable for synthetic data only, and must be revisited before any non-synthetic use (`store=False` with encrypted reasoning items, or client-side history).
4. **Agent authority** (repo owner's choice):
   - The agent plans tool use, investigates gaps and writes the narrative.
   - The finding status always comes from the deterministic rules. The agent's own view is recorded as `agent_assessment`, and a disagreement is flagged for the reviewer.
   - The agent can SUBMIT, and that's all. Approving requires a human through a separate endpoint.
5. **Harness v2 early completion:** the run ends once the drafts exist. There's no summary turn, which saved 23% of model calls offline.

## Alternatives considered
- MCP SDK v1 (`mcp<2`, FastMCP): older API, and the newest version was already installed and audited.
- Embedding retrieval in tools: better recall on paraphrased queries (Phase 3), but a paid call per query, plus latency.
- Client-side conversation history: no server-side storage, but more tokens re-sent per turn, and reasoning items must be handled.
- Letting the agent propose the status: conflicts with ADR-0003 and the PRD rule that exact compliance thresholds are deterministic code.

## Consequences
- The live latency of 7–16 s per model turn dominates run time. v1's run p95 was 64.8 s, against the proposed ≤45 s target.
- Requirement lookups are deterministic and free. Paraphrased free-text searches are weaker than embedding search.

## Reconsider when
- Live free-text search quality matters for the agent (Phase 6 failure analysis). Then switch `search_controls` to embeddings, with a per-run embedding cap.
- Any non-synthetic data is processed. Then disable stored responses.
- MCP SDK v3 is released, or an audit finding affects `mcp` 2.x.

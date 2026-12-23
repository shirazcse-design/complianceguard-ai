# Architecture Decision Records

Each ADR covers Status / Context / Options / Decision / Rationale / Tradeoffs / Reconsider when. When a decision is revisited, add a new ADR that supersedes the old one rather than rewriting history.

| ADR | Decision |
|---|---|
| [0001](0001-agent-framework.md) | Custom Python state-machine harness |
| [0002](0002-single-vs-multi-agent.md) | Single agent with a cascade; multi-agent as a measured comparison |
| [0003](0003-rules-vs-ml-vs-llm.md) | Route by task, with rules first and escalation reasons recorded |
| [0004](0004-small-vs-large-model.md) | Small model by default; escalate; choose from the measured Pareto frontier |
| [0005](0005-model-vs-harness-optimization.md) | Optimize the harness first; A–F experiments |
| [0006](0006-local-vs-managed-vector-db.md) | Local vector baseline; Azure AI Search as a deferred experiment |
| [0007](0007-rag-vs-fine-tuning.md) | RAG; fine-tuning only for persistent behavioral failures |
| [0008](0008-session-vs-persistent-memory.md) | Session memory plus a curated, human-approved institutional store |
| [0009](0009-mcp-vs-direct-function-calls.md) | MCP server plus a direct-call adapter for tests |
| [0010](0010-local-vs-cloud-deployment.md) | Local first; Container Apps proposed after approval |
| [0011](0011-numpy-vector-store-and-retrieval-config.md) | NumPy in-memory store; section chunks with embedding retrieval; no-substitution grounding gate (refines 0006) |
| [0012](0012-agent-harness-and-tool-runtime.md) | MCP SDK v2; BM25/direct-lookup tool retrieval; stored Foundry responses (synthetic only); rules own the status |
| [0013](0013-application-layer-auth-persistence-and-review.md) | Signed dev auth (dev/test only); SQLite with append-only, verified audit; separate review endpoint; segregation of duties; scripted-only API runs |
| [0014](0014-llm-judges-and-regression-gates.md) | Narrow binary large-model judges; controlled-defect alignment set; human labels required for gating; offline CI regression gates |
| [0015](0015-uc1-agent-configuration-selection.md) | **Proposed:** large + optimized harness (D) as default if its cost fits; small + optimized (C) as fallback; no cascade; investigator→writer handoff as next candidate |
| [0016](0016-uc3-rev2-rev3-mapping.md) | UC3 limited: Rev. 2 → Rev. 3 mapping with NIST's change analysis as gold; LLM classifier with verbatim quotes; deterministic withdrawn rule gated |
| [0017](0017-release-rc1-decision.md) | Release candidate rc1: beta PASS, v1.0 BLOCKED (untrusted grounding judge); locked test run once |
| [0018](0018-foundry-agents-langfuse-observability.md) | 8 agents registered in Azure AI Foundry; agent observability in Langfuse (typed observations, sessions, scores) |
| [0019](0019-continuous-improvement-loop.md) | Continuous-improvement loop: mining → proposals with fixed criteria → sandbox → human-only approval → apply/rollback via active-version pointers |
| [0020](0020-scope-extension-and-uc2-monitoring.md) | Scope extended to UC2–UC7 (lean but measured, one phase each); UC2 monitor, two agents, human ticket queue |
| [0021](0021-uc4-document-generation.md) | UC4: rules-built fact sheets, structured claims checked by code, verifier agent, any failure blocks, GRC-leader sign-off |
| [0022](0022-uc5-policy-audit-copilot.md) | UC5 copilot: code gate before the model, read-only tenant-scoped tools, verbatim/number/status checks withhold unsupported answers |
| [0023](0023-uc6-access-review.md) | UC6 access review: rules flag, one agent recommends, code checks, a control owner decides; no revoke tool, nothing executed |
| [0024](0024-uc7-onboarding.md) | UC7 onboarding: rules assign training and track acknowledgments, one agent drafts, code checks, a GRC leader approves; nothing sent |
| [0025](0025-demo-console.md) | Local demo console: scripted and replayed agents through the real queues and decision endpoints; no model calls |

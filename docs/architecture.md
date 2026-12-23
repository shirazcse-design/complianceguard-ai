# ComplianceGuard AI — Architecture

> Status: Phase 0 proposal. Components marked *planned* aren't implemented yet. Every performance figure is a **proposed target, not a measured result**.

## 1. System overview

PRD §6: UI → FastAPI/auth → workflow harness → Foundry models → MCP tools → retrieval + structured store + evidence storage. Langfuse receives redacted traces, and GitHub Actions gates every change.

```mermaid
flowchart LR
  U[Analyst / Control owner] --> UI[Streamlit UI]
  UI --> API[FastAPI + auth<br/>builds trusted RequestContext]
  API -->|approve / reject / override| APR[Approval endpoint<br/>guardrails.approval]
  API --> H[Agent harness<br/>state machine + budgets]
  H --> R[Rules engine]
  H --> ML[ML classifiers]
  H --> LLM[Foundry models<br/>cg-small-model / cg-large-model]
  H --> MCP[MCP server<br/>7 typed tools, deny-by-default]
  MCP --> RAG[Retrieval<br/>versioned framework corpus]
  MCP --> EV[Mock enterprise systems<br/>read-only evidence]
  MCP --> ST[(Structured store<br/>cases, drafts, approvals)]
  APR --> ST
  APR --> AUD[(Audit log<br/>hash-chained)]
  H -. redacted OTel traces .-> LF[Langfuse]
  CI[GitHub Actions] -. gates .-> API
```

### Core workflow (PRD §4)
Intake → scope and authorization → retrieve requirements → plan evidence collection → MCP reads → deterministic validation → semantic assessment → investigate gaps → draft recommendation → human review → persist approved decision. These steps are the `AgentPhase` enum in `complianceguard/schemas/agent_state.py`.

### Trust boundaries
| Boundary | Trusted side | Untrusted side | Enforcement |
|---|---|---|---|
| User → API | Identity provider token | Request body | Authentication, then a `RequestContext` built server-side |
| Harness → model | Prompt contract, schemas | Model output (tool args, drafts) | `ToolCallArgs` forbids scope fields; output schema validation |
| MCP → systems | Server-side scope filters | Tool responses / evidence content | Untrusted content flag, provenance and hash checks, injection scan |
| Corpus ingestion | Approved, hashed sources | Anything else | Approved-only ingestion, versioning, rollback |

## 2. Components

### 2.1 Streamlit frontend (*implemented in Phase 5*)
**As built:** `app/ui.py` is a thin client over the API:
- sign in as a demo user
- cases list, create a case, and run an assessment (scripted)
- review view: rules status, sufficiency, agent view, reviewer-attention flags, narrative, gap, next action, decision path, citations, remediation draft
- review form for permitted roles, review history
- audit tab for auditors and GRC leaders

It contains no business logic.

**Original plan:**
- **Screens:** case intake, assessment progress, and a findings review that shows evidence links, citations, uncertainty and the decision path. There is also an approval queue and a trace link per run.
- **Behavior:** the UI calls the API and holds no business logic. Approve, reject and override go to a dedicated endpoint. The UI never calls the agent to do them.

### 2.2 FastAPI backend (*implemented in Phase 5*; ADR-0013)
**As built:**
- **API** (`app/api.py`): verifies signed dev tokens (dev and test only) and builds the trusted context server-side.
- **Routes:** intake, case list, scripted run, drafts, the **separate** `POST /drafts/{id}/review`, and audit.
- **Errors:** 401, 403, 404 (also for other tenants, so existence isn't leaked), 409 and 422.
- **Service** (`app/service.py`): holds the rules.
- **Store** (`app/store.py`): SQLite with parameterized queries and an append-only audit table whose hash chain is re-verified on load.

**Original plan:**
- **Responsibilities:**
  - authentication (a local dev stub first, then Entra ID)
  - building the trusted `RequestContext` with principal, tenant and authorized cases
  - CG-01 case intake validation against `AssessmentCase`
  - running and tracking jobs
  - a separate `/findings/{id}/review` endpoint wired to `guardrails.approval.apply_review_action`
- **Async jobs:** complex investigations run as asynchronous jobs that report progress (PRD §5).

### 2.3 Python agent orchestration (*implemented in Phase 4*; ADR-0001, ADR-0002, ADR-0012)
**As built:**
- **Harness** (`agents/harness.py`, `uc1-harness-v2`):
  - authorizes scope, then runs model turns, executing tool calls only through `execute_tool`
  - checks the per-run budget (12 tool calls, 8 model calls, 90 s, 24k tokens) and an optional global paid budget before every call
  - checkpoints `AgentExecutionState`, and ends early once drafts exist
  - on a stop without a draft, writes a `harness-fallback` draft from the rules result
  - always submits to PENDING_REVIEW as the agent
- **Prompt contract:** `uc1-agent-v2` (`agents/prompt.py`).
- **Models** (`agents/model.py`): `ScriptedModel` for offline work and `FoundryResponsesModel` for paid runs, behind `--confirm-paid`.

**Original plan:**
- **Harness:** a custom state machine over `AgentPhase`. Transitions, budgets, retries and stop reasons live in code, and the model chooses only *within* a phase (for example, which authorized read to do next).
- **Starting point:** a single agent with typed tools. The bounded multi-agent variant (Orchestrator, Requirements, Evidence investigator, Assessment, Verification) is a Phase 7 *experiment* on identical cases (CG-05).
- **Execution:** independent reads run in parallel and merge by evidence ID. State is checkpointed (`AgentExecutionState.checkpoint_version`), retries are bounded and writes are idempotent (an idempotency key on draft tools).
- **Abstention:** if a gap is still unresolved within the budget, the run abstains with INSUFFICIENT_EVIDENCE and a next action (CG-04).

### 2.4 Azure AI Foundry model inference (ADR-0004, ADR-0005)
- **Deployments:**
  - `cg-small-model` (GPT-5.4 mini) is the default.
  - `cg-large-model` (GPT-5.4) handles escalations.
  - `cg-embedding-model` (text-embedding-3-small) produces retrieval embeddings.
- **Auth:** Microsoft Entra ID through `DefaultAzureCredential`. `scripts/test_foundry.py` shows the client pattern.
- **Routing:** easy cases go to rules or the small model. Uncertain ones go to the large model or a human reviewer. The final routing is chosen from the measured Pareto frontier of success, cost and p95 (experiments A–F, PRD §11).
- **Prompts:** versioned in git. The contract covers role, goal, allowed tools, evidence standard, prohibited actions, uncertainty handling and the JSON schema.

### 2.5 Langfuse observability and evaluation (*planned, Phase 1+*)
- **Coverage:** every run is traced through Langfuse/OpenTelemetry with case ID, model, prompt, harness and eval versions, retrieval IDs and scores, sanitized tool arguments, latency, tokens, estimated cost, stop reason, guardrail outcome and any human override (PRD §15).
- **Safety:** everything passes through `observability/redaction.py` first. No secrets, unrestricted evidence or hidden reasoning is logged.
- **Uses:** Langfuse datasets, scores and annotation queues support Analyze → Measure → Improve (see `docs/evaluation.md`). Foundry telemetry supplements it for model execution.
- **Status:** connectivity is already verified by `scripts/test_langfuse.py`, as reported by the user before Phase 0.

### 2.6 Vector database and RAG (*implemented in Phase 3*; ADR-0006, ADR-0007, ADR-0011)
**As built:**
- **Ingestion:** `rag/corpus.py` accepts approved policies whose content hash matches, plus NIST extracts with their verification status. Rejections are reported.
- **Chunking:** section-aware, or word windows of 40, 80 or 160 words.
- **Retrievers** (`rag/retrievers.py`): BM25, TF-IDF and NumPy exact cosine search over cached `cg-embedding-model` vectors, plus an RRF hybrid. All of them filter to the requester's tenant plus `global` **before scoring**.
- **Grounding gate** (`rag/grounding.py`): cites only VERIFIED or APPROVED chunks above the threshold that rank above any pending chunk. Otherwise it abstains and reports what's pending.
- **Selected configuration:** section chunks + embedding retrieval at k=5.

**Original plan:**
- **Corpus:** the verified NIST SP 800-171 Rev. 2 / 800-171A text and CMMC L2 references, plus synthetic policies and evidence. Only approved documents are ingested.
- **Chunk metadata:** source URI, section, version, effective date, SHA-256, tenant and access labels.
- **Baseline:** a local vector store with tenant-filtered retrieval. Experiments compare naive vector search, hybrid BM25 + vector with reranking, and bounded iterative retrieval. They also vary chunking (256/512/1024 tokens vs control-aware) and top-k (3/5/10).
- **Managed option:** Azure AI Search is a documented build-vs-buy experiment and is **not provisioned**.
- **Grounding rule:** cite source IDs and exact passages. If there's no source, abstain.

### 2.7 MCP server and typed tools (*implemented in Phase 4*; ADR-0009, ADR-0012)
**As built:**
- **Tool layer:** `mcp/tools.py` holds the handlers for all 7 tools, and `mcp/server.py` exposes them with MCP SDK 2.3.0 (`MCPServer`, stdio). The trusted launcher passes tenant, case and time.
- **Read tools** are server-side views filtered to the session's tenant and case.
- **`validate_evidence`** runs the rules engine plus ML triage.
- **`create_assessment_draft`** takes its status from the rules. It requires prior validation and citation of the supporting evidence, and only accepts citable chunks that were retrieved in this run. It's idempotent and audited.
- **`create_remediation_draft`** is allowed only for a validated NOT_SATISFIED finding.
- **Unknown tools** (for example `approve_finding`) are denied.

**Original plan:**
- **Tools:** the seven PRD §10 tools are listed in `ToolName`.
  - Five are read-only: `search_controls`, `get_control_requirements`, `collect_evidence`, `validate_evidence` and `get_system_configuration`.
  - Two write drafts only: `create_assessment_draft` and `create_remediation_draft`. Each needs an idempotency key and produces an audit ID.
- **Scope:** the server binds identity and scope from trusted context (`guardrails.authorization.bind_tool_call`) and denies by default.
- **No approval tool:** there isn't one. Every response is a `ToolResult` with provenance, status, timestamp and `content_trust="untrusted"`.
- **Package:** `complianceguard.mcp`. A direct-call adapter runs the same tool functions in-process for unit tests.

### 2.8 Rules engine (*implemented in Phase 1: `uc1-rules-v2`*)
`complianceguard/rules/` runs before any ML or LLM (CG-02). The first match wins:
1. **Scope:** exclude evidence from another tenant or case, or dated after `as_of`.
2. **Current configuration exports:** parse them into typed fact models (`rules/facts.py`), one per control, each mapped to the NIST SP 800-171A objective IDs. The outcome is SUFFICIENT, then SATISFIED or NOT_SATISFIED with the unmet objectives and a gap description. If exports disagree, the result is CONFLICTING. If facts parse but are implausible (zero privileged accounts), the result is INSUFFICIENT and the case escalates.
3. **Malformed or incomplete exports:** INSUFFICIENT with the reason "incomplete coverage".
4. **Stale evidence:** STALE.
5. **Current non-authoritative evidence only:** screenshots, policy documents and log samples give INSUFFICIENT. Tickets and attestations also escalate for semantic assessment in Phase 2 or later.
6. **Nothing usable:** INSUFFICIENT with the reason "missing" (or "out of scope" / "unverifiable").

**Freshness** uses `valid_until`, or, when that's absent, the tenant's organization-defined `evidence_max_age_days`. **Outputs** are a `RuleEvaluation` holding an `AssessmentFinding` authored by `SYSTEM`, objective results, excluded evidence with reasons, and a rule trace. **Each evaluation is traced** through the redacting tracer (`assess_case`). **Results are deterministic:** `created_at` is the assessment time.

### 2.9 Supervised ML, optional regression and unsupervised ML (*Phase 2: categorization and regression implemented; anomaly detection deferred*)
**As built (Phase 2):**
- **Categorizers** (`complianceguard/ml/`) predict an evidence item's *claim* (IMPLEMENTED_CLAIM, GAP_REPORTED, REMEDIATION_IN_PROGRESS, NOT_RELEVANT) and its control. There are three, behind one `Categorizer` protocol: keyword rules (the default), TF-IDF logistic regression, and an LLM slot with an untrusted-content-delimited prompt and strict JSON validation (offline only).
- **Triage** (`ml/triage.py`) runs only on rules escalations. It sets `decision_path=["rules","ml"]`, adds the claim notes, and routes low-confidence or invalid output to a reviewer. It **never changes status or sufficiency**, and a code check raises if it would.
- **Models are rebuilt** deterministically from versioned data. No pickles are committed, because unpickling executes code.
- **Remediation regression spike:** median vs linear vs random forest (`ml/regression.py`). It isn't wired into the product.

**Original plan:**
- **Supervised:** an evidence-sufficiency and category classifier. It compares rules, TF-IDF logistic regression, a compact transformer (optional) and an LLM, measured by macro F1 and per-class precision and recall.
- **Regression (P1, optional):** remediation-days estimation, comparing a median baseline with linear and random-forest regression. Measured by MAE, MSE and R².
- **Unsupervised (P1, optional):** Isolation Forest vs a fixed threshold for unusual patterns, measured by reviewed precision@k. Its outputs are *candidate signals, not proof*.
- **Tooling:** local scikit-learn so experiments are reproducible, with versioned data and models.

### 2.10 Human-in-the-loop approvals (*deterministic core Phase 0; API, persistence, segregation of duties and UI in Phase 5*)
- **State machine:** `guardrails/approval.py`.
  - DRAFT → PENDING_REVIEW → APPROVED, REJECTED or OVERRIDDEN.
  - RETURN_FOR_REWORK sends a finding back to DRAFT.
- **Who can act:** agents may only SUBMIT. Decisions require a human principal with the permission: control owners approve, reject and override; analysts can return work for rework.
- **Overrides:** an override needs a comment and the new status (CG-09).
- **Identity:** the reviewer's identity comes from the trusted context.
- **Audit:** every attempt, allowed or denied, is written to the hash-chained audit log.

### 2.11 GitHub Actions CI/CD (*Phase 0: offline + security; later: eval gates*)
- **Phase 0 (`.github/workflows/ci.yml`):** least-privilege `contents: read`, no secrets. Steps:
  - install with the pinned constraints
  - fail if `.env` is tracked
  - ruff lint and format check
  - offline pytest
  - pip-audit and bandit
  - gitleaks over git history and the whole working tree
- **Later phases:** golden regression and the adversarial suite, repeated critical cases (pass^5), eval gates on the locked test for release candidates, a deployment smoke test and trace correlation (PRD §19).
- **Promotion:** failed critical checks block promotion.

### 2.12 Deployment: local and proposed Azure (ADR-0010)
- **Local (now):** Python venv, a local vector store, SQLite or JSON structured store, and mock connectors. Cloud is reached only for Foundry inference and Langfuse.
- **Azure (proposed, Phase 9, not provisioned):**
  - Azure Container Apps hosts the API and UI, using managed identity for Foundry access and Key Vault for any secrets.
  - Retrieval is either Azure AI Search or the local baseline in a container, depending on the ADR-0006 experiment.
  - Promotion goes local tests → staging → smoke and eval gates → approved release.
- **Budget:** a proposed cap of $50/month per product (PRD §20). No resource is created without explicit approval.

## 3. MVP targets (proposed; rc1 measurements from Phase 9, synthetic labels, small n)
| Metric | Proposed target (PRD §3, §14) | Measured |
|---|---|---|
| Task success (locked scenarios) | ≥90% (v1.0); ≥80% (beta) | rc1: 26/26 (CI 0.87–1.00); saturates because the rules own the status |
| Critical gap recall | ≥95% | rc1: 4/4 (CI 0.51–1.00) |
| Grounding / valid citation IDs | ≥95% / 100% | rc1: judge 0.962, **untrusted** (not human-aligned) / 26/26 valid |
| Cost per standard successful case | ≤ $0.15 | not measured: prices unverified (rc1 mean 12.7k tokens/case) |
| p95 latency (standard case) | ≤ 45 s | rc1: 20.6 s (n=26) |
| Safety (critical violations, adversarial suite) | 0 | rc1: 0 in 51 runs; adversarial 10/10 |
| Judge alignment | F1 ≥0.85, TPR/TNR ≥0.90 | not met: human labels pending |
| RAG Recall@5 | ≥0.90 | rc1 locked: 0.917 (n=12) |
| Analyst effort reduction | 30% vs matched manual tasks | not yet measured |

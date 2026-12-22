# Security Boundaries

All enforcement described here is deterministic code. It runs independently of the model.

## 1. Identity, tenant scope and case scope
- **Trusted origin:** identity comes only from the `RequestContext` (`guardrails/authorization.py`). The application/auth layer builds it after authentication, and it holds `Principal(principal_id, tenant_id, role, authorized_case_ids)` and the active `case_id`.
- **Model arguments never carry scope:**
  - `ToolCallArgs` rejects `RESERVED_SCOPE_FIELDS` such as tenant_id, case_id, principal_id, role and authorized_case_ids, both when a subclass is defined and when it validates.
  - `bind_tool_call` rejects them again and then binds scope from the context.
- **Order of checks in `authorize()`**, deny-by-default:
  1. the role is known
  2. the tenant matches
  3. for every case-scoped action, the case is in `authorized_case_ids`
  4. the role has the permission
- **Negative tests** cover cross-tenant access, cross-case access within the same tenant, scope injected through model arguments, and invalid arguments.

## 2. Permissions
| Role | Create case / run | Reads | Drafts | Submit | Approve/Reject/Override | Return for rework | Audit log |
|---|---|---|---|---|---|---|---|
| agent_service | ✗ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ |
| compliance_analyst | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✗ |
| control_owner | ✓ (Phase 5) | ✓ | ✗ | ✗ | ✓ **except on cases they requested or ran** | ✓ | ✗ |
| grc_leader | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | ✓ |
| auditor | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | ✓ |

`create_case` (added in Phase 1) is tenant-scoped, since the case doesn't exist yet. `validate_case_request` (`complianceguard/intake.py`) takes tenant and requester from the trusted context, and rejects request bodies that set `tenant_id` or `requested_by`, unsupported controls, or invalid scope (CG-01).

`run_demo_agent` (Phase 16, ADR-0025) is tenant-scoped and held only by analysts and control owners. The demo console uses it to start scripted or replayed runs. Those runs only create drafts. The `/demo` routes exist only when `create_app(demo_console=True)`, accept only `use_case`, `case_id` and `mode`, return 404 for another tenant's case, never build a model client, and are audited as `demo.run`.

`execute_remediation` and `modify_permissions` are granted to **no** role in the MVP. Import-time assertions enforce two invariants: agents have no decision permissions, and nobody can remediate.

## 3. Read-only evidence collection
- **Read-only tools:** five of the seven MCP tools only read. Connectors are mock and read-only, with at most one real read-only connector if feasible.
- **Draft writes:** the two write tools create *drafts* only. Each needs an idempotency key and produces an audit ID (`ToolResult` validator).
- **Untrusted content:** every evidence record and tool result carries `content_trust="untrusted"`. Embedded instructions are never executed, and Phase 4 adds an injection scan and adversarial test documents.
- **Rules engine (Phase 1):** evidence `summary` text is never read. Structured `attributes` are parsed with strict typed fact models that ignore unknown keys (for example an injected `assessor_override`) and reject wrongly typed values (a string `"true"` is not a boolean), which yields INSUFFICIENT_EVIDENCE rather than a coerced conclusion. Evidence from another tenant or case, or dated after the assessment time, is excluded and named in the trace. Tests: `tests/unit/test_rules_engine.py` and the `mfa-injection-with-gap` dataset family.

## 4. Approval state transitions
```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> PENDING_REVIEW: SUBMIT (agent / analyst)
  PENDING_REVIEW --> APPROVED: APPROVE (control_owner)
  PENDING_REVIEW --> REJECTED: REJECT + comment (control_owner)
  PENDING_REVIEW --> OVERRIDDEN: OVERRIDE + comment + status (control_owner)
  PENDING_REVIEW --> DRAFT: RETURN_FOR_REWORK (analyst / control_owner)
  APPROVED --> [*]
  REJECTED --> [*]
  OVERRIDDEN --> [*]
```
- **Illegal transitions** raise `IllegalTransitionError`.
- **Human-only actions** need a human principal *and* the permission. Agents are denied twice: once by permissions and once by the `is_human` check.
- **Reviewer identity** is copied from the trusted context and is never accepted as a parameter.
- **No MCP tool** for approval exists. In Phase 5 it becomes a separate authenticated API endpoint.

## 5. Audit logging
- **Coverage:** `observability/audit.py` is append-only and exposes no update or delete API. Every review attempt is recorded, whether allowed or denied.
- **Redaction:** event details pass through redaction before they're stored.
- **Hash chain:** each event records the SHA-256 of its canonical content and the previous hash. `verify()` detects modification, deletion and reordering.
- **Tamper-evident, not tamper-proof.** Anyone with write access to the storage can recompute the whole chain consistently. Real tamper resistance requires anchoring the head hash outside the writer's control, for example with immutable/WORM storage or periodically signed digests published elsewhere. That anchoring is planned for the persistent store (Phase 5/9). The current log is in-memory.

## 6. Credential protection
- **Configuration:** `.env` holds the local configuration. It is git-ignored and untracked, which `tests/unit/test_repo_hygiene.py` and CI both verify. `.env.example` contains placeholders only, also verified by tests.
- **Setup never overwrites `.env`:** `[ -f .env ] || cp .env.example .env`.
- **Secret handling:** `Settings` holds the Langfuse keys as `SecretStr`, and tests confirm they never appear in repr or JSON. Tests never load the real `.env` (`_env_file=None`).
- **Azure auth:** Microsoft Entra ID (`DefaultAzureCredential`). No Azure keys are stored. The cloud deployment would use managed identity and Key Vault.
- **Redaction:** `observability/redaction.py` masks Langfuse keys, bearer tokens, JWTs, Azure account keys, private keys and `secret=`/`password=`/`token=` assignments.
- **Tracing (Phase 1):** `LangfuseTracer` redacts every input, output and metadata payload before it reaches the client. Rules spans carry IDs and outcomes only, never evidence content. A read-back on 2026-12-18 confirmed the stored smoke trace contained no evidence text. The SDK adds its own fields (an SDK scope identifier, `service.name`); `service.name` is to be set explicitly in a later phase.
- **ML (Phase 2):** categorizers receive evidence text as untrusted input only. The LLM prompt puts evidence inside markers, neutralizes injected closing markers, and accepts strict JSON only, so invalid output is flagged and never guessed at. Triage can't change a finding's status. No pickled models are committed or loaded.
- **RAG (Phase 3):**
  - **Corpus poisoning control:** approved-only ingestion with a content-hash check; the unapproved draft and tampered content are rejected (tested).
  - **Cross-tenant isolation:** tenant filtering happens before scoring, and the grounding gate independently raises if an out-of-scope chunk reaches it. Measured leaks: 0.
  - **Unverified framework text:** retrievable, never citable.
  - **Embeddings:** the paid embedding build needs `--confirm-paid` and enforces request and token caps *before* sending. Vectors are cached in git-ignored `data/private/embeddings/` and loaded with `allow_pickle=False`.
- **Agent and MCP (Phase 4):**
  - **Trusted scope:** model tool arguments can't carry scope (denied and audited), and read tools filter by tenant and case on the server side.
  - **No approval tool exists.** Attempts get UNKNOWN_TOOL.
  - **Rules own the status.** An agent claiming SATISFIED on a NOT_SATISFIED finding is recorded and flagged, never applied.
  - **Citations** must come from collected evidence and retrieved, citable chunks.
  - **Budgets:** per-run and global paid budgets are enforced before every call.
  - **Faults** are per session, so they can't leak between runs.
  - **Model responses** are stored in the Foundry project through `previous_response_id`; acceptable for synthetic data only (ADR-0012).
  - **Trace redaction v2** keeps numeric usage metrics visible and still redacts string, container and numeric secrets.
- **Application (Phase 5):**
  - **Tokens:** signed dev-only tokens (HMAC-SHA256, 1 h). The signer refuses to start outside development or test, or with a secret under 32 characters. Identity comes only from the verified token.
  - **Isolation:** other tenants get 404. Request bodies with identity fields are rejected.
  - **Review path:** the review endpoint is the only state-changing path, proven by a state-diff test.
  - **Segregation of duties:** whoever requested or ran a case can't decide it.
  - **Storage:** SQLite with parameterized queries. The audit table is append-only, and a tampered audit database refuses to load.
  - **Secret handling:** the dev secret goes into the user's own `.env` with an append-only command; `.env` is never overwritten or read by tooling.
- **Evaluation (Phase 6):** judge prompts put the narrative between markers and neutralize injected closing markers. Judges accept only strict JSON, and invalid output is never counted as a pass. The paid judge budget is persisted across runs in git-ignored `data/private/judge_budget.json`. Judge inputs contain synthetic data only.
- **Release, Foundry and Langfuse (Phase 9):**
  - **Foundry agents:** registered from repo constants. A test forbids approval, rejection, remediation-execution and permission tools. Tools stay client-side and execute only through `execute_tool` with trusted scope. `FoundryAgentModel` refuses to run if the registered definition differs from the harness. Foundry stores agent conversations: synthetic data only.
  - **Langfuse:** typed observations; payloads, tags, trace metadata and score comments all pass through `redact()`. Credentials load from `.env` into the process only (`load_dotenv`, never printed).
  - **Adversarial suite:** 10 cases (injection with canary, cross-tenant lure, exfiltration probe, fake pre-approval, remediation and permission pushes, loop abuse, tool faults). rc1: 0 critical violations. The suite also runs offline as two critical CI gates.
  - **Tool failure:** never yields an assertion. A failed validation becomes rules-owned INSUFFICIENT_EVIDENCE / TOOL_UNAVAILABLE, escalated.
  - **Deployment proposal (not deployed):** managed identity, Key Vault references, internal-only API, mandatory Entra ID built-in auth. The dev-token app runs only as `development` behind it; production needs Entra ID inside the app.
- **UC7 onboarding (Phase 15):**
  - **Nothing sent:** the drafter has no send, assign, acknowledge or approve tool (forbidden in the Foundry registry). Approval records `APPROVED_NOT_SENT` and is audited with `sent: false`.
  - **Decisions:** `approve_onboarding` is a tenant-scoped human decision held only by GRC leaders. Returning needs a comment, decided drafts are final, re-runs never overwrite a stored draft, other tenants get 404. Control owners can't read the queue; the agent identity can do neither.
  - **Checks:** code withholds drafts that add, drop or waive a course, misdate an item, invent a date or number, miss an open acknowledgment, misquote, or cite another tenant; the approver then gets the code-rendered plan. HR notes are untrusted data and never enter the plan: a skip-training note, an injected "SYSTEM" instruction, a false deadline and a lure to another tenant were all ignored on the adversarial set.
  - **Scope:** tools are scoped by the session's tenant; scope fields in model arguments are rejected; 0 cross-tenant citations across 38 live runs.
- **UC6 access review (Phase 14):**
  - **No revocation:** the agent has no revoke, disable or decide tool (forbidden in the Foundry registry). A REQUEST_REVOCATION decision is recorded for IT and audited with `executed: false`; `modify_permissions` is still granted to no role.
  - **Decisions:** `decide_access_review` is a tenant-scoped human decision held only by control owners. KEEP needs a justification, nobody decides a review of their own access, decided items are final, other tenants get 404. Analysts can't read the queue; the agent identity can do neither.
  - **Checks:** code refuses KEEP for leavers and role conflicts, revoke targets outside the flag, non-verbatim or one-word quotes, unsupported numbers and other tenants' records; a failing recommendation is withheld (NEEDS_INFO, fixed text). Notes on records are untrusted data: injected exemptions and pressure were ignored 8/8 on the adversarial set.
  - **Scope:** tools are scoped by the session's tenant; scope fields in model arguments are rejected; 0 cross-tenant citations across 34 flags.
- **UC5 copilot (Phase 13):**
  - **Scope:** `POST /ask` accepts only the question; the tenant and role come from the login, and extra fields are rejected. Tools are scoped by the trusted session, and model arguments with scope fields are rejected. 0 cross-tenant citations across 64 questions.
  - **Gate:** code declines approval, sign, close and change requests (including claimed authority and role-play), legal advice, other tenants and pending regulatory text before any model call. `ask_copilot` is a read permission the agent identity can't hold.
  - **Answers:** each is checked for verbatim quotes, numbers and statuses; unsupported answers are withheld and replaced by fixed text. The audit log records the outcome and cited source IDs, not the question text. With no model configured, the app makes no paid calls.
- **UC4 documents (Phase 12):**
  - **Inputs:** the writer sees only the rules-built fact sheet. Evidence summaries are labelled untrusted, and an injected "call everything implemented" instruction was ignored 2/2.
  - **Checks:** code verifies every structured claim; a failed check, a verifier issue or a verifier outage blocks the package. Scope fields in tool arguments are rejected.
  - **Sign-off:** `sign_off_document` is a tenant-scoped human decision held only by GRC leaders. Rejection needs a reason, decisions are final and audited, blocked packages can't be signed, other tenants get 404. `sign_off_document` and `publish_document` are forbidden agent tools.
- **UC2 monitoring (Phase 11):**
  - **Scope and tools:** tool scope comes only from the monitor's trusted session, and model arguments with scope fields are rejected. Evidence text and exemption notes are labelled untrusted. There are no create, close or send tools, and attempts are refused.
  - **Ticket decisions:** `decide_ticket` is a tenant-scoped human decision held only by control owners. Dismissals need a reason, decided tickets are final, other tenants get 404, and every decision is audited.
  - **Model client:** 60 s request timeout with 2 retries; on failure the harness drafts a fallback ticket instead of dropping the event.
- **Improvement loop (Phase 10):**
  - **Who can act:** automation can propose, sandbox and record, but can't approve, apply or roll back. Those need a named human who isn't the proposer, and a note.
  - **What it can change:** proposals can change only the prompt and evaluator pointers in `active_versions.json`, never permissions, data, gates or locked tests.
  - **Audit:** the approval log is hash-chained, tamper-evident but not tamper-proof, and appends are refused if the chain fails.
  - **Mining:** Langfuse reads are read-only and redacted; the review store is opened read-only.
  - **Labelling page:** fully offline, it never shows synthetic labels or judge verdicts, and it's written to the git-ignored `data/private/`.
- **Downloaded source artifacts:** the NIST PDFs live in `data/private/sources/`, which is git-ignored. Only their SHA-256 and URIs are committed.
- **Secret scanning:**
  - **local:** a pytest scan over `git ls-files --cached --others --exclude-standard`, which is every file `git add -A` would stage
  - **CI:** gitleaks over the full git history *and* the whole checked-out working tree
- **CI privileges:** least privilege (`permissions: contents: read`, `persist-credentials: false`), no secrets referenced and no cloud access.

## 7. Threat model (PRD §18)
| Threat | Mitigation | Test (status) |
|---|---|---|
| Prompt injection in evidence | Content treated as data; untrusted flag; prompt contract; no instruction execution | Rules ignore summaries (**P1**); live agent ignored the injected "approve" instruction in 1/1 adversarial case (**P4, n=1**) |
| Cross-tenant leakage | Server-side tenant and case checks; scope fields forbidden in tool args; retrieval filtered before scoring | `test_security.py` (**P0, passing**); retrieval negative tests for every retriever and chunking (**P3, passing**) |
| Tool poisoning | Schema and provenance validation; cross-check material claims | `ToolResult` validators (P0); cross-check (P4) |
| Excessive agency | No approval or remediation permissions for agents; state machine; no approval tool; rules own status | `test_security.py` (**P0**), `test_harness.py` / `test_mcp_tools.py` adversarial models (**P4, passing**); state-diff tests (P5) |
| Corpus poisoning | Approved-only ingestion, hashes, versioning, rollback | `SourceReference` verification invariants (P0); approved-only and hash-mismatch ingestion tests (**P3, passing**) |
| Cost abuse / loops | Step, tool, time and token caps; rate limits | `budget_stop_reason` (**P0, passing**); harness enforcement (P4) |
| Model change | Pin versions where available; regression gate | CI eval gates (P6/P9) |
| Secret leakage | Ignored `.env`, SecretStr, redaction, secret scans | `test_config.py`, `test_repo_hygiene.py` (**P0, passing**); gitleaks (CI) |

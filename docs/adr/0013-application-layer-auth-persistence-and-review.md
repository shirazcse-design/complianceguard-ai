# ADR-0013: Application layer: dev auth, SQLite persistence, separate review path, segregation of duties

- **Status:** Accepted (Phase 5, repo owner's choices on auth, segregation of duties and API runs)
- **Date:** 2026-12-18

## Context
Phase 5 adds the FastAPI backend and the Streamlit review UI (CG-01, CG-06, CG-09). The PRD requires:
- a trusted identity and context
- a separate authenticated approval path, with no approval tool for agents
- persisted draft and approval state, and rejection of unauthorized writes
- reviewer overrides with an audit record

## Decisions
1. **Authentication: signed local development tokens** (`app/auth.py`).
   - HMAC-SHA256 tokens with a 1-hour lifetime for synthetic demo users.
   - Role and tenant come from a server-side directory.
   - Signatures are verified in constant time, and expiry and environment are checked.
   - The signer **refuses to start** outside `development` or `test`, or without a secret of at least 32 characters (`CG_DEV_AUTH_SECRET`; placeholder only in `.env.example`).
   - Microsoft Entra ID (OIDC) is the documented production replacement.
2. **Persistence: stdlib `sqlite3`** (`app/store.py`).
   - Parameterized queries only, no ORM.
   - The database lives in git-ignored `data/private/app.db`.
   - Audit events are written by an append-only sink, and the **hash chain is re-verified on every load**: a tampered database refuses to start. This makes the log tamper-evident, not tamper-proof.
3. **Separate review path:** `POST /drafts/{id}/review` → `guardrails.approval.apply_review_action` is the only way to change review state.
   - The agent has no token and no approval tool.
   - A state-diff test asserts that no other endpoint changes review state or finding status.
4. **Segregation of duties** (repo owner's choice):
   - Principals who requested or ran a case can't APPROVE, REJECT or OVERRIDE its findings. Returning it for rework is allowed.
   - Control owners may now request and run assessments of their own controls. This makes the rule meaningful: with the previous role matrix it could never trigger.
5. **API runs use the scripted agent only.** The live model stays CLI-only behind `--confirm-paid`.
6. **Integrity of decided state:**
   - Re-running a case is refused (409) while any draft is under review or decided.
   - Each run gets a run tag in its draft IDs, so a later run can never overwrite an earlier draft.
7. **Tenant isolation at the HTTP layer:** other tenants' cases and drafts return **404**, not 403, so their existence isn't leaked.

## Alternatives considered
- **Unsigned demo header:** trivially spoofable.
- **Entra ID now:** needs app registration and admin consent, and makes CI harder.
- **SQLAlchemy:** more abstraction than four tables need.
- **Live model from the UI:** a misconfigured flag could incur cost from a button click.

## Consequences
- Local setup needs one secret added to `.env` by the user. The README never overwrites `.env`.
- Single-process SQLite is fine for the demo, not for multi-instance deployment.
- Runs are synchronous; the PRD's asynchronous jobs for complex investigations are deferred.

## Reconsider when
- **Any hosted or shared deployment:** move to Entra ID and Postgres or another managed store, anchor the audit head hash externally, and use a background job queue.
- **Live model runs from the UI are needed:** add a per-user budget and an admin-only flag.

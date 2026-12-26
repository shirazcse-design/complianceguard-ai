# ADR-0020: Extend scope to UC2–UC7; UC2 continuous monitoring design

- **Status:** Accepted (Phase 11, at the repo owner's request)
- **Date:** 2026-12-21
- **Amended 2026-12-26:** UC6 and UC7 were built, then removed at the owner's request. The scope is now UC1–UC5, and ADR-0023 and ADR-0024 were deleted with them.

## Context
The PRD's MVP is UC1 (P0) and UC3 limited (P0). UC2 and UC4 are P1; UC5–UC7 are P2. On 2026-12-21 the repo owner asked to build all remaining use cases within about two days, each visible in Azure AI Foundry, traced in Langfuse and shown on the portfolio dashboard. This ADR records that scope change instead of diverging from the PRD silently.

## Decisions: scope
1. **Order:** Phase 11 UC2, then 12 UC4, 13 UC5, 14 UC6, 15 UC7. UC3 expanded comes last, only if time allows.
2. **Lean but measured rigor per use case:**
   - a development set
   - a held-out set of about 10 events, run once
   - 3–5 adversarial cases
   - CI gates for the deterministic parts
   - caveats on the dashboard

   This is lighter than UC1's full release benchmark, and the dashboard says so.
3. **Every use case gets:** its agents in the Foundry registry, Langfuse sessions with scores, a tab on the one dashboard, and a stop for human review per phase. The budget is about 120 calls / 250k tokens per use case.
4. **Agents never get approve, execute, revoke or send tools.**

## Decisions: UC2 design
1. **A deterministic monitor** replays 12 weekly snapshots over 36 synthetic system-control pairs.
   - **Snapshot view:** the latest export per (source system, evidence type). A newer export from the same source supersedes the old one; different sources can still conflict.
   - **Decisions:** UC1's rules engine decides the status.
   - **Detected events:** evidence expiring within 30 days, evidence expired, status drift, a return to SATISFIED (informational), and MFA exemptions without written CISO approval or older than 90 days (the Orion standard).
   - **Missing evidence never becomes a failure.**
2. **Two agents, registered in Foundry:**
   - `cg-uc2-monitor` investigates with read-only tools.
   - The system builds a handoff from what the tools actually returned.
   - `cg-uc2-ticket-writer` drafts one ticket.
   - **Severity and due date come from the rules.** Citations must be evidence or citable policy actually retrieved in that run.
   - **Fallback:** if the agents fail, the harness drafts a minimal ticket, so a detected problem is never dropped.
3. **Ticket queue:**
   - Tickets are stored in the review app, behind `GET /tickets` and `POST /tickets/{id}/decision`.
   - The new tenant-scoped permission `decide_ticket` belongs to control owners only and is a human decision, so the agent identity can never hold it.
   - A dismissal needs a reason, a decided ticket can't be decided again, and every decision is audited.
4. **Policy search** returns approved tenant policy only, with deterministic abbreviation expansion. Both come from a development finding.

## Results (n small; synthetic labels)
| Measure | Result |
|---|---|
| Detection vs hand-written events | 30/30, 0 false alarms |
| Development (10 events) | task success 10/10; right policy cited 4/10, before the retrieval fix |
| **Held-out, once (12 events)** | **12/12 on every check**, including the right policy |
| Adversarial, once (4 events) | 3/3 completed runs passed; 1 run didn't finish (a hung cloud request), not counted |
| Usage | 96 of 120 calls, about 94k tokens (Langfuse-recovered where a run was stopped) |

## Consequences
- **Not re-measured live on development:** the retrieval fix was validated there by replaying the agent's own queries offline. Retrieval is deterministic, so the replay is exact; the held-out run then measured the fix on unseen events.
- **Demo not run yet:** the traced Foundry demo of the UC2 agents (calls routed to the registered agents) is still to do, with about 24 calls left in this phase's cap.
- **API and model hygiene:** request timeouts, per-event result writes and budget saving that survives crashes now apply to the shared model client and the UC2 runner.

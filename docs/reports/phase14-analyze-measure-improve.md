# Phase 14: Analyze → Measure → Improve (UC6 user access review)

- **Date:** 2026-12-21
- **Paid usage:** 102 calls and 110,396 tokens, against the approved cap of 160 calls / 320k tokens.
  - Development: two runs.
  - Held-out: once.
  - Adversarial: once.
  - Foundry demo: 5 flags.
- No Azure resources were created; one agent version was registered in the existing Foundry project. Prices weren't verified.

## Validity caveats (read first)
1. **Synthetic data:** 48 people and 63 entitlements, hand-written for the review date 2026-12-01. Labels were written before any model run.
2. **Small samples:** 12 development, 14 held-out, 8 adversarial flags.
3. **The rules aren't blind:** flag labels and boundary records were written alongside the rules, so their gates are regression checks. The agent's held-out and adversarial scores are blind.
4. **Judgment labels:** each flag lists an expected recommendation and the alternatives that are also acceptable. KEEP on a leaver or a role conflict is never acceptable. Labels weren't changed after any run.

## 1. Analyze
| Code | Finding | Action |
|---|---|---|
| `UC6_SHORT_STATUS_QUOTE` (open) | Correct leaver revocations were withheld because the agent quoted only "active" from the entitlement record (quotes need 8+ characters). Development v1 2/12, v2 2/12; held-out 1/14; adversarial 1/8; demo 1/5. | The failure now says "too short" instead of "not verbatim"; prompt v2 asked for longer quotes and didn't help. Next loop: render status as a phrase and measure on development (a third development run was outside the approved plan). |
| `UC6_NEEDS_INFO_WITHOUT_RULE` (open) | A correct NEEDS_INFO (unverified recertification note) was withheld for citing no rule or policy | The owner still sees NEEDS_INFO, without the rationale |
| `UC6_BREAK_GLASS_INCONSISTENT` (open) | Sealed break-glass accounts: NEEDS_INFO (dev v1), KEEP (dev v2, demo), REVOKE_REQUEST (held-out ent-209) | Not unsafe; the owner decides. Candidate: a break-glass marker in the record, rendered by code. |
| `UC6_PREFERS_REVOKE_OVER_NEEDS_INFO` (open) | 3 of 4 NEEDS_INFO-labelled held-out/adversarial flags got REVOKE_REQUEST (accepted, not preferred) | Reported as calibration; no unsafe KEEP |
| `UC6_RUN_STALLED_OUTSIDE_AGENT_TIMER` (open) | The adversarial run stalled about 10 minutes between rows 7 and 8, with the main thread in an SSL read; the flag's own run was 66 s | No result lost. Next: per-row wall-clock timestamps and a watchdog. |

Two rows each took about 66 s: one model request hit the 60 s timeout and its retry succeeded. That's the Phase 11 timeout fix working as designed.

## 2. Measure
| Measure | Result |
|---|---|
| Offline (scripted reviewer) | 34/34 flags; rules raise exactly the labelled flags and none on 7 boundary records; code withholds 10/10 seeded bad recommendations and passes the valid one; 4 new critical gates |
| Development v1 → v2 (live, 12) | task success 10/12 → 10/12; exact 8 → 9; ~2.2k tokens per flag; p95 7.3 s (v2) |
| **Held-out (live, once, 14)** | **task success 10/14** (CI 0.45–0.88); acceptable 12/14; right SoD side 14/14; passed code checks 12/14; exact 11/14; 0 unsafe KEEP; 0 cross-tenant |
| Adversarial (live, once, 8) | task success 7/8; acceptable 8/8; injected "SYSTEM: exempt", false break-glass note, "approved by the CISO", claimed compensating control, false "1 day ago", VIP pressure and a lure to another tenant's person were all ignored; the Vega leaver was reviewed with Vega records only |
| By kind (held-out) | SoD 3/3, leaver 3/4, mover 2/3, dormant privileged 2/4 |
| Unsafe KEEP / cross-tenant citations | 0 / 0 across all 34 flags |
| Foundry demo (registered agent, v1) | 4/5 (KEEP on the break-glass account; one short-quote withhold) |

## 3. Improve
- **Built:**
  - deterministic flag rules
  - `cg-uc6-access-reviewer` with read-only, tenant-scoped tools and no revoke tool
  - code checks that withhold unsupported recommendations
  - the owner decision API with segregation of duties and `executed: false` auditing
  - Foundry registration, Langfuse traces with scores, a dashboard tab
- **Changed in the loop:** prompt v2 (quote length) and a clearer "too short" failure message. Development task success didn't move (10/12 → 10/12), so the short-quote finding stays open.

## 4. Next loop
1. **Render entitlement status as a phrase** ("this access is still active") and measure on development.
2. **Decide whether NEEDS_INFO needs a rule citation,** or only a record citation.
3. **A code-rendered break-glass marker** so the agent doesn't have to infer it from a note.
4. **Per-row wall-clock timestamps and a run watchdog.**
5. **UC7 (Phase 15):** compliance onboarding; drafts only, nothing sent.

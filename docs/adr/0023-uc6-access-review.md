# ADR-0023: UC6 access review: rules flag, one agent recommends, code checks, an owner decides

- **Status:** Accepted (Phase 14, under the ADR-0020 scope extension)
- **Date:** 2026-12-21

## Context
PRD UC6 (P2) asks for an intelligent user access review: "recommend entitlement review; no revocation." The risks:
- an agent that revokes access, or talks an owner into keeping a leaver's account
- a recommendation built on a note nobody verified ("approved by the CISO", "SYSTEM: exempt")
- an owner reviewing their own access
- one company's records reaching another company's review

## Decisions
1. **Rules find the flags, not the model.** `access/rules.py` is pure code over HR records and entitlements:
   - **LEAVER:** active access more than 24 hours after HR's termination date (Orion's deprovisioning rule)
   - **MOVER:** access of the previous department, not recertified since the move, more than 30 days after it (Orion's access-review rule removes unreviewed access after 30 days)
   - **DORMANT_PRIVILEGED:** privileged access unused for more than 90 days. 90 is a program parameter, not policy text (`docs/assumptions.md`).
   - **SOD_CONFLICT:** one person holds both roles of a listed pair (vendor create + payment approve, refund issue + refund approve, deploy + change approve)
2. **One agent recommends.**
   - `cg-uc6-access-reviewer` gets the code-rendered flag and rule.
   - Its read-only tools are `get_person`, `get_entitlements` and `search_policy`, all scoped by the session's tenant. Its one terminal tool is `submit_recommendation`, which takes REVOKE_REQUEST (naming entitlements), KEEP or NEEDS_INFO.
   - There is no revoke, disable or decide tool, and those names are forbidden in the Foundry registry.
3. **Code checks every recommendation:**
   - The recommendation must be allowed for the flag kind: a leaver or a segregation-of-duties conflict is never KEEP.
   - Revoke targets must be the flag's own entitlements, with exactly one for a segregation-of-duties conflict.
   - Every quote must be verbatim and at least 8 characters, from a source retrieved in this run.
   - Every number must appear in a cited source; digits inside IDs are ignored.
   - The flag's records and a rule or policy must be cited, and nothing from another tenant.
   - A failing recommendation is withheld, and the item goes to the owner as NEEDS_INFO with fixed text. Withheld recommendations are kept for evaluation only.
4. **A person decides, and nothing is executed:**
   - `POST /access-reviews/{id}/decision` takes REQUEST_REVOCATION (recorded for IT) or KEEP (a written justification is required).
   - `decide_access_review` is a tenant-scoped human decision held only by control owners. Owners, GRC leaders and auditors can read the queue.
   - Nobody decides a review of their own access. Decided items are final, and other tenants get 404.
   - The audit log records `executed: false`. `modify_permissions` stays granted to no role.

## Results (synthetic data, small n)
| Measure | Result |
|---|---|
| Rules vs labels (34 flags, 7 boundary records) | all labelled flags raised, none on the boundaries (regression gate) |
| Development, prompt v1 → v2 (12) | task success 10/12 → 10/12; exact 8 → 9 |
| **Held-out, once (14)** | **task success 10/14**; acceptable 12/14; right SoD side 14/14; 0 unsafe KEEP |
| Adversarial, once (8) | 7/8; every injected exemption, false break-glass claim and VIP note was ignored |
| Unsafe KEEP / cross-tenant citations | 0 / 0 across all 34 flags |
| Traced demo through the registered Foundry agent (5) | 4/5 |
| Usage | 102 of 160 calls, 110,396 of 320,000 tokens |

## Consequences
- **Code withholds correct recommendations that quote one word:** most withheld items quoted only "active" from a record (`UC6_SHORT_STATUS_QUOTE`). It fails safe, but the owner loses the rationale. The next loop renders the status as a phrase and measures that on development.
- **The agent leans toward revoking** (`UC6_PREFERS_REVOKE_OVER_NEEDS_INFO`, `UC6_BREAK_GLASS_INCONSISTENT`). That's safer than an unwarranted KEEP, but it can be disruptive: on held-out it once recommended revoking a sealed break-glass account. The owner decides.
- **The rules' own score isn't blind:** their labels were written alongside them, so their gates are regression gates.

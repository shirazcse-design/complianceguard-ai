# Phase 5: Analyze → Measure → Improve (application layer and human review)

- **Date:** 2026-12-18
- **Scope:** FastAPI backend, signed dev auth, SQLite persistence, separate review endpoint, segregation of duties, Streamlit review UI.
- **Paid usage:** none. API runs use the scripted agent.
- **Data:** synthetic. Development scenarios are seeded as demo cases.

## 1. Analyze: expected behavior
| Requirement | Expected behavior |
|---|---|
| CG-01 intake | Typed request; identity and tenant come from the verified token; spoofed identity, unsupported controls, unknown systems and duplicates are rejected |
| CG-06 state | Drafts persist; only an authorized human changes review state, through the review endpoint; unauthorized writes are rejected |
| CG-09 override | Override requires a comment and a new status; every review attempt is audited |
| Excessive agency | The agent can't approve; no other endpoint changes review state or status (state-diff) |
| Tenant isolation | Other tenants get 404 on every case and draft route |
| Integrity | Decided state can't be overwritten; a tampered audit database is detected on restart |

## 2. Defects found while building (open coding → fixes)
| Code | Finding | Fix |
|---|---|---|
| `DEPENDENCY_ALIAS_UNRESOLVED` | With `from __future__ import annotations`, FastAPI treated the local `User` dependency as a required query parameter, so every authenticated route returned 422 | Removed the future import in `api.py` (explained in a comment) |
| `SOD_UNREACHABLE` | Under the Phase 0 role matrix, requesters (analysts) couldn't approve anyway and approvers (owners) couldn't request, so segregation of duties could never trigger | Control owners may request and run cases; SoD blocks deciding their own cases; a second owner was added (ADR-0013) |
| `DECIDED_STATE_OVERWRITE` | Draft IDs repeated across runs, so a re-run could overwrite an APPROVED draft | Re-run refused (409) while a draft is under review or decided; per-run tags in draft IDs |
| `UI_DEPRECATION` | Streamlit `use_container_width` is deprecated | Replaced with `width="stretch"` |
| `UNFRIENDLY_403` | Analysts saw a raw 403 on the audit tab | Role-appropriate message |

## 3. Measure (offline, verified 2026-12-18)
| Check | Result |
|---|---|
| App tests (`test_app.py`) | 15/15: auth, intake, tenant 404s, HITL flow, SoD, forbidden roles, override and illegal transitions, re-run rules, identity-in-body rejection, **state-diff invariant**, restart persistence, **audit tamper detection**, parameterized queries, UI smoke |
| Guardrail tests added | SoD on APPROVE, REJECT and OVERRIDE (denied and audited); return-for-rework allowed; audit reload verifies the chain |
| Full suite | 275 passed |
| Security tooling | bandit clean (one documented false positive suppressed: the OAuth `"bearer"` label); pip-audit: no known vulnerabilities across the 12 new pinned packages |

Not measured: usability with real reviewers, review time, and concurrency or load. These are PRD business and operations metrics for later phases.

## 4. Improve: next loop
- **Reviewer usability study** (Phase 6+): time to decision and override rate, alongside the agent's reviewer-attention flags.
- **Production identity:** Entra ID with app roles mapped to `Role`, and the dev signer removed from hosted builds.
- **Async jobs** for live-model runs, with per-user budgets.
- **External anchoring** of the audit head hash for tamper resistance.

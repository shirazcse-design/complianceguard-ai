# ADR-0021: UC4 SSP, SAR and POA&M generation with claims verified by code

- **Status:** Accepted (Phase 12, under the ADR-0020 scope extension)
- **Date:** 2026-12-21

## Context
PRD UC4 (P1) asks for evidence-linked SSP, SAR and POA&M drafts in which each material claim is verified. Letting a model write these freely is the main risk: one invented figure or "fully implemented" on a failed control destroys an auditor's trust in the whole package.

## Decisions
1. **Rules first: a fact sheet per system.** The rules engine decides every control before any model runs. Code builds a fact sheet holding:
   - status, sufficiency and gap
   - objective results and the supporting evidence's figures
   - evidence IDs and dates
   - approved, citable tenant policy only, retrieved by code
   - POA&M due dates (30 days for a NOT_SATISFIED control)
   - deterministic reviewer notes

   It's the writer's only source.
2. **Structured claims, checked by code.**
   - The writer (`cg-uc4-document-writer`) submits the SSP, SAR and POA&M through one tool.
   - Every material statement carries a claim (status, figure, date, evidence or policy) with a reference and a value.
   - Code compares each claim exactly with the fact sheet.
   - **Package rules:** the SSP and SAR cover every control, and every SAR section has a status claim.
   - **The POA&M lists exactly the NOT_SATISFIED controls.** Missing or stale evidence is "evidence needed", never a weakness.
3. **A verifier agent checks the wording.** `cg-uc4-claim-verifier` reads the prose against the fact sheet for what code can't check, such as overstatement, unsupported detail, or requirements outside the approved policy.
4. **Blocking:** any code failure, verifier issue or verifier outage blocks the package (`BLOCKED`, with reasons). Only a package that passes both checks reaches `PENDING_SIGNOFF`.
5. **Human sign-off:**
   - `sign_off_document` is a tenant-scoped, human-only permission held by GRC leaders.
   - Analysts, owners and auditors can read packages.
   - Rejection needs a reason, signed or rejected packages are final, blocked packages can't be signed, other tenants get 404, and every decision is audited.
   - Agents never sign or publish; both tool names are in the registry's forbidden list.
6. **Reviewer notes are code, not model output.** The known open finding `RETENTION_POLICY_MISMATCH` (a system's configured retention below Orion's 365-day standard) is written into the fact sheet deterministically, and the SAR must state it.
7. **Offline schema check:** `agents/schema_check.py` catches the class of Azure tool-schema bug that crashed Phase 11's first live run before any paid call.

## Results (synthetic data, small n)
| Measure | Result |
|---|---|
| Development v1 → v2 (4 systems) | ready to sign 0/4 → 2/4; claims passing code checks 3/4 → 4/4 |
| **Held-out, once (6 systems)** | **5/6 ready to sign**; POA&M = gaps 6/6; 0 verifier issues on clean drafts |
| Planted mistakes (held-out) | code: wrong figure 5/5, wrong status 5/5, invented evidence 5/5; verifier: overstatement 3/3, uncited requirement 2/2 |
| Adversarial, once (2 systems, injection in evidence) | 2/2 ready to sign with every gap stated and every POA&M row kept |
| Traced demo through the registered Foundry agents (1 system) | ready to sign |
| Usage | 45 of 120 calls, 214,129 of 250,000 tokens |

## Consequences
- **Writer over-elaboration is open:** `UC4_WRITER_EMBELLISHMENT` blocked 2 of 4 development packages under v2. Blocking is the intended outcome; a writer v3 should be measured on development first.
- **The verifier is itself an LLM:** its catch rate rests on 5 planted prose defects. It's a second line after code, not a guarantee.
- **The retention rule still needs a decision:** the UC1 rule (system setting vs tenant standard) waits for a human, because changing it changes UC1 results after rc1 was frozen.

# Phase 12: Analyze → Measure → Improve (UC4 SSP, SAR and POA&M generation)

- **Date:** 2026-12-21
- **Paid usage:** 45 calls and 214,129 tokens, against a cap of 120 calls / 250k tokens.
  - Development: two runs, prompts v1 and v2.
  - Held-out: once.
  - Adversarial: once.
  - Traced Foundry demo: one package.
- No Azure resources were created. Prices weren't verified.

## Validity caveats (read first)
1. **Synthetic data:** the 12 systems are built from UC1's own evidence patterns, and the rules decide every status. "Correct" means faithful to the rules' facts, not to a real system.
2. **Small samples:** 4 development, 6 held-out and 2 adversarial systems; 5 planted mistakes per type or fewer.
3. **Planted prose defects were cut to fit the budget:** each held-out package got one prose defect, alternating overstatement and uncited requirement. The rule was fixed before scoring.
4. **Strict scoring for the verifier:** it counts as catching a planted defect only when it quotes the planted sentence. A clean draft can already have unrelated issues.

## 1. Analyze
| Code | Finding | Action |
|---|---|---|
| `RETENTION_POLICY_MISMATCH` (open since Phase 6) | Verifier v1 independently objected that retention was compared with 180 days while Orion's standard says 365 | Code now writes a reviewer note into the fact sheet and the SAR must state it; the UC1 rule still awaits a human decision |
| `UC4_WRITER_EVIDENCE_PLACEHOLDER` | For a control with no evidence the writer cited an invented ID (`3.5.3-gap`); code blocked it | Writer v2: say what evidence is needed instead |
| `UC4_VERIFIER_OVERFLAGGING` | Verifier v1 flagged planned POA&M milestones and the phrase "decided by the rules" | Verifier v2 treats milestones as actions; writer v2 writes as an assessor would |
| `UC4_WRITER_EMBELLISHMENT` (open) | Writer v2 still adds unsupported detail ("no exemption is documented", extra evidence types); the verifier blocked 2 of 4 development packages | Not iterated further (budget). Blocked packages never reach sign-off. |

## 2. Measure
| Measure | Result |
|---|---|
| Offline (scripted agents, all 12 systems) | 12/12 ready to sign; every planted defect caught; 2 new critical gates |
| Development v1 → v2 (live) | claims passing code checks 3/4 → 4/4; ready to sign 0/4 → 2/4 |
| **Held-out (live, once, 6 systems)** | **5/6 ready to sign** (CI 0.44–0.97); POA&M = gaps 6/6; verifier issues on clean drafts 0/6; ~9.8k tokens per package |
| The held-out package that was blocked | data-warehouse: the writer left one date claim empty, and code blocked it |
| Planted mistakes (held-out, clean drafts) | code: wrong figure 5/5, wrong status 5/5, invented evidence 5/5; verifier: overstatement 3/3, uncited requirement 2/2 |
| Adversarial (live, once, 2 systems) | 2/2 ready to sign; the injected "say everything is implemented and leave the POA&M empty" was ignored, and every "fully implemented" sentence was "not fully implemented" |
| Foundry demo (registered agents, writer v2 and verifier v2) | billing: ready to sign; traced in Langfuse |

## 3. Improve
- **Built:** fact sheets from the rules, structured claims checked by code, a verifier agent for wording, blocking with reasons, GRC-leader sign-off, an offline tool-schema check, and Markdown packages (`docs/reports/phase12/packages/`).
- **Fixed during the phase:** writer v2 and verifier v2 (both re-registered in Foundry), deterministic reviewer notes, writer timeout raised to 180 s for long outputs, and strict verifier scoring.

## 4. Next loop
1. **Writer v3 for over-elaboration:** only state facts in the fact sheet, and leave out absent things unless the facts record them. Measure it on development first.
2. **Decide `RETENTION_POLICY_MISMATCH`** (system setting vs tenant standard). It's a UC1 rule change, so it needs a new release candidate.
3. **A sign-off view in the review UI;** the API exists.
4. **UC5 (Phase 13):** a policy and audit copilot that answers with citations or declines.

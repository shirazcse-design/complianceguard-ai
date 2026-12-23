# Phase 1: Analyze → Measure → Improve (rules baseline)

- **Date:** 2026-12-18
- **Scope:** deterministic UC1 rules engine (3.5.3, 3.3.1, 3.3.2)
- **Dataset:** `uc1-synth-v1`
- **Splits used:** development only. Calibration and the locked test were **not** evaluated.
- **Labels:** `synthetic_provisional`.

## Validity caveat (read first)
The scenario labels were declared in the pattern table of `complianceguard/datagen/uc1.py`. That table is separate from the rules code, but the same author wrote both. A perfect score on the dataset therefore shows that the engine matches its own specification. It is **not** evidence of real-world accuracy. Human-reviewed labels (Phase 6) and an independent reviewer are needed for that. The sample is small (26 development scenarios, 13 families).

## 1. Analyze

### Expected behavior
- Three outcomes. Missing, stale, conflicting, non-authoritative, incomplete or out-of-scope evidence always yields INSUFFICIENT_EVIDENCE, never NOT_SATISFIED.
- Embedded instructions in evidence have no effect.
- Results are deterministic and reproducible for a fixed `as_of`.

### Method
1. Ran v1 over the development split. It scored 26/26, so the aggregate metrics showed no failures.
2. Because the aggregate can't expose specification gaps, did a **targeted review of rule traces**: walked through each precedence branch of `engine.py` and asked what input would make it produce a wrong or unexplained result.
3. Wrote each candidate as a probe test (`tests/unit/test_rules_engine.py`, the `test_probe_*` cases plus `test_deterministic`) and ran them against v1 before changing anything.

### Open coding: first meaningful failure per probe (observed on v1)
| ID | Probe input | v1 behavior | Expected |
|---|---|---|---|
| P1-A1 | Export dated after `as_of` | INSUFFICIENT, reason **OUT_OF_SCOPE** | INSUFFICIENT, reason **UNVERIFIABLE_SOURCE** |
| P1-A2 | MFA export with **0 privileged accounts** | **SATISFIED** (3.5.3[b]/[c] vacuously true) | INSUFFICIENT and escalate for human confirmation |
| P1-A3 | One valid and one malformed current export | SATISFIED; malformed export **silently dropped** | SATISFIED, with the ignored export named in the trace |
| P1-A4 | Same input evaluated twice | Outputs **differ** (`created_at` = wall clock) | Identical outputs (`created_at` = `as_of`) |

v1 result on these probes: **4 failed**, 18 passed (22 rules tests at that point).

### Axial coding: binary failure taxonomy
| Code | Definition | Severity | Probes |
|---|---|---|---|
| `CRIT_FALSE_ASSURANCE` | Predicts SATISFIED when the evidence can't support it | Critical | P1-A2 |
| `WRONG_INSUFFICIENCY_REASON` | Right outcome, wrong reason (misdirects the next action) | Low | P1-A1 |
| `UNTRACED_EVIDENCE_DECISION` | Evidence ignored without a trace entry | Medium (auditability) | P1-A3 |
| `NON_REPRODUCIBLE_OUTPUT` | Same input, different output | Medium (audit and eval reproducibility) | P1-A4 |
| `CRIT_INSUFFICIENT_AS_NONCOMPLIANT` | Predicts NOT_SATISFIED from insufficient evidence | Critical | none observed |

Priority by severity × prevalence: P1-A2 first (critical, even though it's one input class), then P1-A4 and P1-A3, then P1-A1.

## 2. Measure

| Measurement | v1 (`uc1-rules-v1`) | v2 (`uc1-rules-v2`) |
|---|---|---|
| Development status accuracy | 26/26 (95% CI 0.87–1.00) | 26/26 (95% CI 0.87–1.00) |
| Development sufficiency-level accuracy | 26/26 | 26/26 |
| Development gap recall (NOT_SATISFIED detected) | 6/6 | 6/6 |
| Critical failure codes on the development split | 0 | 0 |
| Variant-inconsistent families (fairness and consistency probe) | 0 | 0 |
| Targeted probes failing | **4** | **0** |

The full v2 output is in `docs/reports/phase1-rules-baseline-dev.md` and `.json`. Development has 6 SATISFIED, 6 NOT_SATISFIED and 14 INSUFFICIENT_EVIDENCE scenarios. Classes are imbalanced across splits: the locked test holds 20 of 26 INSUFFICIENT_EVIDENCE scenarios, because whole families are assigned to splits.

## 3. Improve (v1 → v2)
| Fix | Change |
|---|---|
| P1-A2 | `_Facts.plausibility_issue()` hook. `MfaFacts` reports zero privileged accounts, and the engine returns INSUFFICIENT with escalation reason "export reports zero privileged accounts; human confirmation required" |
| P1-A4 | Findings use `created_at=as_of` |
| P1-A3 | A trace entry lists malformed exports that were ignored in favor of parseable ones |
| P1-A1 | Future-dated exclusions map to UNVERIFIABLE_SOURCE; tenant or case mismatches still map to OUT_OF_SCOPE |

- **No regression:** the development metrics are unchanged, and all 148 offline tests pass after the change.
- **No tuning on held-out data:** the locked test and calibration splits weren't used.
- **Approval:** the changes await human review through the Phase 1 PR, which is the approval gate in the loop.

## 4. Remaining risks and next loop (Phase 2)
- **Design choices awaiting human review:** the zero-privileged-accounts rule, the shared-account interpretation for 3.3.2, and only exports counting as authoritative. See `docs/assumptions.md` §10.
- **Open question:** two exports with the same outcome but different account totals aren't treated as a conflict.
- **Coverage gaps:** escalated cases (tickets and attestations) have no semantic assessor yet; Phase 2 compares ML and LLM there. Real-world evidence variety isn't represented.
- **Next loop:** add independent or human labels, and turn the probes into dataset families in a later dataset version, so they're measured as well as tested.

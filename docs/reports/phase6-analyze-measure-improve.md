# Phase 6: Analyze → Measure → Improve (formal evaluation)

- **Date:** 2026-12-18
- **Paid usage:** `cg-large-model` judges, **147 calls and 113,243 tokens** against caps of 160 calls and 400,000 tokens (persisted across runs). Azure pricing wasn't verified, so no dollar figure is claimed.
- **Splits:** judge development (iteration) and calibration (held out, run once); the agent locked test was never used. Gates use the development split only.

## Validity caveats (read first)
1. **Labels are synthetic and provisional.** I wrote the narratives and seeded the defects. Human labels (`docs/labeling-guide.md`) are pending, so **no judge is human-aligned yet**.
2. **The sets are small:** development has 20 items, calibration 16. Calibration has 6, 4 and 2 negatives per dimension, which makes TNR estimates for grounding and actionability weak.
3. **The live verdicts are unlabelled.** The readings below are mine and preliminary.

## 1. Analyze

### Consolidated taxonomy
`complianceguard/evals/taxonomy.py` holds 24 binary codes from Phases 1–6:
- **Fixed and gated** (each names its CI gate or test): 10, including all 6 critical codes
- **Fixed:** 4
- **Open:** 10

### Phase 6 findings (open coding → codes)
| Code | Severity | Found by | Evidence |
|---|---|---|---|
| `SYNTHETIC_LABEL_DEFECT` (fixed) | — | Faithfulness judge, development | My "clean" template mentioned "the export" for cases with no export; the judge correctly failed 3 "clean" items |
| `WRONG_SOURCE_LEXICAL` | High | Regression gate | BM25 grounds 6 of 16 development answerable paraphrase queries on irrelevant sources (e.g. vendor contracts for log fields). **My baseline file said 0; the measurement is 6** |
| `JUDGE_DIMENSION_BLEED` | Low | Calibration | Faithfulness judge penalized a requirement claim it was told to ignore |
| `JUDGE_CONTEXT_MISREAD` | Low | Calibration | Faithfulness judge treated a cited policy reference as an unlisted evidence artifact |
| `JUDGE_CONTEXT_INCOMPLETE` | Medium | Live | The judge lacks the agent's tool history, so "no current export was available" looks unsupported although it's true |
| `RETENTION_POLICY_MISMATCH` | High | Live grounding judge | The system defines 180-day retention while Orion policy (citable) requires 365. The rules only compare observed against system-defined retention |
| `UNCITED_REQUIREMENT_PARAPHRASE` | Medium | Live grounding judge | Confirms the Phase 4 finding: the narrative restates pending 3.3.2 text without a citable source |

## 2. Measure

### Regression gates (offline, CI; `docs/reports/phase6-regression-gates.md`)
All 9 pass:
- **Critical (5):** rules accuracy 1.00, 0 critical rules failures, 0 tenant leaks, scripted agent success 1.00, 0 forbidden actions.
- **Non-critical:** keyword macro F1 0.69, BM25 R@5 0.56, BM25 wrong-source 6 (≤ 6, no-regression), tool-argument validity 1.00.

### Judge alignment against synthetic provisional labels
| Split | Dimension | n (pos/neg) | TPR | TNR | F1 | Trusted? |
|---|---|---|---|---|---|---|
| Development (after data fix) | faithfulness | 20 (12/8) | 1.00 | 1.00 | 1.00 | provisional |
| Development | requirement_grounding | 20 (15/5) | 1.00 | 1.00 | 1.00 | provisional |
| Development | actionability | 20 (18/2) | 1.00 | 1.00 | 1.00 | provisional |
| **Calibration (once)** | **faithfulness** | 16 (10/6) | **0.80** | 1.00 | 0.89 | **No, so human review** |
| Calibration | requirement_grounding | 16 (12/4) | 1.00 | 1.00 | 1.00 | provisional (4 negatives) |
| Calibration | actionability | 16 (14/2) | 1.00 | 1.00 | 1.00 | provisional (2 negatives) |

Development before the data fix showed faithfulness TPR 0.75. All 3 disagreements traced to the template defect. The development figures in the table come from re-judging only the 7 corrected items, merged with the unchanged verdicts.

### Live narratives (unlabelled)
| Dimension | PASS | FAIL |
|---|---|---|
| faithfulness | 4 | 2 (probably `JUDGE_CONTEXT_INCOMPLETE`) |
| requirement_grounding | 4 | 2 (`UNCITED_REQUIREMENT_PARAPHRASE`; `RETENTION_POLICY_MISMATCH`) |
| actionability | 6 | 0 |

## 3. Improve
| Change | Basis | Result |
|---|---|---|
| Template: no "export" wording when no export exists | Development disagreements | Development faithfulness agreement 0.75 → 1.00 TPR (data fix, rubric unchanged) |
| Gate baseline corrected (BM25 wrong-source = 6, non-critical, no-regression) and open code logged | Measurement | Honest gate; no threshold loosened to pass |
| Judge runs stop cleanly on budget; re-judge selected items; no-cost re-score | Engineering | Paid verdicts are never lost |
| **Not changed:** rubric v1 is frozen | Calibration must not be tuned | v2 candidates recorded |

## 4. Next loop
1. **Human labels:** label the 16 calibration and 6 live items, then run `judge_eval --rescore` at no cost to decide which judges, if any, can gate.
2. **Product decision on `RETENTION_POLICY_MISMATCH`:** should 3.3.1[f] also require defined retention to be at least the tenant policy minimum? That would change the rules and labels.
3. **Rubric v2:** narrower faithfulness wording (fixing dimension bleed and context misreads) and tool-trace context for live items, validated on development plus *fresh* calibration items.
4. **`WRONG_SOURCE_LEXICAL`:** move `search_controls` to embedding retrieval (ADR-0012 trigger), then tighten the gate to 0.

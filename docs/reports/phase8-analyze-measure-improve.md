# Phase 8: Analyze → Measure → Improve (UC3 limited: Rev. 2 → Rev. 3 mapping)

- **Date:** 2026-12-18
- **Paid usage:** 1 embedding request (2,019 tokens; cap 1 request and 30k tokens); 25 `cg-large-model` calls (10,186 tokens; cap 60 calls and 150k tokens). Prices weren't verified.
- **Network, no cost:** downloaded NIST SP 800-171r3, SP 800-171Ar3 and the official Rev. 2 → Rev. 3 change analysis. SHA-256 hashes are in the manifest, and the artifacts are git-ignored.

## Validity caveats (read first)
1. **Gold labels are NIST's own** (staged, awaiting your confirmation). That removes the author-labelling circularity of earlier phases, but n is small: 20 Rev. 2 requirements, and only 2 examples each of minor and no-significant change.
2. **All methods were fixed before scoring.** Similarity bands were set a priori, and the prompts use NIST's definitions. There's no tuning split, and nothing was changed after scoring.
3. **The overlap categories** (full, partial, none) are a conservative derivation from NIST's categories.

## 1. Analyze

### Source verification and cross-checks
| Check | Result |
|---|---|
| Spreadsheet Rev. 2 text vs Phase 1 extracts from the Rev. 2 PDF (3.3.1, 3.3.2, 3.5.3) | **Match.** This also resolves the Phase 1 discrepancy over the comma in 3.3.2, in favour of the Rev. 2 PDF |
| Spreadsheet Rev. 3 text vs the final Rev. 3 PDF (03.03.01, 03.03.02, 03.05.03) | **Found verbatim** (PDF pages 31, 32, 44) |
| Rev. 3 PDF withdrawn notes | Present, so using them in the rules is realistic, not leakage |

### Findings (open coding → codes)
| Code | Finding |
|---|---|
| `NIST_LABEL_INCONSISTENCY` (open, human) | 3.5.2 is labelled minor, but its summary wording matches NIST's definition of a significant change; all three methods said significant |
| `SOURCE_VERSION_REFERENCE` (open, human) | The spreadsheet's "new requirement" definition refers to *FPD* Rev. 3 although it's published with the final Rev. 3. 03.05.07's summary lists itself among the withdrawn requirements it absorbed (likely a typo for 03.05.08) |
| `QUOTE_CHECK_OVERCAUTIOUS` (low) | The verbatim-quote check routed 2 correct LLM predictions to review (withdrawn items quoted with slightly different wording) |
| `MAPPING_MISCLASSIFICATION` (open) | The LLM called 3.3.7 (Time Stamps) minor where NIST says significant. Rules and embeddings confuse minor and no-significant change at the band edges |

## 2. Measure
`docs/reports/phase8-mapping.md` and `.json`; the LLM predictions are stored in `phase8-mapping-llm.json`, so re-scoring makes no calls.

| Method | Change category (95% CI) | Continuing (S/M/N) | Macro F1 | Overlap | Routed to review |
|---|---|---|---|---|---|
| Rules (TF-IDF bands, published notes) | 15/20 (0.53–0.89) | 10/15 | 0.47 | 18/20 | 0 |
| Embeddings (cosine bands, published notes) | 17/20 (0.64–0.95) | 12/15 | 0.65 | 19/20 | 0 |
| **LLM** (`cg-large-model`, NIST definitions, verbatim quotes) | **18/20 (0.70–0.97)** | **13/15** | **0.85** | **20/20** | 2 |

**Withdrawn targets** (Rev. 2 text only, note hidden):
- **Stated targets:** lexical, embedding and LLM each scored **3/3** on 3.3.9 → 03.03.08, 3.5.9 → 03.05.07 and 3.5.10 → 03.05.07.
- **No stated target** (3.5.6, 3.5.8): the LLM answered **NONE** for both, which is consistent with NIST.

## 3. Improve
| Change | Basis |
|---|---|
| Critical gate `uc3.withdrawn_detected`, plus non-critical `uc3.rules_change_accuracy` (≥ 0.70; baseline 0.75) | Keep the deterministic withdrawn rule and the bands from regressing |
| 3.5.2 flagged in the staged data (gold unchanged) | Possible NIST inconsistency, for human review |
| xlsx media type supported in the source manifest | Accurate provenance metadata (I had first mislabelled it as PDF; corrected) |

## 4. Next loop
1. **Confirm the 21 staged rows** and decide on 3.5.2 and the FPD reference. Then re-score at no cost.
2. **Relax the quote check** to tolerate punctuation and the "Withdrawn:" prefix. Measure whether review routing falls without letting fabricated quotes through.
3. **Expose mapping through `search_controls`/UI as a pending-verification view,** with a citation to both revisions.

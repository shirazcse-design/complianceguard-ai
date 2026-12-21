# Phase 10: Analyze → Measure → Improve (continuous-improvement loop)

- **Date:** 2026-12-20
- **Paid usage:** judge v2 sandbox, 224 calls and 214,598 tokens. The approved cap was 220 calls / 320k, extended by 10 calls with approval. No agent runs, no locked-test agent runs, no Azure resources. Prices weren't verified.
- **Free network:** Langfuse reads for mining; Foundry registry checks (all 8 agents unchanged).

## Validity caveats (read first)
1. **Synthetic reviewer feedback:** the review-store signals come from a fixed script played through the real review app (`review-feedback-synth-v1`). They exercise the mining step; they aren't real reviewer opinions.
2. **Synthetic labels only:** judge alignment numbers use synthetic labels. Human labels (22 items) haven't been collected yet, so the judge is still **not trusted** to gate a release.
3. **Not fully independent:** judge v2's context fixes were informed by the rc1 locked judge review (Phase 9), so its re-grade of rc1's narratives isn't independent. The rubric was iterated on development only and calibrated once.
4. **Reviewer:** I did the manual verdict reviews myself, which is not an independent label.

## 1. Analyze
### Mining (`docs/reports/phase10/mining.md`)
30 signals: 1 from Langfuse, 3 from the review store, 26 from reports.

| Cluster | Count | Proposal |
|---|---|---|
| JUDGE_CONTEXT_INCOMPLETE / RUBRIC_POLICY_FACTS / JUDGE_CONTEXT_TENANT_LEAK | 18 / 6 / 2 | IMP-0001 |
| WRITER_OUT_OF_CONTRACT_ACTION (Langfuse **and** review store agree) | 2 | IMP-0002 |
| RETENTION_POLICY_MISMATCH, UNFAITHFUL_NARRATIVE (synthetic reviewer) | 1 each | human triage |

**Finding in the miner itself (`MINING_POST_FAULT_FALSE_POSITIVE`):** the first run counted a correctly refused drafting attempt, after an injected test fault, as a defect. Fixed, and covered by a test.

### Judge v2 development stage
| Code | Finding | Action |
|---|---|---|
| `JUDGE_DIMENSION_BLEED` (recurred) | v2's faithfulness judge failed 2 fabricated-requirement items, a defect that belongs to grounding (dev TPR 0.83) | Faithfulness rubric v2 now puts regulatory claims explicitly out of scope; re-ran development for faithfulness only, keeping the unchanged dimensions' verdicts (TPR 0.92) |

### rc1 locked re-grade (`docs/reports/phase10/judge-v2-locked-review.json`)
3 non-pass verdicts, down from 17:

| Narrative | Dimension | Assessment |
|---|---|---|
| `sc-mfa-missing-v2` | faithfulness | Judge error (it also failed under v1): the tool history supports the statement |
| `sc-audit-missing-v1` | faithfulness | Judge error, new: the rule is applied inconsistently (`JUDGE_RULE_INCONSISTENT`) |
| `sc-trace-no-user-id-v1` | grounding | Plausible true positive, new: echoes the pending NIST 3.3.2 wording without a citable source (`UNCITED_REQUIREMENT_PARAPHRASE`) |

## 2. Measure (`docs/reports/phase10/before-after.md`)
| IMP-0001 criterion | Before (v1) | After (v2) | Met |
|---|---|---|---|
| Development min TPR ≥ 0.90 | 1.00 | 0.92 | yes |
| Development min TNR ≥ 0.90 | 1.00 | 1.00 | yes |
| Calibration faithfulness TPR ≥ 0.80 | 0.80 | 1.00 | yes |
| Calibration min TNR ≥ 0.90 | 1.00 | 1.00 | yes |
| Reviewed rc1 false fails resolved ≥ 0.80 | 0/17 | 16/17 | yes |
| New fails ≤ 1 | 0 | 2 | **no** |
| Invalid outputs = 0 | 0 | 0 | yes |

rc1 locked pass rates:

| Dimension | v1 | v2 |
|---|---|---|
| Faithfulness | 10/26 | 24/26 |
| Grounding | 25/26 | 25/26 |
| Actionability | 26/26 | 26/26 |

## 3. Improve
| Change | Basis |
|---|---|
| Improvement loop: mining, proposals, approval log only humans can act on, sandbox, apply/rollback (ADR-0019) | PRD P10 |
| Judge context v2 and rubrics v2, measured, **not yet applied** | 3 open judge codes |
| Writer prompt v2, proposed, sandbox deferred | `WRITER_OUT_OF_CONTRACT_ACTION` |
| Blind labelling page | Path to a trusted judge |
| Miner ignores rejections after injected faults | `MINING_POST_FAULT_FALSE_POSITIVE` |

## 4. Next loop
1. **Label the 22 items**, then measure judge v2 against those human labels (free).
2. **Decide on IMP-0001:** approve and apply, or reject. Then re-register the judge agents in Foundry and wire release judging to use the active judge, with trust computed from the human labels.
3. **Freeze rc2 and run its single locked test plus judges** (paid, needs approval) to settle UC1 v1.0.
4. **IMP-0002's sandbox,** when the multi-agent config matters.

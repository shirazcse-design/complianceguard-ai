# Phase 3: Analyze → Measure → Improve (RAG and grounding)

- **Date:** 2026-12-18
- **Splits used:** development (selection and analysis) and calibration (held out). The locked test was **not** used.
- **Paid usage:** one approved, capped embedding build: **2 requests, 5,655 tokens** (cap: 2 requests and 50,000 tokens), 138 vectors × 1,536 dimensions, cached in `data/private/embeddings/` (git-ignored). Azure pricing for this deployment wasn't verified, so no dollar figure is claimed beyond the approved estimate of under $0.01.

## Validity caveats (read first)
1. **Labels:** queries and gold sections were written by the corpus author (`synthetic_provisional`). Development has 16 answerable and 6 unanswerable queries. Calibration has 12 answerable and only 2 negatives, both cross-tenant, so its abstention numbers are weak evidence.
2. **Second look at calibration:** the selection rule changed after I'd seen offline-only results, calibration included. Recall was replaced by F1(recall, context precision) because window chunks game recall. Gate v2 was designed from development errors, but its calibration numbers are also a second look.
3. **Latency excludes the query embedding call,** because vectors were cached.

## 1. Analyze

### Expected behavior
- Retrieve the right section for keyword-style and paraphrased questions.
- Never return another tenant's text.
- Ingest approved sources only.
- Cite only citable sources: VERIFIED framework text or APPROVED tenant policies.
- Abstain when there's no source.

### Failure codes found (development only)
| Code | Evidence | Severity |
|---|---|---|
| `LEXICAL_GAP` | Section + BM25 finds 0.12 of paraphrased queries' gold sections (keyword-style: 1.00) | High (retrieval) |
| `RECALL_GAMING_BY_CHUNK_SIZE` | window-160 ≈ whole documents: R@5 1.00 with context precision 0.06 and about 460 context words | Medium (measurement validity) |
| `HYBRID_NOISE` | RRF hybrid R@5 0.62 vs embedding alone 1.00 (section chunks) | Medium |
| `CITATION_SUBSTITUTION` | 2 of 4 framework-gold queries were "grounded" on Orion policy text while the real NIST source was pending verification | **Critical** (an unsupported conclusion looks supported) |
| Cross-tenant leaks | 0 in every configuration, by construction (filtered before scoring) | Gate passed |
| Unapproved draft ingested | 0: the draft was rejected at ingestion; tampered content is rejected by hash (tested) | Gate passed |

## 2. Measure
Full grid: `docs/reports/phase3-rag-benchmark.md` and `.json`.

| Development (22 queries) | R@5 | MRR | CtxP@5 | R@5 paraphrase | Words@5 | Abstain correct |
|---|---|---|---|---|---|---|
| section + BM25 (baseline) | 0.56 | 0.53 | 0.14 | 0.12 | 139 | 20/22 |
| **section + embedding (selected)** | **1.00** | **0.96** | **0.25** | **1.00** | 135 | 20/22 |
| section + hybrid RRF | 0.62 | 0.61 | 0.15 | 0.25 | 140 | 17/22 |
| window-160 + BM25 | 1.00 | 0.80 | 0.06 | 1.00 | 462 | 17/22 |

| Calibration (14 queries) | R@5 | MRR | R@5 paraphrase | Abstain correct (2 negatives) | Leaks |
|---|---|---|---|---|---|
| section + BM25 | 0.67 | 0.60 | 0.33 | 10/14 | 0 |
| **section + embedding** | **0.92** | **0.81** | **0.83** | 12/14 | 0 |

## 3. Improve
| Change | Selected on | Before | After |
|---|---|---|---|
| Selection rule: F1(Recall@5, context precision@5) instead of Recall@5 | Development observation | Picked window-160 (document stuffing) | Picks section + embedding |
| **Gate v2:** cite only citable chunks ranked above every pending chunk; otherwise abstain and report pending | Development errors | Dev wrong-source citations 2; calibration 4 | Dev **0**; calibration **0** |

**Gate v2 tradeoff on calibration:** citations on a gold section dropped from 6 to 4. Two answers v1 grounded correctly are now withheld, because a pending chunk ranked above the gold policy chunk, and the "withheld: pending verification" count rose from 2 to 8. That's deliberate: a withheld answer is recoverable, while a wrongly supported one is a critical failure. The cost disappears once the NIST extracts are verified and become citable. Wrong-source citations persist in the *non-selected* window configurations (22 across the development grid), because their windows mix sections.

## 4. Next loop
- **Confirm and promote the 15 NIST extracts.** This turns the "withheld: pending" answers into citable ones. Then re-measure grounding.
- **Add negatives to the calibration and test queries,** and get independent or human query labels.
- **Hybrid and reranking:** try score-normalized fusion or an LLM or cross-encoder reranker (paid; needs approval) before writing the hybrid off.
- **Phase 4** wires retrieval and the gate into the MCP tools `search_controls` and `get_control_requirements`, and measures the live query-embedding latency.

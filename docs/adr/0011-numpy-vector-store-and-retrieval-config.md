# ADR-0011: NumPy in-memory vector store; section chunks with embedding retrieval

- **Status:** Accepted (Phase 3). Refines ADR-0006 and doesn't supersede it.
- **Date:** 2026-12-18

## Context
ADR-0006 chose a local vector baseline and left the library to a Phase 3 benchmark. The repo owner chose NumPy in memory over Chroma and FAISS. Phase 3 then benchmarked chunking (section-aware and word windows of 40, 80 and 160) against retrievers (BM25, TF-IDF, embeddings from `cg-embedding-model`, and BM25 + embedding fused by reciprocal rank fusion, RRF). The corpus is 12 documents and 46 section chunks.

## Options
| Option | Pros | Cons |
|---|---|---|
| **NumPy exact cosine search** | No new dependencies; deterministic; filters run in our code before scoring; trivial to test | Linear scan; we own persistence (a git-ignored `.npz` cache) |
| Chroma | Embedded vector DB with metadata filters | Heavy dependency tree (onnxruntime and more); filtering semantics live inside the library |
| FAISS | Fast approximate search | Compiled dependency; no metadata filtering; pointless at this scale |

## Decision
- **Store:** NumPy exact search behind a common retriever interface.
- **Retrieval configuration:** section-aware chunks with embedding retrieval at top-k = 5.
- **Grounding gate v2:** no citation substitution.
- **Tenant filtering** happens before any scoring.

## Rationale (measured; synthetic labels, small n)
- **Development** (16 answerable queries): section + embedding scores Recall@5 1.00, MRR 0.96, and 1.00 recall on paraphrased queries, against BM25's 0.12.
- **Calibration** (12 answerable): Recall@5 0.92 vs BM25's 0.67; paraphrased-query recall 0.83 vs 0.33.
- **Hybrid underperformed:** the BM25 + embedding fusion scored *below* embedding alone (development R@5 0.62). BM25's lexical noise demoted correct dense hits.
- **Window chunks game recall:** they inflate recall by covering whole documents (window-160 scores R@5 1.00 at about 460 context words). Selection therefore uses the harmonic mean of Recall@5 and section-level context precision.

## Tradeoffs
- Every live query needs one embedding call. The benchmark's latency (under 1 ms) **excludes** that call, because vectors were cached.
- Exact search won't scale past roughly 10⁵ chunks.
- Each corpus change needs a capped re-embedding run.

## Reconsider when
- The corpus exceeds about 10⁴ chunks, or multiple processes need a shared index.
- The cloud deployment needs managed security filtering. Revisit Azure AI Search then (ADR-0006).
- A reranker or larger, human-labelled query set shows that a hybrid beats dense retrieval alone.

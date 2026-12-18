# RAG retrieval benchmark (Phase 3)

- Corpus: 12 approved or staged documents; rejected at ingestion: {'orion-ia-standard-draft': 'policy not approved'}.
- Queries: 22 development, 14 calibration (labels `synthetic_provisional`). The locked test was not used.
- Embedding retrievers: run from local cache.
- Selected on development: **section + embedding**.

## Development grid

| Chunking | Retriever | Chunks | R@3 | R@5 | R@10 | MRR | CtxP@5 | F1(R,P)@5 | R@5 keyword | R@5 paraphrase | Words@5 | p95 ms | Abstain correct | Wrong-source cites | Leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| section | bm25 | 46 | 0.56 | 0.56 | 0.56 | 0.53 | 0.14 | 0.22 | 1.00 | 0.12 | 139 | 0.3 | 20/22 | 6 | 0 |
| section | tfidf | 46 | 0.56 | 0.56 | 0.56 | 0.53 | 0.14 | 0.22 | 1.00 | 0.12 | 137 | 1.3 | 14/22 | 0 | 0 |
| section | embedding | 46 | 0.97 | 1.00 | 1.00 | 0.96 | 0.25 | 0.40 | 1.00 | 1.00 | 135 | 0.0 | 20/22 | 0 | 0 |
| section | hybrid-rrf | 46 | 0.56 | 0.62 | 0.88 | 0.61 | 0.15 | 0.24 | 1.00 | 0.25 | 140 | 0.3 | 17/22 | 2 | 0 |
| window-40 | bm25 | 29 | 0.75 | 0.81 | 0.94 | 0.74 | 0.12 | 0.22 | 1.00 | 0.62 | 216 | 0.2 | 18/22 | 2 | 0 |
| window-40 | tfidf | 29 | 0.69 | 0.84 | 0.91 | 0.66 | 0.13 | 0.23 | 1.00 | 0.69 | 215 | 1.3 | 14/22 | 0 | 0 |
| window-40 | embedding | 29 | 0.88 | 0.94 | 1.00 | 0.80 | 0.16 | 0.27 | 1.00 | 0.88 | 217 | 0.0 | 21/22 | 2 | 0 |
| window-40 | hybrid-rrf | 29 | 0.81 | 0.88 | 0.94 | 0.83 | 0.14 | 0.23 | 1.00 | 0.75 | 221 | 0.3 | 16/22 | 0 | 0 |
| window-80 | bm25 | 16 | 0.84 | 0.91 | 0.94 | 0.73 | 0.07 | 0.13 | 1.00 | 0.81 | 350 | 0.2 | 18/22 | 3 | 0 |
| window-80 | tfidf | 16 | 0.78 | 0.91 | 1.00 | 0.73 | 0.07 | 0.13 | 1.00 | 0.81 | 353 | 1.2 | 14/22 | 0 | 0 |
| window-80 | embedding | 16 | 0.84 | 1.00 | 1.00 | 0.80 | 0.08 | 0.15 | 1.00 | 1.00 | 356 | 0.0 | 20/22 | 1 | 0 |
| window-80 | hybrid-rrf | 16 | 0.88 | 0.91 | 1.00 | 0.84 | 0.07 | 0.13 | 1.00 | 0.81 | 349 | 0.2 | 19/22 | 2 | 0 |
| window-160 | bm25 | 12 | 0.91 | 1.00 | 1.00 | 0.80 | 0.06 | 0.11 | 1.00 | 1.00 | 462 | 0.2 | 17/22 | 1 | 0 |
| window-160 | tfidf | 12 | 0.91 | 1.00 | 1.00 | 0.81 | 0.06 | 0.11 | 1.00 | 1.00 | 455 | 1.3 | 14/22 | 0 | 0 |
| window-160 | embedding | 12 | 0.94 | 1.00 | 1.00 | 0.79 | 0.06 | 0.11 | 1.00 | 1.00 | 463 | 0.0 | 21/22 | 2 | 0 |
| window-160 | hybrid-rrf | 12 | 1.00 | 1.00 | 1.00 | 0.82 | 0.06 | 0.11 | 1.00 | 1.00 | 467 | 0.2 | 16/22 | 1 | 0 |

## Calibration (held out, evaluated once)

| Config | R@5 | MRR | CtxP@5 | R@5 keyword | R@5 paraphrase | Abstain correct (negatives) | Grounded on gold | Grounded on WRONG source | Withheld: pending verification | Leaks |
|---|---|---|---|---|---|---|---|---|---|---|
| selected: section + embedding | 0.92 | 0.81 | 0.18 | 1.00 | 0.83 | 12/14 (2) | 4 | 0 | 8 | 0 |
| baseline_bm25_section: section + bm25 | 0.67 | 0.60 | 0.13 | 1.00 | 0.33 | 10/14 (2) | 3 | 0 | 7 | 0 |

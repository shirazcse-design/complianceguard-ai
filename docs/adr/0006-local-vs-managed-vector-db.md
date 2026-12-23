# ADR-0006: Local vs managed vector database

- **Status:** Accepted (local baseline), with a build-vs-buy experiment deferred
- **Date:** 2026-12-17

## Context
PRD §6 names Azure AI Search, and §8 calls for a build-vs-buy evaluation (managed retrieval vs a local vector baseline, on cost and access filtering). The constraints are no new paid Azure resources in early phases and a corpus of only a few hundred chunks.

## Options
| Option | Pros | Cons |
|---|---|---|
| **Local vector store** (Chroma / FAISS / LanceDB) | Free, offline tests, reproducible, fast iteration | No managed security or scaling; we implement tenant filtering |
| Azure AI Search | Managed hybrid search, semantic ranker, security filters, production path | Recurring cost; provisioning; harder offline testing |
| Postgres + pgvector | One store for structured data and vectors | Ops overhead locally; still needs hybrid ranking |

## Decision
Use a **local vector store** for the MVP baseline, behind a `Retriever` interface, with tenant and access filters enforced in code. Pick the specific library in Phase 3 from a small benchmark. Azure AI Search is a later experiment and **is not provisioned without approval**.

## Rationale
The corpus is small. Offline reproducibility helps CI, and the interface keeps migration cheap.

## Tradeoffs
- We own the hybrid BM25 + vector and reranking implementation.
- The local setup isn't representative of production scale.

## Reconsider when
- The cloud deployment (Phase 9) needs managed security filters.
- The corpus grows beyond about 100k chunks.
- Hybrid or semantic ranking gains in the benchmark exceed 5 points of Recall@5 at acceptable cost.

# ADR-0007: RAG vs fine-tuning

- **Status:** Accepted
- **Date:** 2026-12-17

## Context
Framework requirements change over time (for example Rev. 2 vs Rev. 3), and every conclusion must cite a versioned source. Labelled data is synthetic and small.

## Options
RAG over versioned sources, fine-tuning a model on compliance tasks, or both.

## Decision
Use **RAG** for requirements and policies. Consider fine-tuning only as a later experiment, for *repeated behavioral failures* that are still there after prompt, retrieval and harness fixes (PRD §8). Never fine-tune for facts.

## Rationale
- **Freshness and attribution:** RAG gives current, attributable facts, with source ID, section and hash for citations. It also allows rollback and abstention ("no source means abstain").
- **Fine-tuning's weak spots:** it bakes facts into weights, can't cite, and needs data we don't have.

## Tradeoffs
- Retrieval quality becomes a critical dependency.
- Each request needs more context tokens.

## Reconsider when
- Phase 6 failure analysis shows a stable behavioral error, such as format or style, that harness fixes don't resolve.
- There are ≥500 human-reviewed examples for it.
- Cost and latency gains justify the training and evaluation overhead.

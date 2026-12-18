# ADR-0016: UC3 (limited) mapping: NIST SP 800-171 Rev. 2 → Rev. 3 with NIST's change analysis as gold

- **Status:** Accepted (Phase 8, repo owner's choices on framework pair, method and gold labels)
- **Date:** 2026-12-18

## Context
PRD UC3 (P0 limited): "retrieve versioned controls; classify full, partial or no overlap". The open Rev. 2 vs Rev. 3 decision makes that pair the most useful one to map. Rev. 2 ↔ CMMC L2 would be almost entirely one-to-one. Earlier phases suffered from author-written labels, so independent gold labels were a priority.

## Decisions
1. **Scope:** the two families containing the UC1 controls, Audit & Accountability (3.3) and Identification & Authentication (3.5). That's 21 rows: 20 Rev. 2 requirements plus one new in Rev. 3. Three pairs alone would be unmeasurable.
2. **Gold labels:** NIST's published `sp800-171r2-to-r3-analysis.xlsx`.
   - It's downloaded, hashed, and staged in `data/sources/r2_to_r3_change_analysis.json` as **awaiting human confirmation**.
   - NIST's native categories are the primary target.
   - **Overlap is derived conservatively:** only "no significant change" counts as FULL; minor or significant changes are PARTIAL; withdrawn or new requirements are NONE.
3. **Methods,** all fixed before scoring:
   - **rules:** a deterministic parse of Rev. 3's published "Withdrawn — Incorporated into X / Consistency with SP 800-53" notes, then TF-IDF similarity bands
   - **embeddings:** cosine similarity bands
   - **LLM:** `cg-large-model` with NIST's own category definitions, required to quote both texts verbatim; non-verbatim quotes or confidence below 0.7 route to human review
4. **Withdrawn-target retrieval is scored with the published note hidden.** That tests whether the methods can find the absorbing requirement from content alone.
5. **The LLM is the recommended classifier, the rules are the gated baseline.** The deterministic withdrawn rule is a **critical CI gate**: missing a withdrawal would be a compliance error.

## Results (n = 20; NIST labels, staged)
| Method | Change category | Continuing (S/M/N) | Macro F1 | Overlap |
|---|---|---|---|---|
| Rules | 15/20 | 10/15 | 0.47 | 18/20 |
| Embeddings | 17/20 | 12/15 | 0.65 | 19/20 |
| LLM | **18/20** | **13/15** | **0.85** | **20/20** |

- **Withdrawn targets** (3 with stated targets, note hidden): every method scored 3/3. For the 2 withdrawals without a stated target, the LLM answered NONE.
- **Usage:** 1 embedding request (2,019 tokens), 25 LLM calls (10,186 tokens).

## Consequences and caveats
- **Very small n:** the minor and no-significant classes have 2 examples each, so per-class numbers are fragile.
- **Possible gold inconsistency on 3.5.2:** NIST labels it minor, but its summary matches NIST's own definition of a significant change, and all methods said significant. It's flagged for human review, not overridden.
- **The spreadsheet references "FPD" Rev. 3.** It may have been prepared against the final public draft. The UC1 Rev. 3 texts matched the final PDF verbatim.

## Reconsider when
- Human confirmation of the staged rows changes any gold label.
- The scope expands beyond the 3.3 and 3.5 families (re-measure first).
- A CMMC-specific mapping becomes necessary (for example, a CMMC transition to Rev. 3).

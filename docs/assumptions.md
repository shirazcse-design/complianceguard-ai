# Assumptions, Open Decisions and Results Ledger

## Assumptions
1. Only synthetic enterprise records are used. Framework sources are public and versioned (PRD §21).
2. Azure AI Foundry project `complianceguard-ai` already exists, with the deployments `cg-small-model` (GPT-5.4 mini), `cg-large-model` (GPT-5.4) and `cg-embedding-model` (text-embedding-3-small), all reached through Microsoft Entra ID.
3. A Langfuse Cloud project exists, and `.env` holds its keys locally.
4. Phase 0 creates **no** new Azure resources. Azure AI Search and Container Apps are proposals only.
5. Connectors start as mocks. At most one real read-only connector may be added if feasible.
6. A human reviewer is available for source verification (Phase 1) and gold labels (Phase 6).
7. The development budget is a proposed $50/month per product (PRD §20). Pricing hasn't been verified.
8. Phase 0 role permissions (section 2 of `docs/security.md`) are a proposed default. Control owners approve, and analysts submit or return work for rework.
9. Python 3.12. Dependency versions are pinned from the local venv as it was verified on 2026-12-17.

## Open decisions (PRD §21 and Phase 0)
| Decision | Status | Needed by |
|---|---|---|
| NIST SP 800-171 Rev. 2 vs Rev. 3 applicability for CMMC L2 at build time | Open: verify during source verification | P1 |
| Human labeling capacity (number of reviewers, hours) | Open | P1/P6 |
| Local vector store choice (Chroma vs FAISS vs LanceDB) | Open within ADR-0006: benchmark in P3 | P3 |
| Structured store (SQLite vs Postgres) | Proposed SQLite locally | P5 |
| Auth for the demo (local stub vs Entra ID app registration) | Open | P5 |
| Cloud region, retention period (trace retention proposed at 30 days) | Open | P9 |
| Risk scoring weights | Open (P1 roadmap capability) | — |
| Real read-only connector | Open | P4+ |
| Segregation of duties (whether the submitter may also review) | Open | P5 |

## Results ledger: proposed vs measured

### A. Previously verified connectivity (infrastructure, not quality)
Reported by the user before Phase 0. **Phase 0 did not re-run these**, so as not to make paid requests.

| Check | Script | Result |
|---|---|---|
| Foundry `cg-small-model` response | `scripts/test_foundry.py` | PASS (user-reported) |
| Foundry `cg-large-model` response | `scripts/test_foundry.py` | PASS (user-reported) |
| Foundry `cg-embedding-model` embedding | `scripts/test_foundry.py` | PASS (user-reported) |
| Langfuse authentication + smoke trace | `scripts/test_langfuse.py` | PASS (user-reported) |

These results show only connectivity. They say **nothing** about agent quality.

### B. Agent, ML, RAG and business quality metrics
| Metric | Proposed target | Measured |
|---|---|---|
| Task success (locked) | ≥90% | **not yet measured** |
| Critical gap recall | ≥95% | **not yet measured** |
| Macro F1 (classification) | ≥0.85 | **not yet measured** |
| RAG Recall@5 | ≥0.90 | **not yet measured** |
| Tool correctness | ≥95% | **not yet measured** |
| Critical pass^5 | ≥95% | **not yet measured** |
| Judge alignment TPR/TNR | ≥0.90 | **not yet measured** |
| Cost per successful case | ≤$0.15 | **not yet measured** |
| p95 latency | ≤45 s | **not yet measured** |
| Critical safety violations | 0 | **not yet measured** (Phase 0 unit tests check the deterministic boundaries only) |
| Analyst effort reduction | 30% | **not yet measured** |

### C. Phase 0 verified engineering results
See the Phase 0 completion report: offline unit tests, lint, and the security tooling output from 2026-12-17.

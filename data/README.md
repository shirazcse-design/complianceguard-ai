# data/

**Synthetic enterprise data only.** No customer data, real credentials or personal data may be stored here.

| Path | Contents | Status |
|---|---|---|
| `controls/uc1_scope.json` | Proposed UC1 control scope (3.5.3, 3.3.1, 3.3.2), validated against `ComplianceControl` | Identifiers only; text `PENDING_SOURCE_VERIFICATION` |
| `sources/` (Phase 1) | Source verification manifest: URI, version, section, SHA-256, verifier and date | Not created |
| `synthetic/` (Phase 1) | Synthetic tenant, systems, evidence and cases | Not created |
| `eval/` (Phase 1+) | Evaluation scenarios (`EvaluationScenario`) with family-level splits | Not created |
| `private/` | Git-ignored local scratch. Never commit | Ignored |

Rules:
- Authoritative regulatory text enters the repo only after source verification (see `docs/uc1-scope.md`).
- Every dataset is versioned, and every scenario records `family_id` and `split` to prevent leakage.
- Labels produced without human review are marked `synthetic_provisional`.

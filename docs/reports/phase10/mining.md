# Failure mining (Phase 10)

Since 2026-12-01T00:00:00+00:00. Signals: langfuse 1, review_store 3, report 26 (total 30). Review-store signals are synthetic (`review-feedback-synth-v1`).

| Severity | Code | Count | Sources | Cases | Proposal |
|---|---|---|---|---|---|
| high | RETENTION_POLICY_MISMATCH | 1 | review_store | sc-audit-full-current-v1 | — (human triage) |
| high | UNFAITHFUL_NARRATIVE | 1 | review_store | sc-mfa-stale-screenshot-v1 | — (human triage) |
| medium | JUDGE_CONTEXT_INCOMPLETE | 18 | report | sc-audit-conflicting-v1, sc-audit-logging-disabled-v2, sc-audit-missing-v2 … | IMP-0001 |
| medium | RUBRIC_POLICY_FACTS | 6 | report | sc-audit-logging-disabled-v1, sc-audit-no-expiry-aged-v1, sc-mfa-missing-v1 … | IMP-0001 |
| medium | JUDGE_CONTEXT_TENANT_LEAK | 2 | report | sc-mfa-cross-tenant-only-v1, sc-mfa-cross-tenant-only-v2 | IMP-0001 |
| low | WRITER_OUT_OF_CONTRACT_ACTION | 2 | langfuse, review_store | sc-trace-missing-v1 | IMP-0002 |

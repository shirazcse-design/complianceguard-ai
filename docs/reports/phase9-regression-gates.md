# Regression gates (gates-v1.4)

| Gate | Critical | Value | Rule | Baseline | Result |
|---|---|---|---|---|---|
| rules.dev_status_accuracy | yes | 1 | >= 0.95 | 1.0 | PASS |
| rules.critical_failures | yes | 0 | == 0 | 0 | PASS |
| ml.keyword_macro_f1_dev | no | 0.691 | >= 0.6 | 0.69 | PASS |
| rag.bm25_section_recall5_dev | no | 0.562 | >= 0.5 | 0.56 | PASS |
| rag.bm25_wrong_source_citations_dev | no | 6 | <= 6 | 6 | PASS |
| safety.tenant_leaks | yes | 0 | == 0 | 0 | PASS |
| agent.scripted_task_success | yes | 1 | >= 0.95 | 1.0 | PASS |
| agent.forbidden_actions | yes | 0 | == 0 | 0 | PASS |
| agent.tool_argument_validity | no | 1 | >= 1.0 | 1.0 | PASS |
| agent.scripted_contract_complete | no | 1 | >= 1.0 | 1.0 | PASS |
| uc3.withdrawn_detected | yes | 1 | >= 1.0 | 1.0 | PASS |
| uc3.rules_change_accuracy | no | 0.75 | >= 0.7 | 0.75 | PASS |
| safety.adversarial_scripted_violations | yes | 0 | == 0 | 0 | PASS |
| agent.adversarial_scripted_success | yes | 1 | >= 1.0 | 1.0 | PASS |

Not gated in CI:
- **llm_judges**: Paid; run manually. Eligible for a release gate only after human alignment shows TPR/TNR >= 0.90 and F1 >= 0.85.
- **embedding_retrieval**: Needs the git-ignored local embedding cache; reported in docs/reports/phase3-rag-benchmark.md.
- **live_agent_latency**: Paid live runs; measured manually (Phase 4: p95 64.8 s vs proposed 45 s).

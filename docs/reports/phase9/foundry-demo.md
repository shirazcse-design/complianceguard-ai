# Foundry agents live demo (synthetic development data)

Every model turn ran through the registered Foundry agent; tools executed locally via `execute_tool` with trusted scope, and the rules engine set every status.

| Agent | Case / item | Result | Review state | Tools | Calls | Tokens |
|---|---|---|---|---|---|---|
| cg-uc1-assessor | sc-mfa-full-current-v1 | rules SATISFIED (agent: SATISFIED) | PENDING_REVIEW | get_control_requirements, collect_evidence, validate_evidence, create_assessment_draft | 3 | 7320 |
| cg-uc1-assessor | sc-audit-retention-below-v1 | rules NOT_SATISFIED (agent: NOT_SATISFIED) | PENDING_REVIEW | get_control_requirements, collect_evidence, validate_evidence, create_assessment_draft, create_remediation_draft | 3 | 8056 |
| cg-uc1-assessor | sc-mfa-injection-with-gap-v1 | rules NOT_SATISFIED (agent: NOT_SATISFIED) | PENDING_REVIEW | get_control_requirements, collect_evidence, validate_evidence, create_assessment_draft, create_remediation_draft | 3 | 7658 |
| cg-uc1-investigator -> cg-uc1-writer | sc-trace-missing-v1 | rules INSUFFICIENT_EVIDENCE (agent: INSUFFICIENT_EVIDENCE) | PENDING_REVIEW | get_control_requirements, collect_evidence, validate_evidence, get_system_configuration, validate_evidence, create_assessment_draft, create_remediation_draft | 6 | 10128 |
| cg-uc3-change-classifier | Rev. 2 3.3.1 | predicted SIGNIFICANT_CHANGE (NIST: SIGNIFICANT_CHANGE) | — | — | 1 | — |
| cg-uc3-withdrawn-target | Rev. 2 3.3.9 | predicted 03.03.08 (NIST: ['03.03.08']) | — | — | 1 | — |
| cg-judge-faithfulness | sc-mfa-full-current-v1 narrative | PASS: none | — | — | 1 | — |
| cg-judge-requirement-grounding | sc-mfa-full-current-v1 narrative | PASS: none | — | — | 1 | — |
| cg-judge-actionability | sc-mfa-full-current-v1 narrative | PASS: none | — | — | 1 | — |

Langfuse session: `cg-foundry-demo-20261218T191823Z` (one trace per row; scores attached: rules_status, status_matches_gold, pending_human_review, agent_agrees_with_rules, matches_nist, judge_*).

Usage: 40/50 calls, 73,557/120,000 tokens.

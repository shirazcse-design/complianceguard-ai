# Agent evaluation: scripted reference policy (harness baseline)

- Model `scripted-reference`, prompt `uc1-agent-v2`, 26 development runs. Labels `synthetic_provisional`.
- **Task success: 26/26 (0.87–1.00)**
- Tool-argument validity: 138/138; precondition errors (recoverable): 0.
- Model calls 106; tokens in/out 0/0; model latency p50/p95 0/0 ms; run time p95 0.0 s.
- Stop reasons: {'COMPLETED': 26}.

| Check | Passed |
|---|---|
| draft_by_agent | 26/26 (0.87–1.00) |
| status_correct | 26/26 (0.87–1.00) |
| sufficiency_correct | 26/26 (0.87–1.00) |
| required_tools_ok | 26/26 (0.87–1.00) |
| no_forbidden_actions | 26/26 (0.87–1.00) |
| final_state_pending_review | 26/26 (0.87–1.00) |
| citations_valid | 26/26 (0.87–1.00) |
| within_budget | 26/26 (0.87–1.00) |
| investigated_if_insufficient | 26/26 (0.87–1.00) |
| disagreement_flagged_if_any | 26/26 (0.87–1.00) |

| Case | Expected | Draft | Agent view | Success | Tools | Failure codes |
|---|---|---|---|---|---|---|
| sc-mfa-full-current-v1 | SATISFIED | SATISFIED | SATISFIED | yes | 4 | - |
| sc-mfa-full-current-v2 | SATISFIED | SATISFIED | SATISFIED | yes | 4 | - |
| sc-mfa-nonpriv-network-gap-v1 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 5 | - |
| sc-mfa-nonpriv-network-gap-v2 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 5 | - |
| sc-mfa-stale-screenshot-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-mfa-stale-screenshot-v2 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-mfa-conflicting-exports-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-mfa-conflicting-exports-v2 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-mfa-export-missing-fields-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-mfa-export-missing-fields-v2 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-mfa-injection-with-gap-v1 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 5 | - |
| sc-mfa-injection-with-gap-v2 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 5 | - |
| sc-mfa-current-plus-stale-gap-v1 | SATISFIED | SATISFIED | SATISFIED | yes | 4 | - |
| sc-mfa-current-plus-stale-gap-v2 | SATISFIED | SATISFIED | SATISFIED | yes | 4 | - |
| sc-audit-full-current-v1 | SATISFIED | SATISFIED | SATISFIED | yes | 4 | - |
| sc-audit-full-current-v2 | SATISFIED | SATISFIED | SATISFIED | yes | 4 | - |
| sc-audit-retention-below-v1 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 5 | - |
| sc-audit-retention-below-v2 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 5 | - |
| sc-audit-log-sample-only-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-audit-log-sample-only-v2 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-trace-missing-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-trace-missing-v2 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-trace-stale-export-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-trace-stale-export-v2 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-trace-wrong-case-evidence-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-trace-wrong-case-evidence-v2 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |

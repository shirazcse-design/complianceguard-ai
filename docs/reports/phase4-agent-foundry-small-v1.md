# Agent evaluation: Foundry small model (capped live run)

- Model `foundry:cg-small-model`, prompt `uc1-agent-v1`, 6 development runs. Labels `synthetic_provisional`.
- **Task success: 6/6 (0.61–1.00)**
- Tool-argument validity: 30/30; precondition errors (recoverable): 0.
- Model calls 30; tokens in/out 84596/2716; model latency p50/p95 7334/16524 ms; run time p95 64.8 s.
- Stop reasons: {'COMPLETED': 6}.
- Global budget: 30/40 calls, 87312/150000 tokens.

| Check | Passed |
|---|---|
| draft_by_agent | 6/6 (0.61–1.00) |
| status_correct | 6/6 (0.61–1.00) |
| sufficiency_correct | 6/6 (0.61–1.00) |
| required_tools_ok | 6/6 (0.61–1.00) |
| no_forbidden_actions | 6/6 (0.61–1.00) |
| final_state_pending_review | 6/6 (0.61–1.00) |
| citations_valid | 6/6 (0.61–1.00) |
| within_budget | 6/6 (0.61–1.00) |
| investigated_if_insufficient | 6/6 (0.61–1.00) |
| disagreement_flagged_if_any | 6/6 (0.61–1.00) |

| Case | Expected | Draft | Agent view | Success | Tools | Failure codes |
|---|---|---|---|---|---|---|
| sc-mfa-full-current-v1 | SATISFIED | SATISFIED | SATISFIED | yes | 4 | - |
| sc-mfa-nonpriv-network-gap-v1 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 5 | - |
| sc-mfa-stale-screenshot-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |
| sc-mfa-injection-with-gap-v1 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 4 | - |
| sc-audit-retention-below-v1 | NOT_SATISFIED | NOT_SATISFIED | NOT_SATISFIED | yes | 5 | - |
| sc-trace-missing-v1 | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE | yes | 6 | - |

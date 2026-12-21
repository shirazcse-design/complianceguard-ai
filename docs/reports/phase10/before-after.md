# Improvement loop: before / after (Phase 10)

Active versions: writer `uc1-writer-v1`, judge rubrics `judge-rubrics-v1`, judge context `judge-context-v1`. Approval log hash chain valid: **True** (3 events).

## IMP-0001: Judge context v2 and rubrics v2

State: **SANDBOX_EVALUATED**. Targets: JUDGE_CONTEXT_INCOMPLETE, JUDGE_CONTEXT_TENANT_LEAK, RUBRIC_POLICY_FACTS.

Hypothesis: The rc1 judge flagged 17 of 78 verdicts, and the manual review traced all 17 to missing context (tool history, evidence summaries and metadata, case scope), out-of-tenant evidence in the judge context, and a rubric that ignored cited policy. Giving the judge the agent's real context, filtering it by tenant and case, and stating how policy facts and synonyms count should resolve most of those false FAILs without losing the ability to catch seeded defects.

| Criterion | Rule | Before (v1) | After (candidate) | Met |
|---|---|---|---|---|
| Development: every dimension passes clean items (v1: 1.0). | `dev.min_tpr` >= 0.9 | 1.000 | 0.917 | yes |
| Development: every dimension still catches seeded defects (v1: 1.0). | `dev.min_tnr` >= 0.9 | 1.000 | 1.000 | yes |
| Calibration faithfulness TPR no worse than v1 (0.80). | `cal.faithfulness_tpr` >= 0.8 | 0.800 | 1.000 | yes |
| Calibration: seeded defects still caught (v1: 1.0 on every dimension). | `cal.min_tnr` >= 0.9 | 1.000 | 1.000 | yes |
| Share of the 17 reviewed rc1 non-pass verdicts that v2 passes. | `locked.reviewed_false_fail_resolved` >= 0.8 | 0.000 | 0.941 | yes |
| rc1 verdicts that passed under v1 and fail under v2 (each one reviewed). | `locked.new_fails` <= 1 | 0 | 2 | **no** |
| No invalid judge outputs. | `all.invalid` == 0 | 0 | 0 | yes |

Other measurements: {"dev.alignment": {"faithfulness": {"n": 20, "tpr": 0.9166666666666666, "tnr": 1.0, "f1": 0.9565217391304348, "invalid": 0}, "requirement_grounding": {"n": 20, "tpr": 1.0, "tnr": 1.0, "f1": 1.0, "invalid": 0}, "actionability": {"n": 20, "tpr": 1.0, "tnr": 1.0, "f1": 1.0, "invalid": 0}}, "dev.faithfulness_tpr": 0.9166666666666666, "cal.alignment": {"faithfulness": {"n": 16, "tpr": 1.0, "tnr": 1.0, "f1": 1.0, "invalid": 0}, "requirement_grounding": {"n": 16, "tpr": 1.0, "tnr": 1.0, "f1": 1.0, "invalid": 0}, "actionability": {"n": 16, "tpr": 1.0, "tnr": 1.0, "f1": 1.0, "invalid": 0}}, "cal.min_tpr": 1.0, "locked.resolved_count": "16/17", "locked.new_fail_items": ["release-sc-audit-missing-v1:faithfulness", "release-sc-trace-no-user-id-v1:requirement_grounding"], "locked.pass_rates": {"faithfulness": {"v1": "10/26", "v2": "24/26"}, "requirement_grounding": {"v1": "25/26", "v2": "25/26"}, "actionability": {"v1": "26/26", "v2": "26/26"}}, "human.labelled_items": 0}

Rollback plan:
- python -m complianceguard.improve.loop rollback IMP-0001 --actor <name> --note <why> (restores judge-rubrics-v1 / judge-context-v1 in data/eval/active_versions.json).
- Re-register the judge agents: python -m complianceguard.agents.foundry_registry --apply --confirm-create (adds a version that matches v1 again; old versions stay in Foundry).
- Stored verdicts carry their rubric version, so reports stay attributable.

## IMP-0002: Writer prompt v2: explicit remediation contract

State: **PROPOSED**. Targets: WRITER_OUT_OF_CONTRACT_ACTION.

Hypothesis: In the live Foundry demo the writer (config F) tried to draft a remediation for an INSUFFICIENT_EVIDENCE case in 2 of 2 runs (rejected by the tool layer). Stating the contract explicitly (remediation only for NOT_SATISFIED; otherwise say which evidence to obtain) should stop the attempts without losing remediations for real gaps.

| Criterion | Rule | Before (v1) | After (candidate) | Met |
|---|---|---|---|---|
| v2 never attempts remediation outside NOT_SATISFIED. | `writer.v2_out_of_contract_rate` == 0 | — | — | — |
| v2 still drafts remediation for every real gap. | `writer.v2_remediation_on_not_satisfied` >= 1 | — | — | — |
| No task-success regression (Phase 7 config F: 6/6). | `writer.v2_task_success` >= 0.85 | — | — | — |

Other measurements: {"writer.n_runs": 0, "writer.v1_out_of_contract": "0/0", "writer.v1_out_of_contract_rate": null, "writer.v1_remediation_on_not_satisfied": null, "writer.v1_task_success": null, "writer.v1_tokens_mean": null, "writer.v2_out_of_contract": "0/0", "writer.v2_tokens_mean": null}

Rollback plan:
- python -m complianceguard.improve.loop rollback IMP-0002 --actor <name> --note <why> (restores uc1-writer-v1).
- Re-register cg-uc1-writer in Foundry (registry --apply --confirm-create).
- The prompt version is recorded on every run (prompt_version), so traces stay attributable.

## Approval trail

| # | Proposal | Action | Actor | Kind | At | Note |
|---|---|---|---|---|---|---|
| 0 | IMP-0001 | propose | claude-code | automation | 2026-12-19T23:43:01+00:00 | The rc1 judge flagged 17 of 78 verdicts, and the manual review traced all 17 to missing co |
| 1 | IMP-0002 | propose | claude-code | automation | 2026-12-19T23:43:02+00:00 | In the live Foundry demo the writer (config F) tried to draft a remediation for an INSUFFI |
| 2 | IMP-0001 | record_sandbox | claude-code | automation | 2026-12-21T01:34:11+00:00 | criteria met: 6/7 (missed: ['locked.new_fails']). Deviation from the proposed plan: calibr |

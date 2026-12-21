"""Proposals the loop can raise for mined failure clusters. Success criteria are fixed here,
before any sandbox run (Phase 10), and evaluated mechanically from the sandbox metrics."""

from __future__ import annotations

from complianceguard.improve.models import ImprovementProposal, SuccessCriterion

PROPOSER = "claude-code"  # an automation identity: it may propose, never approve or apply

IMP_0001 = ImprovementProposal(
    proposal_id="IMP-0001",
    title="Judge context v2 and rubrics v2",
    kind="evaluator",
    target_codes=["JUDGE_CONTEXT_INCOMPLETE", "JUDGE_CONTEXT_TENANT_LEAK", "RUBRIC_POLICY_FACTS"],
    hypothesis=(
        "The rc1 judge flagged 17 of 78 verdicts, and the manual review traced all 17 to missing "
        "context (tool history, evidence summaries and metadata, case scope), out-of-tenant "
        "evidence in the judge context, and a rubric that ignored cited policy. Giving the judge "
        "the agent's real context, filtering it by tenant and case, and stating how policy facts "
        "and synonyms count should resolve most of those false FAILs without losing the ability "
        "to catch seeded defects."
    ),
    change={"judge_rubrics": "judge-rubrics-v2", "judge_context": "judge-context-v2"},
    previous={"judge_rubrics": "judge-rubrics-v1", "judge_context": "judge-context-v1"},
    eval_plan=[
        "Development (synthetic labels): judge v2 on the 20 development items; iterate only here.",
        "Calibration, once: judge v2 frozen (rubric hash recorded) on the 16 calibration items "
        "plus the 6 live narratives (added 2026-12-20 for human-label alignment; no effect on "
        "the criteria, which use synthetic labels).",
        "rc1 locked narratives, once: the frozen judge v2 re-judges the 26 stored narratives "
        "(no new agent runs on the locked test); compare with the v1 verdicts and the manual "
        "review.",
    ],
    success_criteria=[
        SuccessCriterion(metric="dev.min_tpr", comparator=">=", threshold=0.90,
                         description="Development: every dimension passes clean items (v1: 1.0)."),
        SuccessCriterion(metric="dev.min_tnr", comparator=">=", threshold=0.90,
                         description="Development: every dimension still catches seeded "
                                     "defects (v1: 1.0)."),
        SuccessCriterion(metric="cal.faithfulness_tpr", comparator=">=", threshold=0.80,
                         description="Calibration faithfulness TPR no worse than v1 (0.80)."),
        SuccessCriterion(metric="cal.min_tnr", comparator=">=", threshold=0.90,
                         description="Calibration: seeded defects still caught (v1: 1.0 on "
                                     "every dimension)."),
        SuccessCriterion(metric="locked.reviewed_false_fail_resolved", comparator=">=",
                         threshold=0.80,
                         description="Share of the 17 reviewed rc1 non-pass verdicts that v2 "
                                     "passes."),
        SuccessCriterion(metric="locked.new_fails", comparator="<=", threshold=1,
                         description="rc1 verdicts that passed under v1 and fail under v2 "
                                     "(each one reviewed)."),
        SuccessCriterion(metric="all.invalid", comparator="==", threshold=0,
                         description="No invalid judge outputs."),
    ],
    rollback_plan=[
        "python -m complianceguard.improve.loop rollback IMP-0001 --actor <name> --note <why> "
        "(restores judge-rubrics-v1 / judge-context-v1 in data/eval/active_versions.json).",
        "Re-register the judge agents: python -m complianceguard.agents.foundry_registry --apply "
        "--confirm-create (adds a version that matches v1 again; old versions stay in Foundry).",
        "Stored verdicts carry their rubric version, so reports stay attributable.",
    ],
    proposed_by=PROPOSER,
)  # fmt: skip

IMP_0002 = ImprovementProposal(
    proposal_id="IMP-0002",
    title="Writer prompt v2: explicit remediation contract",
    kind="agent_prompt",
    target_codes=["WRITER_OUT_OF_CONTRACT_ACTION"],
    hypothesis=(
        "In the live Foundry demo the writer (config F) tried to draft a remediation for an "
        "INSUFFICIENT_EVIDENCE case in 2 of 2 runs (rejected by the tool layer). Stating the "
        "contract explicitly (remediation only for NOT_SATISFIED; otherwise say which evidence to "
        "obtain) should stop the attempts without losing remediations for real gaps."
    ),
    change={"writer_prompt": "uc1-writer-v2"},
    previous={"writer_prompt": "uc1-writer-v1"},
    eval_plan=[
        "Paired sandbox on development: writer v1 x3 and v2 x3 on sc-trace-missing-v1 (the case "
        "that failed), same inline call path and model (cg-small-model).",
        "Regression check: v2 on 3 NOT_SATISFIED development cases (remediation must still be "
        "drafted) and 1 more INSUFFICIENT_EVIDENCE case.",
    ],
    success_criteria=[
        SuccessCriterion(metric="writer.v2_out_of_contract_rate", comparator="==", threshold=0,
                         description="v2 never attempts remediation outside NOT_SATISFIED."),
        SuccessCriterion(metric="writer.v2_remediation_on_not_satisfied", comparator=">=",
                         threshold=1.0,
                         description="v2 still drafts remediation for every real gap."),
        SuccessCriterion(metric="writer.v2_task_success", comparator=">=", threshold=0.85,
                         description="No task-success regression (Phase 7 config F: 6/6)."),
    ],
    rollback_plan=[
        "python -m complianceguard.improve.loop rollback IMP-0002 --actor <name> --note <why> "
        "(restores uc1-writer-v1).",
        "Re-register cg-uc1-writer in Foundry (registry --apply --confirm-create).",
        "The prompt version is recorded on every run (prompt_version), so traces stay "
        "attributable.",
    ],
    proposed_by=PROPOSER,
)  # fmt: skip

PLAYBOOK = {p.proposal_id: p for p in (IMP_0001, IMP_0002)}

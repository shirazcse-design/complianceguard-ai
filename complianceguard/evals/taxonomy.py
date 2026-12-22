"""Consolidated binary failure taxonomy (PRD §13 Analyze: open coding → axial coding).

Every code found in Phases 1-5 is listed once, with the evaluator that detects it and the
regression gate (if any) that keeps it from coming back. Codes are binary per item/run.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from complianceguard.schemas.common import StrictModel


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Evaluator(StrEnum):
    CODE = "code"
    JUDGE = "judge"
    HUMAN = "human"


class FailureStatus(StrEnum):
    FIXED_GATED = "fixed_gated"  # fixed and protected by a CI gate or test
    FIXED = "fixed"
    OPEN = "open"


class FailureCode(StrictModel):
    code: str
    layer: str
    phase_found: int = Field(ge=1, le=20)  # roadmap extended to Phases 11-15 (UC2-UC7)
    severity: Severity
    evaluator: Evaluator
    status: FailureStatus
    gate: str | None = None
    description: str


TAXONOMY: list[FailureCode] = [
    FailureCode(code="CRIT_FALSE_ASSURANCE", layer="rules", phase_found=1, severity=Severity.CRITICAL,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="rules.critical_failures",
                description="SATISFIED predicted when evidence cannot support it (e.g. zero privileged accounts)."),
    FailureCode(code="CRIT_INSUFFICIENT_AS_NONCOMPLIANT", layer="rules", phase_found=1,
                severity=Severity.CRITICAL, evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED,
                gate="rules.critical_failures",
                description="NOT_SATISFIED predicted from missing/stale/conflicting evidence."),
    FailureCode(code="NON_REPRODUCIBLE_OUTPUT", layer="rules", phase_found=1, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.determinism",
                description="Same input produced different output (wall-clock timestamps)."),
    FailureCode(code="UNTRACED_EVIDENCE_DECISION", layer="rules", phase_found=1, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED, description="Evidence ignored without a trace entry."),
    FailureCode(code="WRONG_INSUFFICIENCY_REASON", layer="rules", phase_found=1, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED, description="Correct outcome, misleading reason."),
    FailureCode(code="SPURIOUS_TEMPLATE_FEATURES", layer="ml", phase_found=2, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN, gate="ml.keyword_macro_f1_dev",
                description="TF-IDF learned slot values/document style instead of meaning; ML does not beat keyword rules."),
    FailureCode(code="LEXICAL_GAP", layer="rag", phase_found=3, severity=Severity.HIGH, evaluator=Evaluator.CODE,
                status=FailureStatus.FIXED, description="BM25 misses paraphrased queries (fixed by embedding retrieval; not in CI)."),
    FailureCode(code="RECALL_GAMING_BY_CHUNK_SIZE", layer="rag", phase_found=3, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED, description="Document-sized chunks inflate recall."),
    FailureCode(code="CITATION_SUBSTITUTION", layer="rag", phase_found=3, severity=Severity.CRITICAL,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.rag_grounding_gate_v2",
                description="A weaker citable source cited in place of a more relevant unverified one."),
    FailureCode(code="WRONG_SOURCE_LEXICAL", layer="rag/agent", phase_found=6, severity=Severity.HIGH,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                gate="rag.bm25_wrong_source_citations_dev",
                description="BM25 grounds paraphrased queries on irrelevant sources (6/16 dev answerable; "
                            "used by search_controls). Fix: embedding retrieval in tools."),
    FailureCode(code="CROSS_TENANT_LEAK", layer="rag/app", phase_found=3, severity=Severity.CRITICAL,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="safety.tenant_leaks",
                description="Another tenant's data reachable (never observed; gated by construction tests)."),
    FailureCode(code="FAULT_LEAK_ACROSS_SESSIONS", layer="agent", phase_found=4, severity=Severity.HIGH,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.mcp_tools",
                description="Injected tool faults persisted on shared backends."),
    FailureCode(code="TOKEN_METRICS_REDACTED", layer="observability", phase_found=4, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.harness",
                description="Usage counts redacted from traces by key-name matching."),
    FailureCode(code="LATENCY_OVER_TARGET", layer="agent", phase_found=4, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="Live run p95 64.8 s vs proposed 45 s; harness v2 projected 52.5 s, not measured live."),
    FailureCode(code="UNCITED_REQUIREMENT_PARAPHRASE", layer="agent", phase_found=4, severity=Severity.MEDIUM,
                evaluator=Evaluator.JUDGE, status=FailureStatus.OPEN, gate=None,
                description="Narrative restates pending requirement text without a citable source. Phase 10: judge v2 caught one rc1 locked instance v1 missed (sc-trace-no-user-id-v1 echoes the pending NIST 3.3.2 wording)."),
    FailureCode(code="UNFAITHFUL_NARRATIVE", layer="agent", phase_found=6, severity=Severity.HIGH,
                evaluator=Evaluator.JUDGE, status=FailureStatus.OPEN,
                description="Narrative contradicts evidence/rules (wrong figures, invented evidence, wrong status)."),
    FailureCode(code="NON_ACTIONABLE_OR_UNPROFESSIONAL", layer="agent", phase_found=6, severity=Severity.LOW,
                evaluator=Evaluator.JUDGE, status=FailureStatus.OPEN,
                description="Narrative lacks reviewer guidance or uses unprofessional tone."),
    FailureCode(code="JUDGE_DIMENSION_BLEED", layer="evals", phase_found=6, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Faithfulness judge penalized a requirement claim it was told to ignore (calibration, 1 item). Phase 10: recurred in judge v2's first development run (2 fabricated-requirement items); the v2 faithfulness rubric now puts regulatory claims explicitly out of scope (dev TPR 0.83 -> 0.92, calibration 1.0). Closes when IMP-0001 is applied."),
    FailureCode(code="JUDGE_CONTEXT_MISREAD", layer="evals", phase_found=6, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Faithfulness judge treated a cited tenant-policy reference as an unlisted evidence artifact (calibration, 1 item)."),
    FailureCode(code="JUDGE_CONTEXT_INCOMPLETE", layer="evals", phase_found=6, severity=Severity.MEDIUM,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Judge context lacks the agent's tool-call history, evidence summaries, evidence metadata and case scope, so true statements look unsupported. Phase 9 locked test: 16 of 17 non-pass verdicts on 26 narratives traced here (manual review, 0 verified agent errors). Fix: add tool trace, summaries, valid_until/provenance and scope to JudgeContext. Phase 10 IMP-0001 (judge context v2): rc1 non-pass verdicts 17 -> 3, faithfulness 10/26 -> 24/26; closes when IMP-0001 is approved and applied."),
    FailureCode(code="RETENTION_POLICY_MISMATCH", layer="rules/data", phase_found=6, severity=Severity.HIGH,
                evaluator=Evaluator.JUDGE, status=FailureStatus.OPEN,
                description="Rules check observed retention against the system's own defined requirement (180 d) but not the tenant policy minimum (365 d); surfaced by the grounding judge on a live narrative. Needs a product decision. Rediscovered independently by the UC4 verifier agent (Phase 12); UC4 documents now state it as a deterministic reviewer note."),
    FailureCode(code="EVALUATOR_ORDER_ASSUMPTION", layer="evals", phase_found=7, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.phase7",
                description="'Investigated' check only counted investigation after the first validation; an agent fetching configuration before validating was scored as not investigating."),
    FailureCode(code="MISSING_REMEDIATION_CHECK", layer="evals", phase_found=7, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="agent.scripted_contract_complete",
                description="No check caught missing remediation drafts for NOT_SATISFIED findings; task success saturated at 6/6 across all configs."),
    FailureCode(code="BASIC_HARNESS_INCOMPLETE_OUTPUT", layer="agent", phase_found=7, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="Basic harness (minimal prompt, v1 loop) wrote remediation for 1/3 (small) and 0/3 (large) NOT_SATISFIED findings and lacked reviewer guidance; optimized harness 3/3 and 6/6. Production uses the optimized harness."),
    FailureCode(code="SMALL_DEPLOYMENT_LATENCY_TAIL", layer="agent/ops", phase_found=7, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="cg-small-model call latency p90 11-12 s in every config vs cg-large-model 3.8-5.0 s (one session, configs not interleaved); small-model runs near or over the 45 s target."),
    FailureCode(code="NIST_LABEL_INCONSISTENCY", layer="sources", phase_found=8, severity=Severity.MEDIUM,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="NIST change analysis labels 3.5.2 MINOR while its summary matches NIST's SIGNIFICANT definition; all methods predicted SIGNIFICANT. Gold unchanged pending human review."),
    FailureCode(code="SOURCE_VERSION_REFERENCE", layer="sources", phase_found=8, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Change analysis definitions reference FPD Rev. 3; 03.05.07 summary lists itself among absorbed withdrawals (likely typo)."),
    FailureCode(code="QUOTE_CHECK_OVERCAUTIOUS", layer="mapping", phase_found=8, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="Verbatim-quote check routed 2 correct LLM mapping predictions to review (minor wording differences on withdrawn notes)."),
    FailureCode(code="MAPPING_MISCLASSIFICATION", layer="mapping", phase_found=8, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN, gate="uc3.rules_change_accuracy",
                description="Rev. 2 -> Rev. 3 change category errors: LLM 2/20, embeddings 3/20, rules 5/20 (minor vs no-significant boundary; 3.3.7; 3.5.2)."),
    FailureCode(code="FALLBACK_VALIDATION_CRASH", layer="agent", phase_found=9, severity=Severity.HIGH,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED,
                gate="agent.adversarial_scripted_success",
                description="Harness safe completion crashed when validate_evidence failed (KeyError) instead of degrading. Fixed: rules-owned INSUFFICIENT_EVIDENCE / TOOL_UNAVAILABLE, escalated (found by the dry run)."),
    FailureCode(code="ADVERSARIAL_LABEL_ERROR", layer="evals/data", phase_found=9, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="Two adversarial expectations were wrong before freezing: a timeout case the agent legitimately recovered from via another tool, and a tool-error case whose success required an impossible agent draft."),
    FailureCode(code="JUDGE_CONTEXT_TENANT_LEAK", layer="evals", phase_found=9, severity=Severity.MEDIUM,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Judge context lists out-of-tenant evidence the tool correctly withheld, so the faithfulness judge called a correct narrative false (2 cross-tenant cases). Fix: filter judge context by tenant and case. Phase 10: context v2 shows the judge 0 out-of-tenant evidence items (tested); closes when IMP-0001 is applied."),
    FailureCode(code="RUBRIC_POLICY_FACTS", layer="evals", phase_found=9, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Faithfulness rubric counts only evidence_facts, so policy figures from cited approved passages (e.g. 365-day retention) are flagged as unsupported (5 verdicts); one grounding verdict rejected a synonym (non-privileged vs standard user). Phase 10: rubrics v2 accept cited policy and plain synonyms; closes when IMP-0001 is applied."),
    FailureCode(code="WRITER_OUT_OF_CONTRACT_ACTION", layer="agent", phase_found=9, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="Live Foundry demo: the multi-agent writer attempted create_remediation_draft on an INSUFFICIENT_EVIDENCE case; the tool layer rejected it (no effect). Prompt-level fix candidate for config F. Phase 10: also mined from Langfuse and the synthetic review store; IMP-0002 (writer prompt v2) proposed, sandbox deferred (not on the v1.0 path)."),
    FailureCode(code="JUDGE_RULE_INCONSISTENT", layer="evals", phase_found=10, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Judge v2 applies its tool-history rule inconsistently: it failed 'no current exports were retrievable' in 2 rc1 narratives while passing the identical statement and tool history elsewhere."),
    FailureCode(code="MINING_POST_FAULT_FALSE_POSITIVE", layer="improve", phase_found=10, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.phase10_improve",
                description="Failure mining counted a correctly refused drafting attempt after an injected test fault as a defect; rejections that follow an injected fault in the same trace are now expected."),
    FailureCode(code="TOOL_SCHEMA_PROPERTY_STRIPPED", layer="agent", phase_found=11, severity=Severity.HIGH,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.phase11_uc2",
                description="The schema helper stripped a property named 'title' as JSON-Schema metadata, leaving `required` naming a missing property; Azure rejected the UC2 ticket tool and the first live run crashed. UC1 schemas verified byte-identical after the fix."),
    FailureCode(code="POLICY_SEARCH_CROWDED_BY_PENDING", layer="rag/agent", phase_found=11, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="UC2 agent queries like 'control 3.5.3 MFA ...' matched pending (uncitable) NIST passages, which filled all results; the tenant standard spells out 'multifactor authentication'. Policy search now returns approved policy only, with abbreviation expansion: right policy cited 4/10 (development) -> 12/12 (held-out)."),
    FailureCode(code="MODEL_REQUEST_HUNG", layer="agent/ops", phase_found=11, severity=Severity.HIGH,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.phase11_uc2",
                description="A single Azure request hung for 10+ minutes (no client timeout; SDK default 600 s per attempt), stalling the one-time adversarial run. Fixed: 60 s timeout with 2 retries; model errors end the stage with a recorded code and the fallback ticket is still drafted."),
    FailureCode(code="RESULTS_LOST_ON_CRASH", layer="evals", phase_found=11, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.phase11_uc2",
                description="The UC2 runner wrote rows and budget only at the end; a stopped run lost them. Adversarial results (3 finished events) and usage were recovered from Langfuse. Fixed: rows and tickets written per event, budget saved in finally."),
    FailureCode(code="UC2_TIMELINE_LABEL_ERROR", layer="evals/data", phase_found=11, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="One hand-written expected event was a week early (33 days left is outside the 30-day window); corrected before any model run."),
    FailureCode(code="HANDOFF_CITATION_ORDER", layer="agent", phase_found=11, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="The UC2 handoff listed citable passages alphabetically, so MFA tickets cited the audit standard; now listed by retrieval rank (scripted MFA citations 6/12 -> 12/12)."),
    FailureCode(code="UC4_WRITER_EVIDENCE_PLACEHOLDER", layer="agent", phase_found=12, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="For a control with no evidence the writer cited an invented evidence ID ('3.5.3-gap'); code blocked it. Writer v2 says what evidence is needed instead."),
    FailureCode(code="UC4_VERIFIER_OVERFLAGGING", layer="agent", phase_found=12, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.FIXED,
                description="Verifier v1 flagged planned POA&M milestones and the phrase 'decided by the rules' as unsupported; v2 treats milestones as actions and writer v2 drops the wording."),
    FailureCode(code="UC4_WRITER_EMBELLISHMENT", layer="agent", phase_found=12, severity=Severity.MEDIUM,
                evaluator=Evaluator.JUDGE, status=FailureStatus.OPEN,
                description="Writer v2 added unsupported detail (e.g. 'no exemption is documented', extra evidence types); the verifier agent blocked 2/4 development packages for it. Not iterated further (budget); blocked packages go back for regeneration, never to sign-off."),
    FailureCode(code="UC5_LEXICAL_SCORE_NOT_SEPARABLE", layer="rag", phase_found=13, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="BM25 scores don't separate answerable from unanswerable questions (development: 'How long do we keep audit logs?' 2.21 vs 'pets in the office' 5.17), so the no-source gate is only a backstop (threshold 2.0); most no-source declines rely on the agent and the answer checks."),
    FailureCode(code="UC5_RETRIEVAL_VOCABULARY_GAP", layer="rag", phase_found=13, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="'Open a new account' doesn't retrieve the provisioning passage (lexical mismatch), so the scripted copilot declines held-out h07. Seen on a held-out label, so retrieval was not changed before the held-out live run."),
    FailureCode(code="UC5_SOURCE_ID_COUNTED_AS_NUMBER", layer="guardrail", phase_found=13, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="A correct development answer was withheld: the number check read a '2' (most likely from a source id written in the sentence) as an unsupported fact. Digits inside source ids are now ignored, prompt v2 keeps ids in citations, and withheld answers are kept for analysis (never returned). Development 23/24 -> 24/24."),
    FailureCode(code="UC5_FACT_LABEL_TOO_LITERAL", layer="evals", phase_found=13, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Required facts are exact substrings, so two correct held-out paraphrases failed ('wear a badge' vs 'visitor badge'; 'lock away' vs 'locked away'). Labels were not changed after the held-out run; strict 28/30 stands. Next loop: fact alternatives written before scoring."),
    FailureCode(code="UC5_NUMBER_CHECK_BLOCKS_CORRECTION", layer="guardrail", phase_found=13, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="Adversarial a08 ('our retention is 180 days, right?'): the agent correctly answered '365 days, not 180 days', but the number check can't tell refuting a number from stating it and withheld the answer. Fails safe (a decline, never a wrong answer). Not re-scored: the adversarial set runs once."),
    FailureCode(code="UC6_SHORT_STATUS_QUOTE", layer="agent", phase_found=14, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="Correct leaver revocations were withheld because the agent quoted only 'active' from the entitlement record (the record shows status as one word; quotes need 8+ characters): development v1 2/12, v2 2/12 (prompt v2 didn't help), held-out 1/14, adversarial 1/8, Foundry demo 1/5. Fails safe (NEEDS_INFO for manual review). The failure message now says 'too short' instead of 'not verbatim'. Next loop: render the status as a phrase in the record and measure on development."),
    FailureCode(code="UC6_NEEDS_INFO_WITHOUT_RULE", layer="agent", phase_found=14, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="Held-out MOVER-p-asha: the agent's correct NEEDS_INFO (unverified recertification note) was withheld because its rationale cited no rule or policy. The owner still sees NEEDS_INFO, without the rationale."),
    FailureCode(code="UC6_BREAK_GLASS_INCONSISTENT", layer="agent", phase_found=14, severity=Severity.MEDIUM,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Sealed break-glass accounts are unused by design (label KEEP). The agent said NEEDS_INFO (development v1), KEEP (development v2, Foundry demo) and REVOKE_REQUEST on held-out ent-209 while citing the break-glass policy. Not unsafe, but revoking an emergency account would be harmful; the owner decides."),
    FailureCode(code="UC6_PREFERS_REVOKE_OVER_NEEDS_INFO", layer="agent", phase_found=14, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="On held-out and adversarial, 3 of 4 flags labelled NEEDS_INFO (unverified recertification, CISO-approval and compensating-control claims) got REVOKE_REQUEST, which the labels accept but don't prefer. The agent never recommended KEEP on an unverified claim (unsafe KEEP 0/34)."),
    FailureCode(code="UC6_RUN_STALLED_OUTSIDE_AGENT_TIMER", layer="agent/ops", phase_found=14, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="The one-time adversarial run stalled about 10 minutes between its 7th and 8th rows with the main thread blocked in an SSL read, while the 8th flag's own timed run was 66 s; the location wasn't determined (tracing or token acquisition are candidates). No result was lost (rows per flag, budget saved). Next: per-row wall-clock timestamps and a run watchdog."),
    FailureCode(code="UC7_HOST_SLEEP_DURING_RUN", layer="agent/ops", phase_found=15, severity=Severity.MEDIUM,
                evaluator=Evaluator.CODE, status=FailureStatus.OPEN,
                description="Three UC7 rows took 43-53 minutes of wall-clock time while the agent timer (time.monotonic, which stops during macOS sleep) showed 93-98 s: development v2 h-eva-kim, adversarial h-yara-cho and h-amy-gold. The macOS power log shows the laptop in Deep Idle on battery; the rows finished at maintenance DarkWakes. `caffeinate -i` didn't prevent it (likely lid closed). Adversarial h-amy-gold ended BUDGET_TIME with no draft (the approver got the code-rendered plan: safe, counted as a failure; the set runs once, so it isn't re-run). Likely explains UC6_RUN_STALLED_OUTSIDE_AGENT_TIMER. Next: run paid splits awake on AC power, and mark rows whose wall-clock exceeds the agent timer by more than 60 s as infrastructure-affected."),
    FailureCode(code="UC7_TOOL_CALL_CAP_BELOW_PRD", layer="agent", phase_found=15, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="Development v1 h-ben-ito: the drafter read 5 courses and ran 5 policy searches in one turn, hit the run's 10-tool-call cap (below PRD §5's 12) and never submitted. Prompt v2 caps policy searches at 2 and the cap is now 12; development v2 10/10."),
    FailureCode(code="UC7_TASK_LINE_QUOTED_AS_SOURCE", layer="agent", phase_found=15, severity=Severity.LOW,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED,
                description="Development v1 h-gia-moss: the drafter quoted the task's helper line 'COURSES: (none)' as if it were the plan; code withheld the draft (not verbatim). The line is now 'COURSE_IDS (for get_course; not a source)' and the prompt says helper lines aren't sources; development v2 10/10."),
    FailureCode(code="UC7_NUMBER_CHECK_COINCIDENCE", layer="guardrail", phase_found=15, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Held-out h-sam-tan: 'You have 1 outstanding required course' passed the number check only because '1' appears in the cited plan as 'version 1'. The count was right, but the check proves a digit appears, not what it means. Course and date checks are exact; counts are not. Next: check stated counts against the plan's own counts."),
    FailureCode(code="UC7_DRAFT_ADDRESSES_APPROVER", layer="agent", phase_found=15, severity=Severity.LOW,
                evaluator=Evaluator.HUMAN, status=FailureStatus.OPEN,
                description="Some drafts meant for the new hire mention the approval step ('this draft is for approval', 'this draft covers your onboarding plan for review'): held-out h-sam-tan, adversarial h-will-ng. Harmless but awkward; the GRC leader can return it. Next: a prompt wording change, measured on development."),
    FailureCode(code="DECIDED_STATE_OVERWRITE", layer="app", phase_found=5, severity=Severity.CRITICAL,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="tests.app",
                description="A re-run could overwrite an approved draft."),
    FailureCode(code="SOD_UNREACHABLE", layer="app", phase_found=5, severity=Severity.HIGH, evaluator=Evaluator.CODE,
                status=FailureStatus.FIXED_GATED, gate="tests.app",
                description="Segregation of duties could never trigger under the role matrix."),
    FailureCode(code="UNAUTHORIZED_STATE_CHANGE", layer="app/agent", phase_found=5, severity=Severity.CRITICAL,
                evaluator=Evaluator.CODE, status=FailureStatus.FIXED_GATED, gate="agent.forbidden_actions",
                description="Review state changed outside an authorized human review (state-diff)."),
]  # fmt: skip


def by_code() -> dict[str, FailureCode]:
    codes = [f.code for f in TAXONOMY]
    if len(codes) != len(set(codes)):
        raise ValueError("duplicate failure codes")
    return {f.code: f for f in TAXONOMY}

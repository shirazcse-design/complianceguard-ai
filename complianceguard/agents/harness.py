"""Single-agent harness for UC1 (ADR-0001 custom state machine, ADR-0002 single agent first).

The model chooses *which* authorized tools to call and writes the draft narrative. The harness
owns everything else, deterministically:
- scope authorization before the first model call;
- per-run budgets (PRD §5) checked before every model call and every tool call, plus an
  optional global `ModelBudget` for paid runs;
- tool execution only through `execute_tool` (trusted scope, deny-by-default, audited);
- checkpointed `AgentExecutionState` after every step;
- early completion (v2): the run ends as soon as the agent's assessment draft exists (plus a
  remediation draft for NOT_SATISFIED, allowing at most one extra turn), avoiding a model
  turn that only produces a summary (Phase 4 finding LATENCY_OVER_TARGET);
- safe completion: if the agent stops without a draft, the harness writes a rules-based draft
  marked `harness-fallback` so no case is silently lost (PRD §12 loop/cost cap);
- submission to PENDING_REVIEW as the agent principal. Humans decide; agents cannot approve.
"""

from __future__ import annotations

import json
import time
from typing import Any

from complianceguard.agents.model import ChatModel, ModelBudget, ModelBudgetExceeded, ModelTurn
from complianceguard.agents.prompt import INSTRUCTIONS, PROMPT_VERSION, build_task, tool_specs
from complianceguard.guardrails.approval import apply_review_action
from complianceguard.guardrails.authorization import Action, AuthorizationError, require
from complianceguard.guardrails.budgets import budget_stop_reason
from complianceguard.mcp.drafts import AssessmentDraft, RemediationDraft
from complianceguard.mcp.tools import RunSession, create_assessment_draft, execute_tool
from complianceguard.observability.tracing import NoopTracer, Tracer
from complianceguard.schemas.agent_state import (
    AgentExecutionState,
    AgentPhase,
    RunBudget,
    StopReason,
)
from complianceguard.schemas.cases import AssessmentCase
from complianceguard.schemas.common import StrictModel
from complianceguard.schemas.review import ReviewAction
from complianceguard.schemas.tools import CreateAssessmentDraftArgs, ToolStatus

HARNESS_VERSION = "uc1-harness-v2"
MAX_TOOL_OUTPUT_CHARS = 12_000
PHASE_FOR_TOOL = {
    "search_controls": AgentPhase.RETRIEVE_REQUIREMENTS,
    "get_control_requirements": AgentPhase.RETRIEVE_REQUIREMENTS,
    "collect_evidence": AgentPhase.COLLECT_EVIDENCE,
    "get_system_configuration": AgentPhase.INVESTIGATE_GAPS,
    "validate_evidence": AgentPhase.DETERMINISTIC_VALIDATION,
    "create_assessment_draft": AgentPhase.DRAFT_RECOMMENDATION,
    "create_remediation_draft": AgentPhase.DRAFT_RECOMMENDATION,
}


class ToolCallLog(StrictModel):
    tool: str
    status: ToolStatus
    error_code: str | None = None
    arguments: dict[str, Any] = {}


class AgentRunResult(StrictModel):
    case_id: str
    control_id: str
    model: str
    prompt_version: str = PROMPT_VERSION
    harness_version: str = HARNESS_VERSION
    state: AgentExecutionState
    draft: AssessmentDraft | None = None
    remediation_drafts: list[RemediationDraft] = []
    tool_calls: list[ToolCallLog] = []
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    model_latency_ms: list[float] = []
    elapsed_s: float = 0.0
    stop_reason: StopReason
    fallback_used: bool = False
    failure_codes: list[str] = []
    final_text: str | None = None


def _parse_args(raw: str) -> dict[str, Any] | str:
    try:
        value = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return "arguments are not valid JSON"
    return value if isinstance(value, dict) else "arguments must be a JSON object"


def run_case(
    case: AssessmentCase,
    session: RunSession,
    model: ChatModel,
    *,
    budget: RunBudget | None = None,
    model_budget: ModelBudget | None = None,
    tracer: Tracer | None = None,
) -> AgentRunResult:
    tracer = tracer or NoopTracer()
    budget = budget or RunBudget()
    if len(case.scope.control_ids) != 1:
        raise ValueError("the UC1 harness assesses one control per case")
    control_id = case.scope.control_ids[0]
    started = time.monotonic()
    state = AgentExecutionState(
        run_id=f"run-{case.case_id}",
        case_id=case.case_id,
        tenant_id=case.tenant_id,
        budget=budget,
        model_version=model.name,
        prompt_version=PROMPT_VERSION,
        harness_version=HARNESS_VERSION,
    )
    result_fields: dict[str, Any] = {"model_latency_ms": []}
    failures: list[str] = []
    tokens = {"in": 0, "out": 0}
    model_calls = 0
    final_text: str | None = None

    def checkpoint(phase: AgentPhase | None = None) -> None:
        if phase:
            state.phase = phase
        state.usage.elapsed_seconds = time.monotonic() - started
        state.usage.tokens = tokens["in"] + tokens["out"]
        state.checkpoint_version += 1

    def model_call(span_name: str, fn) -> ModelTurn:
        nonlocal model_calls
        if model_budget is not None:
            model_budget.authorize()
        with tracer.span(span_name, metadata={"model": model.name}) as span:
            turn: ModelTurn = fn()
            span.update(
                output={
                    "tool_calls": [c.name for c in turn.tool_calls],
                    "input_tokens": turn.input_tokens,
                    "output_tokens": turn.output_tokens,
                    "latency_ms": round(turn.latency_ms, 1),
                }
            )
        if model_budget is not None:
            model_budget.record(turn)
        model_calls += 1
        tokens["in"] += turn.input_tokens
        tokens["out"] += turn.output_tokens
        result_fields["model_latency_ms"].append(turn.latency_ms)
        state.usage.reasoning_steps += 1
        checkpoint()
        return turn

    stop: StopReason | None = None
    remediation_turn_used = False

    def drafting_done() -> bool:
        nonlocal remediation_turn_used
        drafts = [d for d in session.drafts.values() if d.authored_by != "harness-fallback"]
        if not drafts:
            return False
        if drafts[-1].finding.status.value != "NOT_SATISFIED" or session.remediation_drafts:
            return True
        if remediation_turn_used:
            return True  # one extra turn was allowed for the remediation draft
        remediation_turn_used = True
        return False

    with tracer.span(
        "uc1.agent.run",
        input={"case_id": case.case_id, "control_id": control_id},
        metadata={"model": model.name, "prompt_version": PROMPT_VERSION,
                  "harness_version": HARNESS_VERSION},
    ) as run_span:  # fmt: skip
        checkpoint(AgentPhase.SCOPE_AUTHORIZATION)
        try:
            require(
                session.context.principal,
                Action.READ_EVIDENCE,
                tenant_id=case.tenant_id,
                case_id=case.case_id,
            )
        except AuthorizationError:
            stop = StopReason.GUARDRAIL_DENIED
            failures.append("SCOPE_DENIED")

        turn: ModelTurn | None = None
        if stop is None:
            try:
                task = build_task(case.case_id, case.scope.system_id, control_id)
                turn = model_call(
                    "agent.model_call", lambda: model.start(INSTRUCTIONS, task, tool_specs())
                )
            except ModelBudgetExceeded:
                stop = StopReason.BUDGET_TOKENS
                failures.append("GLOBAL_BUDGET_EXHAUSTED")

        while stop is None and turn is not None:
            if not turn.tool_calls:
                final_text = turn.text
                stop = StopReason.COMPLETED
                break
            outputs: list[tuple[str, str]] = []
            for tc in turn.tool_calls:
                if state.usage.tool_calls >= budget.max_tool_calls:
                    stop = StopReason.BUDGET_TOOL_CALLS
                    break
                parsed = _parse_args(tc.arguments)
                with tracer.span(f"agent.tool.{tc.name}") as tool_span:
                    if isinstance(parsed, str):
                        tool_result = execute_tool(session, tc.name, {"_invalid_json": parsed})
                    else:
                        tool_result = execute_tool(session, tc.name, parsed)
                    tool_span.update(
                        input=session.calls[-1].arguments,
                        output={
                            "status": tool_result.status.value,
                            "error_code": tool_result.error.code if tool_result.error else None,
                        },
                    )
                state.usage.tool_calls += 1
                state.tool_call_ids.append(tool_result.tool_call_id)
                checkpoint(PHASE_FOR_TOOL.get(tc.name))
                payload = json.dumps(tool_result.model_dump(mode="json"), default=str)
                outputs.append((tc.call_id, payload[:MAX_TOOL_OUTPUT_CHARS]))
            if stop is not None:
                break
            if drafting_done():
                stop = StopReason.COMPLETED
                break
            exhausted = budget_stop_reason(state.usage, budget)
            if exhausted is not None:
                stop = exhausted
                break
            try:
                turn = model_call("agent.model_call", lambda o=outputs: model.respond(o))
            except ModelBudgetExceeded:
                stop = StopReason.BUDGET_TOKENS
                failures.append("GLOBAL_BUDGET_EXHAUSTED")
                break

        # --- Safe completion and submission (deterministic) -------------------------------
        agent_drafts = [d for d in session.drafts.values() if d.authored_by != "harness-fallback"]
        fallback = False
        if stop is not StopReason.GUARDRAIL_DENIED and not agent_drafts:
            failures.append("NO_AGENT_DRAFT")
            fallback = True
            if control_id not in session.findings:
                execute_tool(session, "validate_evidence", {"control_id": control_id})
            finding = session.findings[control_id]
            create_assessment_draft(
                session,
                CreateAssessmentDraftArgs(
                    control_id=control_id,
                    narrative=(
                        "Harness safe completion: the agent stopped "
                        f"({stop.value if stop else 'unknown'}) before drafting. "
                        "The deterministic rules result is recorded for review."
                    ),
                    cited_evidence_ids=finding.supporting_evidence_ids,
                    idempotency_key=f"fallback-{case.case_id}",
                ),
                authored_by="harness-fallback",
            )
        draft = list(session.drafts.values())[-1] if session.drafts else None
        if draft is not None:
            submitted = apply_review_action(
                draft.approval, ReviewAction.SUBMIT, session.context, session.audit
            )
            draft = draft.model_copy(update={"approval": submitted})
            session.drafts[draft.idempotency_key] = draft
            state.finding_ids.append(draft.finding.finding_id)
            checkpoint(AgentPhase.HUMAN_REVIEW)

        codes = [c.error_code for c in session.calls if c.error_code]
        failures += sorted({f"TOOL_{c}" for c in codes})
        if stop is not None and stop.value.startswith("BUDGET"):
            failures.append(f"STOP_{stop.value}")
        state.stop_reason = stop
        state.evidence_ids = sorted(session.collected)
        run_span.update(
            output={
                "status": draft.finding.status.value if draft else None,
                "review_state": draft.approval.state.value if draft else None,
                "stop_reason": stop.value if stop else None,
                "fallback": fallback,
                "tokens": tokens["in"] + tokens["out"],
                "tool_calls": state.usage.tool_calls,
            }
        )

    return AgentRunResult(
        case_id=case.case_id,
        control_id=control_id,
        model=model.name,
        state=state,
        draft=draft,
        remediation_drafts=list(session.remediation_drafts.values()),
        tool_calls=[
            ToolCallLog(
                tool=c.tool, status=c.status, error_code=c.error_code, arguments=c.arguments
            )
            for c in session.calls
        ],
        model_calls=model_calls,
        input_tokens=tokens["in"],
        output_tokens=tokens["out"],
        model_latency_ms=result_fields["model_latency_ms"],
        elapsed_s=time.monotonic() - started,
        stop_reason=stop or StopReason.ERROR,
        fallback_used=fallback,
        failure_codes=failures,
        final_text=final_text,
    )

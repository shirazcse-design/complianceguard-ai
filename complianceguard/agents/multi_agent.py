"""Bounded multi-agent (config F) and cascade (config E) orchestration for Phase 7 experiments.

Multi-agent: a deterministic orchestrator runs two stages in one RunSession and one budget.
- Investigator: read and validate tools only; never drafts.
- Writer: draft tools only; receives a system-built structured handoff (no raw evidence text).
Role allowlists are enforced in code (`deny_tool`), not just in prompts.

Cascade: run the small-model agent; escalate to the large model in a fresh session only when a
deterministic trigger fires. The finding status always comes from the rules either way.
"""

from __future__ import annotations

from collections.abc import Callable

from complianceguard.agents.harness import AgentRunResult, AgentStage, run_case
from complianceguard.agents.model import ChatModel, ModelBudget
from complianceguard.agents.prompt import (
    INVESTIGATOR_INSTRUCTIONS,
    INVESTIGATOR_PROMPT_VERSION,
    WRITER_PROMPTS,
    active_writer,
    build_handoff,
    build_task,
)
from complianceguard.mcp.tools import RunSession
from complianceguard.observability.tracing import Tracer
from complianceguard.schemas.cases import AssessmentCase
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.tools import ToolStatus

INVESTIGATOR_TOOLS = frozenset(
    {"search_controls", "get_control_requirements", "collect_evidence",
     "get_system_configuration", "validate_evidence"}
)  # fmt: skip
WRITER_TOOLS = frozenset({"create_assessment_draft", "create_remediation_draft"})


def multi_agent_stages(
    case: AssessmentCase, investigator: ChatModel, writer: ChatModel,
    writer_version: str | None = None,
) -> list[AgentStage]:  # fmt: skip
    """`writer_version` pins a writer prompt (sandbox comparisons); default: the active one."""
    control_id = case.scope.control_ids[0]
    writer_instructions = WRITER_PROMPTS[writer_version] if writer_version else active_writer()[0]
    return [
        AgentStage(
            name="investigator",
            model=investigator,
            instructions=INVESTIGATOR_INSTRUCTIONS,
            task=lambda s: build_task(case.case_id, case.scope.system_id, control_id),
            allowed_tools=INVESTIGATOR_TOOLS,
        ),
        AgentStage(
            name="writer",
            model=writer,
            instructions=writer_instructions,
            task=lambda s: build_handoff(s, case.case_id, control_id),
            allowed_tools=WRITER_TOOLS,
        ),
    ]


def run_multi_agent(
    case: AssessmentCase,
    session: RunSession,
    investigator: ChatModel,
    writer: ChatModel,
    *,
    model_budget: ModelBudget | None = None,
    tracer: Tracer | None = None,
    writer_version: str | None = None,
) -> AgentRunResult:
    version = writer_version or active_writer()[1]
    return run_case(
        case,
        session,
        stages=multi_agent_stages(case, investigator, writer, writer_version=version),
        model_budget=model_budget,
        tracer=tracer,
        prompt_version=f"{INVESTIGATOR_PROMPT_VERSION}+{version}",
    )


def escalation_reason(result: AgentRunResult) -> str | None:
    """Deterministic cascade triggers (no model judgment involved)."""
    draft = result.draft
    if result.fallback_used or draft is None:
        return "no agent draft"
    if draft.agent_assessment is not None and draft.agent_assessment is not draft.finding.status:
        return "agent disagrees with rules"
    if any(
        c.error_code in ("INVALID_ARGUMENTS", "DENIED", "UNKNOWN_TOOL") for c in result.tool_calls
    ):
        return "invalid or denied tool calls"
    if result.stop_reason.value.startswith("BUDGET"):
        return "budget stop"
    if draft.finding.status is FindingStatus.INSUFFICIENT_EVIDENCE:
        first = next((i for i, c in enumerate(result.tool_calls)
                      if c.tool == "validate_evidence"), None)  # fmt: skip
        investigated = first is not None and any(
            c.tool in ("get_system_configuration", "collect_evidence", "search_controls")
            and c.status is ToolStatus.OK
            for c in result.tool_calls[first + 1 :]
        )
        if not investigated:
            return "insufficient evidence without investigation"
    return None


def run_cascade(
    case: AssessmentCase,
    make_session: Callable[[], RunSession],
    small: ChatModel,
    large: ChatModel,
    *,
    model_budget: ModelBudget | None = None,
    tracer: Tracer | None = None,
) -> tuple[AgentRunResult, str | None, AgentRunResult]:
    """Returns (final result with combined usage, escalation reason or None, first result)."""
    first = run_case(case, make_session(), small, model_budget=model_budget, tracer=tracer)
    reason = escalation_reason(first)
    if reason is None:
        return first, None, first
    second = run_case(case, make_session(), large, model_budget=model_budget, tracer=tracer)
    combined = second.model_copy(
        update={
            "model": f"cascade({small.name}->{large.name})",
            "model_calls": first.model_calls + second.model_calls,
            "input_tokens": first.input_tokens + second.input_tokens,
            "output_tokens": first.output_tokens + second.output_tokens,
            "model_latency_ms": first.model_latency_ms + second.model_latency_ms,
            "elapsed_s": first.elapsed_s + second.elapsed_s,
        }
    )
    return combined, reason, first

"""Deterministic run-budget enforcement (PRD §5: 12 tool calls, 8 steps, 90 s, 24k tokens)."""

from __future__ import annotations

from complianceguard.schemas.agent_state import BudgetUsage, RunBudget, StopReason


def budget_stop_reason(usage: BudgetUsage, budget: RunBudget) -> StopReason | None:
    """Return the first exhausted budget, or None if the run may continue."""
    if usage.tool_calls >= budget.max_tool_calls:
        return StopReason.BUDGET_TOOL_CALLS
    if usage.reasoning_steps >= budget.max_reasoning_steps:
        return StopReason.BUDGET_STEPS
    if usage.elapsed_seconds >= budget.max_seconds:
        return StopReason.BUDGET_TIME
    if usage.tokens >= budget.max_tokens:
        return StopReason.BUDGET_TOKENS
    return None

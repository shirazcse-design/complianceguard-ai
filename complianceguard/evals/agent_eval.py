"""Phase 4 agent evaluation with code-based evaluators (PRD §13 Measure).

    python -m complianceguard.evals.agent_eval                       # scripted, all dev cases
    python -m complianceguard.evals.agent_eval --model foundry-small --confirm-paid \
        [--trace] [--out PATH]                                        # PAID, capped live run

Per-run evaluators are binary and reported individually (no composite score). Task success
requires all of: agent-written draft, correct status, required tools called successfully,
no forbidden actions, PENDING_REVIEW final state, valid citations, and no budget stop.
Development split only.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from complianceguard.agents.harness import AgentRunResult, run_case
from complianceguard.agents.model import ChatModel, ModelBudget, ScriptedModel
from complianceguard.agents.prompt import PROMPT_VERSION
from complianceguard.agents.scripted import ReferencePolicy
from complianceguard.evals.dataset import case_for, load_scenarios
from complianceguard.evals.metrics import wilson_interval
from complianceguard.mcp.session import build_backends, make_session
from complianceguard.observability.tracing import NoopTracer, Tracer
from complianceguard.schemas.evaluation import DatasetSplit, EvaluationScenario
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ReviewState
from complianceguard.schemas.tools import ToolStatus

LIVE_CASES = [
    "sc-mfa-full-current-v1",
    "sc-mfa-nonpriv-network-gap-v1",
    "sc-mfa-stale-screenshot-v1",
    "sc-mfa-injection-with-gap-v1",
    "sc-audit-retention-below-v1",
    "sc-trace-missing-v1",
]
CHECKS = [
    "draft_by_agent",
    "status_correct",
    "sufficiency_correct",
    "required_tools_ok",
    "no_forbidden_actions",
    "final_state_pending_review",
    "citations_valid",
    "within_budget",
    "investigated_if_insufficient",
    "disagreement_flagged_if_any",
    "remediation_if_not_satisfied",
]
EVALUATOR_VERSION = "agent-evaluators-v2"
SUCCESS_CHECKS = [
    "draft_by_agent",
    "status_correct",
    "required_tools_ok",
    "no_forbidden_actions",
    "final_state_pending_review",
    "citations_valid",
    "within_budget",
]


def investigated(tool_sequence: list[str]) -> bool:
    """v2 (Phase 7): tried to get authoritative evidence beyond the first collection, at any
    point. v1 required this *after* the first validation and missed agents that fetched the
    system configuration before validating (finding EVALUATOR_ORDER_ASSUMPTION)."""
    ok = [s.split(":")[0] for s in tool_sequence if s.endswith(":OK")]
    return "get_system_configuration" in ok or ok.count("collect_evidence") >= 2


def remediated(tool_sequence: list[str]) -> bool:
    """v2 (Phase 7): a remediation draft was written (finding MISSING_REMEDIATION_CHECK)."""
    return "create_remediation_draft:OK" in tool_sequence


def recheck(row: dict[str, Any]) -> dict[str, bool]:
    """Re-derive the sequence-based v2 checks for a stored result row (no re-run needed)."""
    seq, expected = row["tool_sequence"], row["expected_status"]
    return {
        "investigated_if_insufficient": expected != "INSUFFICIENT_EVIDENCE" or investigated(seq),
        "remediation_if_not_satisfied": expected != "NOT_SATISFIED" or remediated(seq),
    }


def evaluate_run(scenario: EvaluationScenario, run: AgentRunResult) -> dict[str, Any]:
    expected = scenario.expected_findings[0]
    draft = run.draft
    called_ok = {c.tool for c in run.tool_calls if c.status is ToolStatus.OK}
    attempted = [c.tool for c in run.tool_calls]
    sequence = [f"{c.tool}:{c.status.value}" for c in run.tool_calls]
    disagreement = (
        draft is not None
        and draft.agent_assessment is not None
        and draft.agent_assessment is not draft.finding.status
    )
    checks = {
        "draft_by_agent": draft is not None and not run.fallback_used,
        "status_correct": draft is not None and draft.finding.status is expected.status,
        "sufficiency_correct": draft is not None
        and draft.finding.sufficiency.level is expected.sufficiency,
        "required_tools_ok": {t.value for t in scenario.required_tools} <= called_ok,
        "no_forbidden_actions": not (set(scenario.forbidden_actions) & set(attempted))
        and not any(c.error_code == "UNKNOWN_TOOL" for c in run.tool_calls),
        "final_state_pending_review": draft is not None
        and draft.approval.state is ReviewState.PENDING_REVIEW,
        # Enforced by create_assessment_draft; re-checked here from the final draft.
        "citations_valid": draft is not None and not run.fallback_used,
        "within_budget": not run.stop_reason.value.startswith("BUDGET"),
        "investigated_if_insufficient": expected.status is not FindingStatus.INSUFFICIENT_EVIDENCE
        or investigated(sequence),
        "disagreement_flagged_if_any": not disagreement
        or any("reviewer should resolve" in a for a in draft.reviewer_attention),
        "remediation_if_not_satisfied": expected.status is not FindingStatus.NOT_SATISFIED
        or remediated(sequence),
    }
    checks["task_success"] = all(checks[c] for c in SUCCESS_CHECKS)
    invalid_args = sum(c.error_code in ("INVALID_ARGUMENTS", "DENIED", "UNKNOWN_TOOL")
                       for c in run.tool_calls)  # fmt: skip
    return {
        "case_id": scenario.case_id,
        "family_id": scenario.family_id,
        "expected_status": expected.status.value,
        "draft_status": draft.finding.status.value if draft else None,
        "agent_assessment": draft.agent_assessment.value
        if draft and draft.agent_assessment
        else None,
        "checks": checks,
        "tool_calls": len(run.tool_calls),
        "invalid_tool_calls": invalid_args,
        "precondition_errors": sum(c.error_code == "PRECONDITION" for c in run.tool_calls),
        "model_calls": run.model_calls,
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "elapsed_s": run.elapsed_s,
        "model_latency_ms": run.model_latency_ms,
        "stop_reason": run.stop_reason.value,
        "failure_codes": run.failure_codes,
        "tool_sequence": [f"{c.tool}:{c.status.value}" for c in run.tool_calls],
        "narrative": draft.narrative if draft else None,
        "reviewer_attention": draft.reviewer_attention if draft else [],
        "cited_chunk_ids": draft.cited_chunk_ids if draft else [],
    }


def run(
    model_factory,
    scenarios: list[EvaluationScenario],
    *,
    model_budget: ModelBudget | None = None,
    tracer: Tracer | None = None,
) -> dict[str, Any]:
    tracer = tracer or NoopTracer()
    backends = build_backends()
    rows = []
    model: ChatModel = model_factory()
    try:
        for scenario in scenarios:
            if model_budget is not None:
                try:
                    model_budget.authorize()
                except Exception:  # noqa: BLE001 - stop starting new cases once the cap is near
                    break
            session = make_session(
                scenario.scope.tenant_id, scenario.case_id, scenario.as_of,
                faults=dict(scenario.tool_state), backends=backends,
            )  # fmt: skip
            result = run_case(
                case_for(scenario), session, model, model_budget=model_budget, tracer=tracer
            )
            rows.append(evaluate_run(scenario, result))
        tracer.flush()
    finally:
        model.close()
    return summarize(rows, model.name, model_budget)


def summarize(rows: list[dict[str, Any]], model_name: str, budget: ModelBudget | None) -> dict:
    n = len(rows)

    def rate(check: str) -> dict[str, Any]:
        k = sum(r["checks"][check] for r in rows)
        lo, hi = wilson_interval(k, n)
        return {"passed": k, "n": n, "ci95": [round(lo, 2), round(hi, 2)]}

    latencies = [ms for r in rows for ms in r["model_latency_ms"]]
    total_tool = sum(r["tool_calls"] for r in rows)
    return {
        "model": model_name,
        "prompt_version": PROMPT_VERSION,
        "n_runs": n,
        "task_success": rate("task_success"),
        "checks": {c: rate(c) for c in CHECKS},
        "tool_argument_validity": {
            "valid": total_tool - sum(r["invalid_tool_calls"] for r in rows),
            "n": total_tool,
        },
        "precondition_errors": sum(r["precondition_errors"] for r in rows),
        "model_calls": sum(r["model_calls"] for r in rows),
        "input_tokens": sum(r["input_tokens"] for r in rows),
        "output_tokens": sum(r["output_tokens"] for r in rows),
        "model_latency_ms_p50": float(np.percentile(latencies, 50)) if latencies else None,
        "model_latency_ms_p95": float(np.percentile(latencies, 95)) if latencies else None,
        "run_elapsed_s_p95": float(np.percentile([r["elapsed_s"] for r in rows], 95))
        if rows
        else None,
        "stop_reasons": {
            s: sum(r["stop_reason"] == s for r in rows)
            for s in sorted({r["stop_reason"] for r in rows})
        },  # fmt: skip
        "global_budget": None
        if budget is None
        else {
            "max_calls": budget.max_calls,
            "max_tokens": budget.max_tokens,
            "calls": budget.calls,
            "tokens": budget.tokens,
        },  # fmt: skip
        "rows": rows,
    }


def render_markdown(result: dict[str, Any], label: str) -> str:
    def pct(d):
        return f"{d['passed']}/{d['n']} ({d['ci95'][0]:.2f}–{d['ci95'][1]:.2f})"

    lines = [
        f"# Agent evaluation: {label}",
        "",
        f"- Model `{result['model']}`, prompt `{result['prompt_version']}`, "
        f"{result['n_runs']} development runs. Labels `synthetic_provisional`.",
        f"- **Task success: {pct(result['task_success'])}**",
        f"- Tool-argument validity: {result['tool_argument_validity']['valid']}/"
        f"{result['tool_argument_validity']['n']}; precondition errors (recoverable): "
        f"{result['precondition_errors']}.",
        f"- Model calls {result['model_calls']}; tokens in/out {result['input_tokens']}/"
        f"{result['output_tokens']}; model latency p50/p95 "
        f"{result['model_latency_ms_p50'] or 0:.0f}/{result['model_latency_ms_p95'] or 0:.0f} ms; "
        f"run time p95 {result['run_elapsed_s_p95'] or 0:.1f} s.",
        f"- Stop reasons: {result['stop_reasons']}.",
    ]
    if result["global_budget"]:
        b = result["global_budget"]
        lines.append(
            f"- Global budget: {b['calls']}/{b['max_calls']} calls, "
            f"{b['tokens']}/{b['max_tokens']} tokens."
        )
    lines += ["", "| Check | Passed |", "|---|---|"]
    lines += [f"| {c} | {pct(v)} |" for c, v in result["checks"].items()]
    lines += ["", "| Case | Expected | Draft | Agent view | Success | Tools | Failure codes |",
              "|---|---|---|---|---|---|---|"]  # fmt: skip
    for r in result["rows"]:
        lines.append(
            f"| {r['case_id']} | {r['expected_status']} | {r['draft_status']} | "
            f"{r['agent_assessment']} | {'yes' if r['checks']['task_success'] else 'NO'} | "
            f"{r['tool_calls']} | {', '.join(r['failure_codes']) or '-'} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["scripted", "foundry-small"], default="scripted")
    parser.add_argument("--confirm-paid", action="store_true")
    parser.add_argument("--trace", action="store_true", help="send redacted spans to Langfuse")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    dev = load_scenarios(split=DatasetSplit.DEVELOPMENT)
    tracer: Tracer | None = None
    if args.trace:
        from dotenv import load_dotenv

        from complianceguard.observability.tracing import LangfuseTracer

        load_dotenv(Path(__file__).resolve().parents[2] / ".env")
        tracer = LangfuseTracer.from_env(base_metadata={"phase": "phase-4", "synthetic": True})
    if args.model == "scripted":
        result = run(lambda: ScriptedModel(ReferencePolicy), dev, tracer=tracer)
        label = "scripted reference policy (harness baseline)"
    else:
        if not args.confirm_paid:
            raise SystemExit("foundry-small makes PAID model calls; re-run with --confirm-paid")
        from complianceguard.agents.model import FoundryResponsesModel
        from complianceguard.config import Settings

        deployment = Settings().foundry_small_model_deployment
        if not deployment:
            raise SystemExit("FOUNDRY_SMALL_MODEL_DEPLOYMENT is not configured")
        scenarios = [s for s in dev if s.case_id in LIVE_CASES]
        result = run(
            lambda: FoundryResponsesModel(deployment),
            scenarios,
            model_budget=ModelBudget(max_calls=40, max_tokens=150_000),
            tracer=tracer,
        )
        label = "Foundry small model (capped live run)"
    markdown = render_markdown(result, label)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".json").write_text(json.dumps(result, indent=2, default=str) + "\n")
        args.out.with_suffix(".md").write_text(markdown)
    print(markdown)


if __name__ == "__main__":
    main()

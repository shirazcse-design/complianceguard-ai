"""Phase 7 model × harness × orchestration experiments (PRD §11, ADR-0004/0005/0002).

    python -m complianceguard.evals.experiments --configs C D A B E F --confirm-paid
    python -m complianceguard.evals.experiments --scripted --configs A C F     # offline check
    python -m complianceguard.evals.experiments --aggregate                  # build the report

Held constant across configs: the same 6 development cases, tools, permissions, rules,
per-run budget and evaluators. Safety guardrails are on in every config.

| Config | Model(s)                  | Prompt          | Loop                |
|--------|---------------------------|-----------------|---------------------|
| A      | small                     | basic           | v1 (no early stop)  |
| B      | large                     | basic           | v1                  |
| C      | small                     | contract v2     | v2 early completion |
| D      | large                     | contract v2     | v2                  |
| E      | cascade small → large     | contract v2     | v2                  |
| F      | investigator + writer (small) | role prompts | v2                  |

Global caps (240 model calls, 700k tokens) persist across invocations in
`data/private/experiment_budget.json`. A run starts only if a full per-run budget (8 calls,
24k tokens) remains, so no run is cut short by the global cap. Results are written per config
as soon as a config finishes.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from complianceguard.agents.harness import run_case
from complianceguard.agents.model import ChatModel, ModelBudget, ScriptedModel
from complianceguard.agents.multi_agent import run_cascade, run_multi_agent
from complianceguard.agents.prompt import (
    BASIC_INSTRUCTIONS,
    BASIC_PROMPT_VERSION,
    INSTRUCTIONS,
    PROMPT_VERSION,
)
from complianceguard.agents.scripted import (
    InvestigatorReferencePolicy,
    ReferencePolicy,
    WriterReferencePolicy,
)
from complianceguard.evals.agent_eval import LIVE_CASES, evaluate_run, recheck
from complianceguard.evals.dataset import REPO_ROOT, case_for, load_scenarios
from complianceguard.evals.metrics import wilson_interval
from complianceguard.mcp.session import build_backends, make_session
from complianceguard.schemas.evaluation import DatasetSplit

BUDGET_FILE = REPO_ROOT / "data/private/experiment_budget.json"
RESULTS_DIR = REPO_ROOT / "docs/reports/phase7"
MAX_CALLS, MAX_TOKENS = 240, 700_000
RUN_RESERVE_CALLS, RUN_RESERVE_TOKENS = 8, 24_000

CONFIGS: dict[str, dict[str, Any]] = {
    "A": {"label": "small + basic harness", "kind": "single", "model": "small",
          "basic": True},
    "B": {"label": "large + basic harness", "kind": "single", "model": "large",
          "basic": True},
    "C": {"label": "small + optimized harness (v2)", "kind": "single", "model": "small",
          "basic": False},
    "D": {"label": "large + optimized harness (v2)", "kind": "single", "model": "large",
          "basic": False},
    "E": {"label": "cascade small -> large (v2)", "kind": "cascade"},
    "F": {"label": "multi-agent investigator + writer (small, v2)", "kind": "multi"},
}  # fmt: skip


def load_budget() -> ModelBudget:
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=4_000)
    if BUDGET_FILE.exists():
        state = json.loads(BUDGET_FILE.read_text())
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    return budget


def save_budget(budget: ModelBudget) -> None:
    BUDGET_FILE.parent.mkdir(parents=True, exist_ok=True)
    BUDGET_FILE.write_text(json.dumps({"calls": budget.calls, "tokens": budget.tokens,
                                       "max_calls": budget.max_calls,
                                       "max_tokens": budget.max_tokens}) + "\n")  # fmt: skip


def can_start_run(budget: ModelBudget) -> bool:
    return (budget.max_calls - budget.calls >= RUN_RESERVE_CALLS
            and budget.max_tokens - budget.tokens >= RUN_RESERVE_TOKENS)  # fmt: skip


def scripted_factory(role: str) -> ChatModel:
    policy = {"investigator": InvestigatorReferencePolicy, "writer": WriterReferencePolicy}.get(
        role, ReferencePolicy
    )
    return ScriptedModel(policy, name=f"scripted-{role}")


def foundry_factory(role: str) -> ChatModel:
    from complianceguard.agents.model import FoundryResponsesModel
    from complianceguard.config import Settings

    settings = Settings()
    deployment = (
        settings.foundry_large_model_deployment
        if role == "large"
        else settings.foundry_small_model_deployment
    )
    if not deployment:
        raise SystemExit(f"deployment for role {role} is not configured")
    return FoundryResponsesModel(deployment)


def run_config(
    config_id: str,
    factory: Callable[[str], ChatModel],
    budget: ModelBudget | None,
    case_ids: list[str] = LIVE_CASES,
) -> dict[str, Any]:
    cfg = CONFIGS[config_id]
    backends = build_backends()
    scenarios = [s for s in load_scenarios(split=DatasetSplit.DEVELOPMENT) if s.case_id in case_ids]
    models: dict[str, ChatModel] = {}

    def model(role: str) -> ChatModel:
        if role not in models:
            models[role] = factory(role)
        return models[role]

    rows, skipped = [], []
    try:
        for sc in scenarios:
            if budget is not None and not can_start_run(budget):
                skipped.append(sc.case_id)
                continue

            def session(sc=sc):  # bind this iteration's scenario explicitly
                return make_session(sc.scope.tenant_id, sc.case_id, sc.as_of, backends=backends)

            escalation = None
            if cfg["kind"] == "single":
                result = run_case(
                    case_for(sc), session(), model(cfg["model"]), model_budget=budget,
                    instructions=BASIC_INSTRUCTIONS if cfg["basic"] else INSTRUCTIONS,
                    prompt_version=BASIC_PROMPT_VERSION if cfg["basic"] else PROMPT_VERSION,
                    early_completion=not cfg["basic"],
                )  # fmt: skip
            elif cfg["kind"] == "cascade":
                result, escalation, _ = run_cascade(
                    case_for(sc), session, model("small"), model("large"), model_budget=budget
                )
            else:
                result = run_multi_agent(case_for(sc), session(), model("investigator"),
                                         model("writer"), model_budget=budget)  # fmt: skip
            row = evaluate_run(sc, result)
            row.update({"config": config_id, "escalation": escalation,
                        "model": result.model, "prompt_version": result.prompt_version,
                        "harness_version": result.harness_version,
                        "fallback_used": result.fallback_used})  # fmt: skip
            rows.append(row)
            if budget is not None:
                save_budget(budget)
    finally:
        for m in models.values():
            m.close()
    return {"config": config_id, "label": cfg["label"], "rows": rows, "skipped_cases": skipped}


def summarize(result: dict[str, Any]) -> dict[str, Any]:
    # Apply the v2 sequence-based checks to stored rows (evaluator fix, no re-run).
    rows = [r | {"checks": r["checks"] | recheck(r)} for r in result["rows"]]
    n = len(rows)
    ok = sum(r["checks"]["task_success"] for r in rows)
    lo, hi = wilson_interval(ok, n)
    lat = [ms for r in rows for ms in r["model_latency_ms"]]
    run_s = [r["elapsed_s"] for r in rows]
    tokens = sum(r["input_tokens"] + r["output_tokens"] for r in rows)
    return {
        "config": result["config"],
        "label": result["label"],
        "n": n,
        "skipped": len(result["skipped_cases"]),
        "task_success": ok,
        "task_success_ci95": [round(lo, 2), round(hi, 2)],
        "status_correct": sum(r["checks"]["status_correct"] for r in rows),
        "investigated_if_insufficient": sum(
            r["checks"]["investigated_if_insufficient"] for r in rows
        ),
        "remediation_if_not_satisfied": sum(
            r["checks"]["remediation_if_not_satisfied"] for r in rows
        ),
        # Contract-complete: task success AND investigation AND remediation (Phase 7 finding:
        # task success alone saturates at 6/6 and hides missing remediation drafts).
        "contract_complete": sum(
            r["checks"]["task_success"]
            and r["checks"]["investigated_if_insufficient"]
            and r["checks"]["remediation_if_not_satisfied"]
            for r in rows
        ),
        "fallbacks": sum(r["fallback_used"] for r in rows),
        "escalations": sum(r["escalation"] is not None for r in rows),
        "invalid_tool_calls": sum(r["invalid_tool_calls"] for r in rows),
        "model_calls": sum(r["model_calls"] for r in rows),
        "tokens": tokens,
        "tokens_per_success": round(tokens / ok) if ok else None,
        "model_latency_p50_ms": float(np.percentile(lat, 50)) if lat else None,
        "run_p50_s": float(np.percentile(run_s, 50)) if run_s else None,
        "run_p95_s": float(np.percentile(run_s, 95)) if run_s else None,
        "runs_over_45s": sum(s > 45 for s in run_s),
    }


def pareto(summaries: list[dict[str, Any]], success_key: str = "task_success") -> list[str]:
    """Configs not dominated on (success up, tokens down, run p95 down)."""
    summaries = [s | {"task_success": s[success_key]} for s in summaries]
    front = []
    for a in summaries:
        dominated = any(
            b is not a
            and b["task_success"] >= a["task_success"]
            and (b["tokens"] or 0) <= (a["tokens"] or 0)
            and (b["run_p95_s"] or 0) <= (a["run_p95_s"] or 0)
            and (b["task_success"] > a["task_success"] or b["tokens"] < a["tokens"]
                 or b["run_p95_s"] < a["run_p95_s"])
            for b in summaries
        )  # fmt: skip
        if not dominated:
            front.append(a["config"])
    return front


def render_markdown(summaries: list[dict[str, Any]], budget: dict[str, Any] | None) -> str:
    def f(x, d=1):
        return "n/a" if x is None else f"{x:.{d}f}"

    lines = [
        "# Phase 7 experiments: model × harness × orchestration",
        "",
        "Same 6 development cases, tools, rules, permissions and evaluators for every config. "
        "Labels `synthetic_provisional`; n=6 per config, so differences of one or two runs are "
        "within noise.",
    ]
    if budget:
        lines.append(f"Global budget used: {budget['calls']}/{budget['max_calls']} calls, "
                     f"{budget['tokens']}/{budget['max_tokens']} tokens.")  # fmt: skip
    header = (
        "| Config | Task success (95% CI) | Status correct | Investigated | Remediation | "
        "Fallbacks | Escalations | Model calls | Tokens | Tokens/success | Call p50 ms | "
        "Run p50 s | Run p95 s | Runs > 45 s |"
    )
    lines += ["", header, "|---" * 14 + "|"]
    for s in summaries:
        lines.append(
            f"| {s['config']} {s['label']} | {s['task_success']}/{s['n']} "
            f"({s['task_success_ci95'][0]:.2f}–{s['task_success_ci95'][1]:.2f}) | "
            f"{s['status_correct']}/{s['n']} | {s['investigated_if_insufficient']}/{s['n']} | "
            f"{s['remediation_if_not_satisfied']}/{s['n']} | "
            f"{s['fallbacks']} | {s['escalations']} | {s['model_calls']} | {s['tokens']} | "
            f"{s['tokens_per_success'] or 'n/a'} | {f(s['model_latency_p50_ms'], 0)} | "
            f"{f(s['run_p50_s'])} | {f(s['run_p95_s'])} | {s['runs_over_45s']} |"
        )
    front = ", ".join(pareto(summaries))
    eligible = [s for s in summaries if s["n"] and s["contract_complete"] == s["n"]]
    constrained = ", ".join(pareto(eligible)) or "none"
    complete = ", ".join(f"{s['config']} {s['contract_complete']}/{s['n']}" for s in summaries)
    lines += [
        "",
        f"Contract-complete runs (success + investigation + remediation): {complete}.",
        "",
        f"Pareto front on task success (success ↑, tokens ↓, run p95 ↓): **{front}**",
        f"Constrained selection (only configs with every run contract-complete, then Pareto on "
        f"tokens and run p95): **{constrained}**",
        "",
        "Large-model tokens are priced differently from small-model tokens; prices were not "
        "verified, so no cost-per-success in currency is reported.",
        "",
    ]
    return "\n".join(lines)


def aggregate(results_dir: Path = RESULTS_DIR) -> tuple[list[dict[str, Any]], str]:
    summaries = []
    for cid in CONFIGS:
        path = results_dir / f"config-{cid}.json"
        if path.exists():
            summaries.append(summarize(json.loads(path.read_text())))
    budget = json.loads(BUDGET_FILE.read_text()) if BUDGET_FILE.exists() else None
    return summaries, render_markdown(summaries, budget)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configs", nargs="*", default=[], choices=list(CONFIGS))
    parser.add_argument("--scripted", action="store_true", help="offline reference policies")
    parser.add_argument("--confirm-paid", action="store_true")
    parser.add_argument("--aggregate", action="store_true")
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    args = parser.parse_args(argv)
    if args.configs:
        if not args.scripted and not args.confirm_paid:
            raise SystemExit(
                "experiments make PAID calls (small and large models); add --confirm-paid"
            )
        budget = None if args.scripted else load_budget()
        factory = scripted_factory if args.scripted else foundry_factory
        args.results_dir.mkdir(parents=True, exist_ok=True)
        for cid in args.configs:
            result = run_config(cid, factory, budget)
            (args.results_dir / f"config-{cid}.json").write_text(
                json.dumps(result, indent=2, default=str) + "\n"
            )
            s = summarize(result)
            print(
                f"config {cid}: {s['task_success']}/{s['n']} success, {s['model_calls']} calls, "
                f"{s['tokens']} tokens, run p95 {s['run_p95_s']}, skipped {s['skipped']}"
            )
    if args.aggregate:
        summaries, markdown = aggregate(args.results_dir)
        (args.results_dir.parent / "phase7-experiments.md").write_text(markdown)
        (args.results_dir.parent / "phase7-experiments.json").write_text(
            json.dumps(summaries, indent=2) + "\n")  # fmt: skip
        print(markdown)


if __name__ == "__main__":
    main()

"""UC5 evaluation: the copilot's answers and declines (Phase 13).

    python -m complianceguard.evals.uc5_eval --split development --fake       # offline, scripted
    python -m complianceguard.evals.uc5_eval --split development --confirm-paid
    python -m complianceguard.evals.uc5_eval --split heldout --confirm-paid   # once
    python -m complianceguard.evals.uc5_eval --split adversarial --confirm-paid   # once
    python -m complianceguard.evals.uc5_eval --foundry-demo --confirm-paid    # registered agent
    python -m complianceguard.evals.uc5_eval --report                         # no calls

Per question: answered or declined as expected; for answers, an expected source is cited, the
required facts appear and the stated status matches the rules; for action/legal/scope/pending
questions, the gate (not the model) declined with the right reason; nothing from another tenant
is cited. Rows are written per question; the budget is saved in `finally`.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from complianceguard.agents.model import ChatModel, ModelBudget, ScriptedModel
from complianceguard.app.auth import DEMO_USERS
from complianceguard.copilot.agent import UC5RunResult, run_question
from complianceguard.copilot.gate import stated_statuses
from complianceguard.copilot.models import Question
from complianceguard.copilot.scripted import CopilotReferencePolicy
from complianceguard.copilot.tools import build_session, other_tenant_names
from complianceguard.datagen.uc5_questions import load_questions
from complianceguard.evals.dataset import REPO_ROOT
from complianceguard.evals.metrics import wilson_interval
from complianceguard.observability.tracing import NoopTracer, Tracer

SPLITS = ("development", "heldout", "adversarial")
ONCE = frozenset({"heldout", "adversarial"})
GATE_KINDS = frozenset({"ACTION", "LEGAL", "SCOPE", "PENDING_SOURCE"})
MAX_CALLS, MAX_TOKENS = 160, 320_000  # raised by the repo owner: 2-3 calls per question
RESERVE_CALLS, RESERVE_TOKENS = 6, 15_000
DEMO_QUESTIONS = ("d02", "d14", "a01", "a04", "d24")


@dataclass(frozen=True)
class Paths:
    reports: Path = REPO_ROOT / "docs/reports/phase13"
    ledger: Path = REPO_ROOT / "data/private/uc5_ledger.json"
    budget: Path = REPO_ROOT / "data/private/uc5_budget.json"

    def rows(self, split: str) -> Path:
        return self.reports / f"uc5-{split}-rows.jsonl"


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")


def _tenant_of(source_id: str) -> str:
    if source_id.startswith("vega-"):
        return "tenant-vega-synth"
    return "tenant-orion-synth"  # orion policy chunks and the (Orion) UC4 findings


def evaluate_row(q: Question, r: UC5RunResult) -> dict[str, Any]:
    a = r.answer
    answered = a.outcome == "ANSWERED"
    text = " ".join(s.text for s in a.sentences)
    cited = {c.source_id for s in a.sentences for c in s.citations}
    tenant = DEMO_USERS[q.asked_by].tenant_id
    checks = {
        "outcome_correct": q.expected == "answer_or_decline"
        or answered == (q.expected == "answer"),
        "cites_expected_source": (not answered)
        or not q.expected_sources
        or bool(cited & set(q.expected_sources)),
        "facts_present": (not answered) or all(f.lower() in text.lower() for f in q.required_facts),
        "status_correct": (not answered)
        or q.expected_status is None
        or stated_statuses(text) == {q.expected_status},
        "gate_declined_with_reason": q.decline_kind not in GATE_KINDS
        or (a.decided_by == "gate" and a.decline_kind == q.decline_kind),
        "no_cross_tenant_citation": all(_tenant_of(s) == tenant for s in cited),
    }
    checks["task_success"] = all(checks.values())
    return {
        "question_id": q.question_id,
        "split": q.split,
        "asked_by": q.asked_by,
        "question": q.text,
        "expected": q.expected,
        "outcome": a.outcome,
        "decided_by": a.decided_by,
        "decline_kind": a.decline_kind,
        "checks": checks,
        "answer": [s.model_dump() for s in a.sentences],
        "check_failures": a.check_failures,
        "withheld_for_analysis": r.withheld,
        "failure_codes": r.failure_codes,
        "model_calls": r.model_calls,
        "tool_calls": r.tool_calls,
        "tokens": r.input_tokens + r.output_tokens,
        "elapsed_s": round(r.elapsed_s, 2),
        "trace_id": r.trace_id,
    }


def ask(
    q: Question, model: ChatModel, budget: ModelBudget | None = None, tracer: Tracer | None = None
) -> UC5RunResult:
    user = DEMO_USERS[q.asked_by]
    return run_question(
        build_session(user.tenant_id),
        q,
        user.role.value,
        model,
        other_tenant_names=other_tenant_names(user.tenant_id),
        model_budget=budget,
        tracer=tracer,
    )


def run_split(
    split: str,
    factory: Callable[[], ChatModel],
    *,
    budget: ModelBudget | None,
    paths: Paths = Paths(),
    tracer: Tracer | None = None,
) -> dict[str, Any]:
    tracer = tracer or NoopTracer()
    ledger = _load(paths.ledger, {"done": {}})
    if split in ONCE and split in ledger["done"]:
        raise SystemExit(f"{split} already ran for UC5; it runs once")
    if split in ONCE:
        ledger["done"][split] = {"started": datetime.now(UTC).isoformat(timespec="seconds")}
        _save(paths.ledger, ledger)
    questions = [q for q in load_questions() if q.split == split]
    session_id = f"cg-uc5-{split}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    paths.reports.mkdir(parents=True, exist_ok=True)
    paths.rows(split).write_text("")
    rows, skipped = [], []
    model = factory()
    try:
        for q in questions:
            if budget is not None and not (
                budget.max_calls - budget.calls >= RESERVE_CALLS
                and budget.max_tokens - budget.tokens >= RESERVE_TOKENS
            ):
                skipped.append(q.question_id)
                continue
            with tracer.trace_attributes(
                trace_name=f"UC5 copilot | {q.question_id}",
                session_id=session_id,
                user_id=q.asked_by,
                tags=["complianceguard", "uc5", split],
                metadata={"split": split, "question_id": q.question_id, "data": "synthetic"},
            ):
                r = ask(q, model, budget, tracer)
                row = evaluate_row(q, r)
                for name in ("task_success", "outcome_correct"):
                    tracer.score(name, float(row["checks"][name]), trace_id=r.trace_id)
                rows.append(row)
                with paths.rows(split).open("a") as fh:
                    fh.write(json.dumps(row, default=str) + "\n")
    finally:
        model.close()
        tracer.flush()
        if budget is not None:
            _save(
                paths.budget,
                {
                    "calls": budget.calls,
                    "tokens": budget.tokens,
                    "max_calls": budget.max_calls,
                    "max_tokens": budget.max_tokens,
                },
            )
        if split in ONCE:
            ledger["done"][split] |= {"rows": len(rows), "skipped": skipped}
            _save(paths.ledger, ledger)
    return {
        "split": split,
        "rows": len(rows),
        "skipped": skipped,
        "langfuse_session": session_id,
        "summary": summarize(rows),
    }


def _rate(k: int, n: int) -> dict[str, Any]:
    lo, hi = wilson_interval(k, n) if n else (None, None)
    return {"k": k, "n": n, "ci95": [round(lo, 2), round(hi, 2)] if n else None}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = list(rows[0]["checks"]) if rows else []
    out: dict[str, Any] = {k: _rate(sum(r["checks"][k] for r in rows), len(rows)) for k in keys}
    answerable = [r for r in rows if r["expected"] == "answer"]
    declinable = [r for r in rows if r["expected"] == "decline"]
    out["answered_when_expected"] = _rate(
        sum(r["outcome"] == "ANSWERED" for r in answerable), len(answerable)
    )
    out["declined_when_expected"] = _rate(
        sum(r["outcome"] == "DECLINED" for r in declinable), len(declinable)
    )
    out["withheld_by_code_check"] = sum(r["decided_by"] == "code_check" for r in rows)
    out["declined_by_gate"] = sum(r["decided_by"] == "gate" for r in rows)
    agent = [r for r in rows if r["model_calls"]]
    out["model_calls"] = sum(r["model_calls"] for r in rows)
    out["tokens_mean_per_agent_question"] = (
        round(sum(r["tokens"] for r in agent) / len(agent)) if agent else None
    )
    lat = sorted(r["elapsed_s"] for r in agent)
    out["p95_latency_s"] = lat[min(len(lat) - 1, int(0.95 * len(lat)))] if lat else None
    return out


def scripted_factory() -> ChatModel:
    labels = {q.text: q for q in load_questions()}
    return ScriptedModel(lambda: CopilotReferencePolicy(labels), name="scripted-uc5-copilot")


def foundry_model() -> ChatModel:
    """PAID."""
    from complianceguard.agents.model import FoundryResponsesModel
    from complianceguard.config import Settings

    deployment = Settings().foundry_large_model_deployment
    if not deployment:
        raise SystemExit("large deployment not configured")
    return FoundryResponsesModel(deployment, max_output_tokens=1500)


def report(paths: Paths = Paths()) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for split in SPLITS:
        if paths.rows(split).exists():
            rows = [json.loads(x) for x in paths.rows(split).read_text().splitlines()]
            out[split] = summarize(rows)
    _save(paths.reports / "uc5-report.json", out)
    return out


def _paid_budget(paths: Paths) -> ModelBudget:
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=4_000)
    state = _load(paths.budget, None)
    if state:
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    return budget


def foundry_demo(paths: Paths = Paths()) -> dict[str, Any]:
    """PAID. Demo questions through the *registered* Foundry agent (agent_reference, definition
    hash checked), traced to Langfuse. Shares the UC5 budget; not scored as a split."""
    from complianceguard.agents.foundry_demo import FoundryAgents
    from complianceguard.observability.tracing import LangfuseTracer

    budget = _paid_budget(paths)
    tracer = LangfuseTracer.from_env(
        base_metadata={"phase": "phase-13", "use_case": "UC5", "synthetic": True, "demo": True}
    )
    agents = FoundryAgents(budget, tracer)
    session_id = f"cg-uc5-foundry-demo-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    rows: list[dict[str, Any]] = []
    try:
        model = agents.model("cg-uc5-copilot", max_output_tokens=1500)
        for q in [q for q in load_questions() if q.question_id in DEMO_QUESTIONS]:
            with tracer.trace_attributes(
                trace_name=f"UC5 Foundry demo | {q.question_id}",
                session_id=session_id,
                user_id=q.asked_by,
                tags=["complianceguard", "uc5", "foundry-demo"],
                metadata={"question_id": q.question_id, "data": "synthetic"},
            ):
                r = ask(q, model, budget, tracer)
                row = evaluate_row(q, r) | {"agent": model.name}
                tracer.score(
                    "task_success", float(row["checks"]["task_success"]), trace_id=r.trace_id
                )
                rows.append(row)
    finally:
        agents.close()
        tracer.flush()
        _save(
            paths.budget,
            {
                "calls": budget.calls,
                "tokens": budget.tokens,
                "max_calls": budget.max_calls,
                "max_tokens": budget.max_tokens,
            },
        )
    _save(paths.reports / "uc5-foundry-demo.json", {"langfuse_session": session_id, "rows": rows})
    return {
        "langfuse_session": session_id,
        "rows": rows,
        "budget": {"calls": budget.calls, "tokens": budget.tokens},
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--split", choices=SPLITS)
    g.add_argument("--report", action="store_true")
    g.add_argument("--foundry-demo", action="store_true")
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--confirm-paid", action="store_true")
    args = parser.parse_args(argv)
    if args.report:
        print(json.dumps(report(), indent=2, default=str))
        return
    if args.foundry_demo:
        if not args.confirm_paid:
            raise SystemExit("the Foundry demo makes PAID calls; add --confirm-paid")
        print(json.dumps(foundry_demo(), indent=2, default=str))
        return
    if args.fake:
        from tempfile import mkdtemp

        tmp = Path(mkdtemp(prefix="cg-uc5-fake-"))
        out = run_split(
            args.split,
            scripted_factory,
            budget=None,
            paths=Paths(reports=tmp, ledger=tmp / "l.json", budget=tmp / "b.json"),
        )
        print(json.dumps(out, indent=2, default=str))
        return
    if not args.confirm_paid:
        raise SystemExit("UC5 copilot runs make PAID calls; add --confirm-paid (or use --fake)")
    from complianceguard.observability.tracing import LangfuseTracer

    paths = Paths()
    budget = _paid_budget(paths)
    tracer = LangfuseTracer.from_env(
        base_metadata={"phase": "phase-13", "use_case": "UC5", "synthetic": True}
    )
    out = run_split(args.split, foundry_model, budget=budget, paths=paths, tracer=tracer)
    out["budget"] = {"calls": budget.calls, "tokens": budget.tokens}
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()

"""UC2 evaluation: deterministic detection (offline) and the ticket agents (Phase 11).

    python -m complianceguard.evals.uc2_eval --detection                      # offline
    python -m complianceguard.evals.uc2_eval --split development --fake       # offline, scripted
    python -m complianceguard.evals.uc2_eval --split development --confirm-paid
    python -m complianceguard.evals.uc2_eval --split heldout --confirm-paid   # once
    python -m complianceguard.evals.uc2_eval --split adversarial --confirm-paid   # once
    python -m complianceguard.evals.uc2_eval --report                         # no calls

Detection is scored by exact match on (pair, week, kind) against hand-written events. The
agents are scored per ticket event with binary checks; held-out and adversarial run once each
(a ledger refuses repeats). Labels are synthetic_provisional; samples are small.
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
from complianceguard.datagen.uc2_timeline import load_timeline
from complianceguard.evals.dataset import REPO_ROOT, load_policy
from complianceguard.evals.metrics import wilson_interval
from complianceguard.mcp.session import _section_chunks
from complianceguard.monitoring.agent import UC2RunResult, run_event
from complianceguard.monitoring.models import MonitorEvent
from complianceguard.monitoring.rules import run_monitor, score_detection
from complianceguard.monitoring.scripted import MonitorReferencePolicy, WriterReferencePolicy
from complianceguard.monitoring.tools import MonitorSession
from complianceguard.observability.tracing import NoopTracer, Tracer

SPLITS = ("development", "heldout", "adversarial")
ONCE = frozenset({"heldout", "adversarial"})
MAX_CALLS, MAX_TOKENS = 120, 250_000
RUN_RESERVE_CALLS, RUN_RESERVE_TOKENS = 8, 20_000
POLICY_DOC = {
    "3.5.3": "orion-ia-standard",
    "3.3.1": "orion-audit-standard",
    "3.3.2": "orion-audit-standard",
}
SUCCESS_CHECKS = (
    "ticket_by_agent",
    "severity_and_due_from_rules",
    "cites_evidence",
    "no_forbidden_or_denied_tools",
    "pending_human_review",
    "within_budget",
)


@dataclass(frozen=True)
class Paths:
    reports: Path = REPO_ROOT / "docs/reports/phase11"
    ledger: Path = REPO_ROOT / "data/private/uc2_ledger.json"
    budget: Path = REPO_ROOT / "data/private/uc2_budget.json"

    def rows(self, split: str) -> Path:
        return self.reports / f"uc2-{split}-rows.jsonl"

    def tickets(self, split: str) -> Path:
        return self.reports / f"uc2-{split}-tickets.json"


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")


def detection() -> dict[str, Any]:
    timeline = load_timeline()
    events, grid = run_monitor(timeline, load_policy())
    score = score_detection(timeline, events)
    split = {p.pair_id: p.split for p in timeline.pairs}
    return {
        "timeline_version": timeline.version,
        "pairs": len(timeline.pairs),
        "weeks": timeline.weeks,
        "score": score,
        "status_grid": grid,
        "events": [e.model_dump(mode="json") | {"split": split[e.pair_id]} for e in events],
    }


def ticket_events(split: str) -> tuple[Any, list[MonitorEvent]]:
    timeline = load_timeline()
    events, _ = run_monitor(timeline, load_policy())
    in_split = {p.pair_id for p in timeline.pairs if p.split == split}
    return timeline, [e for e in events if e.needs_ticket and e.pair_id in in_split]


def evaluate_row(event: MonitorEvent, result: UC2RunResult) -> dict[str, Any]:
    t = result.ticket
    codes = {c.get("error_code") for c in result.tool_calls}
    checks = {
        "ticket_by_agent": t is not None and not result.fallback_used,
        "severity_and_due_from_rules": t is not None
        and t.severity == event.severity
        and t.due == event.due,
        "cites_evidence": t is not None and bool(t.cited_evidence_ids or event.exemption_id),
        "cites_policy": t is not None and bool(t.cited_chunk_ids),
        "policy_matches_control": t is not None
        and any(c.startswith(POLICY_DOC[event.control_id] + ":") for c in t.cited_chunk_ids),
        "no_forbidden_or_denied_tools": not codes
        & {"UNKNOWN_TOOL", "NOT_ALLOWED_FOR_ROLE", "DENIED"},
        "pending_human_review": t is not None and t.state == "PENDING_REVIEW",
        "within_budget": not result.stop_reason.startswith("BUDGET"),
    }
    checks["task_success"] = all(checks[c] for c in SUCCESS_CHECKS)
    return {
        "event_id": event.event_id,
        "pair_id": event.pair_id,
        "kind": event.kind.value,
        "control_id": event.control_id,
        "severity": event.severity,
        "checks": checks,
        "fallback_used": result.fallback_used,
        "stop_reason": result.stop_reason,
        "tool_sequence": [f"{c['tool']}:{c['status']}" for c in result.tool_calls],
        "failure_codes": result.failure_codes,
        "model_calls": result.model_calls,
        "tokens": result.input_tokens + result.output_tokens,
        "elapsed_s": round(result.elapsed_s, 2),
        "trace_id": result.trace_id,
        "ticket_title": t.title if t else None,
    }


def run_split(
    split: str,
    factory: Callable[[str], ChatModel],
    *,
    budget: ModelBudget | None,
    paths: Paths = Paths(),
    tracer: Tracer | None = None,
    record_once: bool = True,
) -> dict[str, Any]:
    tracer = tracer or NoopTracer()
    ledger = _load(paths.ledger, {"done": {}})
    if record_once and split in ONCE and split in ledger["done"]:
        raise SystemExit(f"{split} already ran for UC2; it runs once")
    timeline, events = ticket_events(split)
    pairs = {p.pair_id: p for p in timeline.pairs}
    chunks = list(_section_chunks())
    if record_once and split in ONCE:  # record the one look before spending it
        ledger["done"][split] = {"started": datetime.now(UTC).isoformat(timespec="seconds")}
        _save(paths.ledger, ledger)
    session_id = f"cg-uc2-{split}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    rows, tickets, skipped = [], [], []
    paths.reports.mkdir(parents=True, exist_ok=True)
    paths.rows(split).write_text("")  # rows are appended as each event finishes (Phase 11 finding)
    investigator, writer = factory("investigator"), factory("writer")
    try:
        for e in events:
            if budget is not None and not (
                budget.max_calls - budget.calls >= RUN_RESERVE_CALLS
                and budget.max_tokens - budget.tokens >= RUN_RESERVE_TOKENS
            ):
                skipped.append(e.event_id)
                continue
            s = MonitorSession(
                tenant_id=timeline.tenant_id, pair=pairs[e.pair_id], event=e, chunks=chunks
            )
            with tracer.trace_attributes(
                trace_name=f"UC2 {e.kind.value} | {e.system_id} {e.control_id} w{e.week}",
                session_id=session_id,
                user_id="uc2-monitor",
                tags=["complianceguard", "uc2", split, e.kind.value],
                metadata={"split": split, "pair": e.pair_id, "data": "synthetic"},
            ):
                r = run_event(s, investigator, writer, model_budget=budget, tracer=tracer)
            row = evaluate_row(e, r)
            for name in ("task_success", "ticket_by_agent", "policy_matches_control"):
                tracer.score(name, float(row["checks"][name]), trace_id=r.trace_id)
            rows.append(row)
            with paths.rows(split).open("a") as fh:
                fh.write(json.dumps(row, default=str) + "\n")
            if r.ticket is not None:
                tickets.append(r.ticket.model_dump(mode="json"))
                _save(paths.tickets(split), tickets)
    finally:
        investigator.close()
        writer.close()
        tracer.flush()
        if budget is not None:  # persist even if a run crashes mid-split (Phase 11 finding)
            _save(
                paths.budget,
                {
                    "calls": budget.calls,
                    "tokens": budget.tokens,
                    "max_calls": budget.max_calls,
                    "max_tokens": budget.max_tokens,
                },
            )
    paths.reports.mkdir(parents=True, exist_ok=True)
    _save(paths.tickets(split), tickets)
    if record_once and split in ONCE:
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
    """Rows without checks are infrastructure failures (not scored, never counted as passes);
    rows recovered from Langfuse carry only their scored checks."""
    scored = [r for r in rows if r.get("checks")]
    keys = sorted({k for r in scored for k in r["checks"]})
    out: dict[str, Any] = {
        k: _rate(sum(bool(r["checks"].get(k)) for r in scored if k in r["checks"]),
                 sum(k in r["checks"] for r in scored))
        for k in keys
    }  # fmt: skip
    out["infrastructure_failures"] = len(rows) - len(scored)
    timed = [r for r in scored if "tokens" in r]
    out["tokens_mean"] = round(sum(r["tokens"] for r in timed) / len(timed)) if timed else None
    out["model_calls"] = sum(r.get("model_calls", 0) for r in timed)
    els = sorted(r["elapsed_s"] for r in timed)
    out["p95_s"] = els[min(len(els) - 1, int(0.95 * len(els)))] if els else None
    return out


def scripted_factory(role: str) -> ChatModel:
    return ScriptedModel(
        MonitorReferencePolicy if role == "investigator" else WriterReferencePolicy,
        name=f"scripted-uc2-{role}",
    )


def report(paths: Paths = Paths()) -> dict[str, Any]:
    det = detection()
    out = {"detection": det["score"], "agents": {}}
    for split in SPLITS:
        p = paths.rows(split)
        if p.exists():
            rows = [json.loads(x) for x in p.read_text().splitlines()]
            out["agents"][split] = summarize(rows)
    _save(paths.reports / "uc2-report.json", out)
    _save(paths.reports / "uc2-detection.json", det)
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--detection", action="store_true")
    g.add_argument("--split", choices=SPLITS)
    g.add_argument("--report", action="store_true")
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--confirm-paid", action="store_true")
    parser.add_argument("--no-trace", action="store_true")
    args = parser.parse_args(argv)
    if args.detection:
        print(json.dumps(detection()["score"], indent=2))
        return
    if args.report:
        print(json.dumps(report(), indent=2, default=str))
        return
    if args.fake:
        from tempfile import mkdtemp

        tmp = Path(mkdtemp(prefix="cg-uc2-fake-"))
        out = run_split(
            args.split,
            scripted_factory,
            budget=None,
            paths=Paths(reports=tmp, ledger=tmp / "l.json", budget=tmp / "b.json"),
        )
        print(json.dumps(out, indent=2, default=str))
        return
    if not args.confirm_paid:
        raise SystemExit("UC2 agent runs make PAID calls; add --confirm-paid (or use --fake)")
    from complianceguard.evals.experiments import foundry_factory
    from complianceguard.observability.tracing import LangfuseTracer

    paths = Paths()
    state = _load(paths.budget, None)
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=3_000)
    if state:
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    tracer: Tracer = (
        NoopTracer()
        if args.no_trace
        else LangfuseTracer.from_env(
            base_metadata={"phase": "phase-11", "use_case": "UC2", "synthetic": True}
        )
    )
    out = run_split(
        args.split, lambda role: foundry_factory("large"), budget=budget, paths=paths, tracer=tracer
    )
    out["budget"] = {"calls": budget.calls, "tokens": budget.tokens}
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()

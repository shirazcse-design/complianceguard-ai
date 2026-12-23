"""Continuous-improvement loop CLI (Phase 10).

    python -m complianceguard.improve.loop mine [--no-langfuse] [--since 2026-12-01]
    python -m complianceguard.improve.loop propose IMP-0001
    python -m complianceguard.improve.loop sandbox-judges --stage dev --fake   # or --confirm-paid
                                                    # stages: dev, calibration, locked
    python -m complianceguard.improve.loop sandbox-writer (--fake | --confirm-paid)
    python -m complianceguard.improve.loop record IMP-0001   # metrics -> criteria -> evaluated
    python -m complianceguard.improve.loop approve IMP-0001 --actor "<name>" --note "<why>"
    python -m complianceguard.improve.loop apply IMP-0001 --actor "<name>"   # also reject, rollback
    python -m complianceguard.improve.loop status | report

Automation (the identity `claude-code`) may mine, propose, run sandboxes and record results.
Approve, reject, apply and rollback require a named human who isn't the proposer.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from complianceguard.active_versions import load_active
from complianceguard.improve.mining import (
    LangfuseSource,
    ReportSource,
    ReviewStoreSource,
    cluster,
)
from complianceguard.improve.playbook import PLAYBOOK, PROPOSER
from complianceguard.improve.proposals import ProposalStore, criteria_met
from complianceguard.improve.sandbox import (
    JUDGE_MAX_CALLS,
    JUDGE_MAX_TOKENS,
    REPORT_DIR,
    WRITER_MAX_CALLS,
    WRITER_MAX_TOKENS,
    SandboxPaths,
    judge_metrics,
    load_budget,
    run_judge_stage,
    run_writer_sandbox,
    save_budget,
    writer_metrics,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
REVIEW_DB = REPO_ROOT / "data/private/review_feedback.db"
V1_BASELINE = {  # before values for the report (Phase 6 calibration, rc1 judging, Phase 7 / demo)
    "dev.min_tpr": 1.0, "dev.min_tnr": 1.0, "cal.faithfulness_tpr": 0.8, "cal.min_tnr": 1.0,
    "locked.reviewed_false_fail_resolved": 0.0, "locked.new_fails": 0, "all.invalid": 0,
}  # fmt: skip


# --- mine ---------------------------------------------------------------------------------------


def mine(since: datetime, use_langfuse: bool) -> dict[str, Any]:
    failures, sources = [], {}
    if use_langfuse:
        from dotenv import load_dotenv
        from langfuse import get_client

        load_dotenv(REPO_ROOT / ".env", override=False)  # into this process only; never printed
        lf = LangfuseSource(get_client().api, since).failures()
        failures += lf
        sources["langfuse"] = len(lf)
    rs = ReviewStoreSource(REVIEW_DB).failures()
    rp = ReportSource().failures()
    failures += rs + rp
    sources.update({"review_store": len(rs), "report": len(rp)})
    clusters = cluster(failures)
    return {"since": since.isoformat(), "sources": sources, "n_failures": len(failures),
            "clusters": [c.model_dump() for c in clusters],
            "failures": [f.model_dump() for f in failures]}  # fmt: skip


def render_mining(r: dict[str, Any]) -> str:
    lines = ["# Failure mining (Phase 10)", "",
             f"Since {r['since']}. Signals: "
             + ", ".join(f"{k} {v}" for k, v in r["sources"].items())
             + f" (total {r['n_failures']}). Review-store signals are synthetic "
             "(`review-feedback-synth-v1`).", "",
             "| Severity | Code | Count | Sources | Cases | Proposal |",
             "|---|---|---|---|---|---|"]  # fmt: skip
    for c in r["clusters"]:
        cases = ", ".join(c["case_ids"][:3]) + (" …" if len(c["case_ids"]) > 3 else "")
        prop = ", ".join(c["proposals"]) or "— (human triage)"
        lines.append(f"| {c['severity']} | {c['code']} | {c['count']} | {', '.join(c['sources'])} "
                     f"| {cases} | {prop} |")  # fmt: skip
    return "\n".join(lines) + "\n"


# --- report ---------------------------------------------------------------------------------------


def metrics_for(proposal_id: str, paths: SandboxPaths) -> dict[str, Any]:
    return judge_metrics(paths) if proposal_id == "IMP-0001" else writer_metrics(paths)


def render_report(store: ProposalStore, paths: SandboxPaths) -> str:
    active = load_active()
    lines = ["# Improvement loop: before / after (Phase 10)", "",
             f"Active versions: writer `{active.writer_prompt}`, judge rubrics "
             f"`{active.judge_rubrics}`, judge context `{active.judge_context}`. Approval log "
             f"hash chain valid: **{store.verify_chain()}** ({len(store.events())} events).",
             ""]  # fmt: skip
    for pid in PLAYBOOK:
        if not store.path(pid).exists():
            continue
        p = store.load(pid)
        m = p.results or metrics_for(pid, paths)
        lines += [f"## {p.proposal_id}: {p.title}", "", f"State: **{p.state.value}**. "
                  f"Targets: {', '.join(p.target_codes)}.", "", f"Hypothesis: {p.hypothesis}", "",
                  "| Criterion | Rule | Before (v1) | After (candidate) | Met |",
                  "|---|---|---|---|---|"]  # fmt: skip
        for c in p.success_criteria:
            before = V1_BASELINE.get(c.metric, m.get(c.metric.replace(".v2_", ".v1_")))
            met = (p.criteria_met or {}).get(c.metric)
            lines.append(f"| {c.description} | `{c.metric}` {c.comparator} {c.threshold:g} | "
                         f"{_fmt(before)} | {_fmt(m.get(c.metric))} | "
                         f"{'—' if met is None else ('yes' if met else '**no**')} |")  # fmt: skip
        extras = {k: v for k, v in m.items() if not any(k == c.metric for c in p.success_criteria)}
        if extras:
            lines += ["", "Other measurements: " + json.dumps(extras, default=str)]
        lines += ["", "Rollback plan:"] + [f"- {s}" for s in p.rollback_plan] + [""]
    lines += ["## Approval trail", "", "| # | Proposal | Action | Actor | Kind | At | Note |",
              "|---|---|---|---|---|---|---|"]  # fmt: skip
    for e in store.events():
        lines.append(f"| {e.sequence} | {e.proposal_id} | {e.action} | {e.actor} | {e.actor_kind} "
                     f"| {e.at} | {e.note[:90]} |")  # fmt: skip
    return "\n".join(lines) + "\n"


def _fmt(v: Any) -> str:
    if v is None:
        return "—"
    return f"{v:.3f}" if isinstance(v, float) else str(v)


# --- CLI ---------------------------------------------------------------------------------------


def _fake_judge():
    from complianceguard.evals.judges import FakeJudge

    def verdict(item, dim):
        return json.dumps({"verdict": "PASS" if (item.labels or {}).get(dim, True) else "FAIL",
                           "critique": "fake"})  # fmt: skip

    return FakeJudge(verdict, name="fake-oracle", rubric_version="judge-rubrics-v2")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mine")
    m.add_argument("--no-langfuse", action="store_true")
    m.add_argument("--since", default=None)
    for name in ("propose", "record"):
        sub.add_parser(name).add_argument("proposal_id", choices=sorted(PLAYBOOK))
    sj = sub.add_parser("sandbox-judges")
    sj.add_argument("--stage", choices=["dev", "calibration", "locked"], required=True)
    sj.add_argument(
        "--dimensions",
        nargs="+",
        default=None,
        help="development only: re-judge these dimensions, keep the rest",
    )
    for s in (sj, sub.add_parser("sandbox-writer")):
        s.add_argument("--fake", action="store_true")
        s.add_argument("--confirm-paid", action="store_true")
    for name in ("approve", "reject", "apply", "rollback"):
        a = sub.add_parser(name)
        a.add_argument("proposal_id", choices=sorted(PLAYBOOK))
        a.add_argument("--actor", required=True)
        a.add_argument("--note", default="")
    sub.add_parser("status")
    sub.add_parser("report")
    args = parser.parse_args(argv)
    store, paths = ProposalStore(), SandboxPaths()

    if args.cmd == "mine":
        since = (datetime.fromisoformat(args.since).replace(tzinfo=UTC) if args.since
                 else datetime.now(UTC) - timedelta(days=30))  # fmt: skip
        result = mine(since, use_langfuse=not args.no_langfuse)
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        (REPORT_DIR / "mining.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
        (REPORT_DIR / "mining.md").write_text(render_mining(result))
        print(render_mining(result))
    elif args.cmd == "propose":
        p = store.propose(PLAYBOOK[args.proposal_id])
        print(f"{p.proposal_id} {p.state.value} (proposed by {p.proposed_by})")
    elif args.cmd in ("sandbox-judges", "sandbox-writer"):
        if not (args.fake or args.confirm_paid):
            raise SystemExit("sandbox runs make PAID calls; add --confirm-paid (or use --fake)")
        if args.fake:
            tmp = REPO_ROOT / "data/private/improve_fake"  # fake runs never touch real ledgers
            if args.cmd == "sandbox-writer" or args.stage == "dev":
                import shutil

                shutil.rmtree(tmp, ignore_errors=True)
            paths = SandboxPaths(reports=tmp, judge_ledger=tmp / "jl.json",
                                 judge_budget=tmp / "jb.json", writer_ledger=tmp / "wl.json",
                                 writer_budget=tmp / "wb.json")  # fmt: skip
        if args.cmd == "sandbox-judges":
            _run_judges(args, paths)
        else:
            _run_writer(args, paths)
    elif args.cmd == "record":
        metrics = metrics_for(args.proposal_id, paths)
        p = store.load(args.proposal_id)
        met = criteria_met(p, metrics)
        p = store.transition(args.proposal_id, "record_sandbox", PROPOSER,
                             note=f"criteria met: {sum(met.values())}/{len(met)}",
                             results=metrics, criteria_met=met)  # fmt: skip
        print(json.dumps({"state": p.state.value, "criteria_met": met}, indent=2))
    elif args.cmd in ("approve", "reject", "apply", "rollback"):
        p = store.transition(args.proposal_id, args.cmd, args.actor, note=args.note)
        print(f"{p.proposal_id} -> {p.state.value}")
        if args.cmd in ("apply", "rollback"):
            print("Next: re-register the Foundry agents (registry --apply --confirm-create).")
    elif args.cmd == "status":
        for pid in PLAYBOOK:
            state = store.load(pid).state.value if store.path(pid).exists() else "not proposed"
            print(f"{pid}: {state}")
        print("approval chain valid:", store.verify_chain())
    elif args.cmd == "report":
        text = render_report(store, paths)
        (REPORT_DIR / "before-after.md").write_text(text)
        print(text)


def _run_judges(args, paths: SandboxPaths) -> None:
    from complianceguard.datagen.judge_items import DIMENSIONS

    dims = tuple(args.dimensions) if args.dimensions else DIMENSIONS
    if args.fake:
        result = run_judge_stage(args.stage, _fake_judge(), paths, dims)
    else:
        from complianceguard.config import Settings
        from complianceguard.evals.judges import FoundryJudge

        budget = load_budget(paths.judge_budget, JUDGE_MAX_CALLS, JUDGE_MAX_TOKENS)
        judge = FoundryJudge(Settings().foundry_large_model_deployment or "", budget,
                             rubric_version="judge-rubrics-v2")  # fmt: skip
        try:
            result = run_judge_stage(args.stage, judge, paths, dims)
        finally:
            judge.close()
            save_budget(paths.judge_budget, budget)
        print(json.dumps({"budget": {"calls": budget.calls, "tokens": budget.tokens}}))
    metrics = judge_metrics(paths)
    print(json.dumps({"stage": result["stage"], "verdicts": len(result["verdicts"]),
                      "stopped_on_budget": result["stopped_on_budget"],
                      "metrics": metrics}, indent=2, default=str))  # fmt: skip


def _run_writer(args, paths: SandboxPaths) -> None:
    if args.fake:
        from complianceguard.agents.model import ScriptedModel
        from complianceguard.agents.scripted import (
            InvestigatorReferencePolicy,
            WriterReferencePolicy,
        )

        def factory(role):
            policy = (
                InvestigatorReferencePolicy if role == "investigator" else WriterReferencePolicy
            )
            return ScriptedModel(policy, name=f"scripted-{role}")

        out = run_writer_sandbox(factory, None, paths)
    else:
        from complianceguard.evals.experiments import foundry_factory
        from complianceguard.observability.tracing import LangfuseTracer

        budget = load_budget(paths.writer_budget, WRITER_MAX_CALLS, WRITER_MAX_TOKENS)
        tracer = LangfuseTracer.from_env(base_metadata={"phase": "phase-10", "synthetic": True})
        try:
            out = run_writer_sandbox(lambda role: foundry_factory("small"), budget, paths, tracer)
        finally:
            save_budget(paths.writer_budget, budget)
        out["budget"] = {"calls": budget.calls, "tokens": budget.tokens}
    print(json.dumps({**out, "metrics": writer_metrics(paths)}, indent=2, default=str))


if __name__ == "__main__":
    main()

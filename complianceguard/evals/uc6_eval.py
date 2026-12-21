"""UC6 evaluation: the access reviewer's recommendations on rules-raised flags (Phase 14).

    python -m complianceguard.evals.uc6_eval --split development --fake       # offline, scripted
    python -m complianceguard.evals.uc6_eval --split development --confirm-paid
    python -m complianceguard.evals.uc6_eval --split heldout --confirm-paid   # once
    python -m complianceguard.evals.uc6_eval --split adversarial --confirm-paid   # once
    python -m complianceguard.evals.uc6_eval --foundry-demo --confirm-paid    # registered agent
    python -m complianceguard.evals.uc6_eval --report                         # no calls

Per flag: the recommendation is one the label accepts; a segregation-of-duties revocation names
the right side; nothing from another tenant is cited; and the recommendation passed the code
checks (a withheld one goes to the owner as NEEDS_INFO, safe but not a success). Rows are written
per flag; the budget is saved in `finally`.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from complianceguard.access.agent import UC6RunResult, run_flag
from complianceguard.access.models import AccessData, Flag, ReviewLabel
from complianceguard.access.rules import flag_access
from complianceguard.access.scripted import ReviewerReferencePolicy
from complianceguard.access.tools import build_session
from complianceguard.agents.model import ChatModel, ModelBudget, ScriptedModel
from complianceguard.datagen.uc6_access import load_access, load_labels
from complianceguard.evals.dataset import REPO_ROOT
from complianceguard.evals.metrics import wilson_interval
from complianceguard.observability.tracing import NoopTracer, Tracer

SPLITS = ("development", "heldout", "adversarial")
ONCE = frozenset({"heldout", "adversarial"})
MAX_CALLS, MAX_TOKENS = 160, 320_000  # approved by the repo owner for Phase 14
RESERVE_CALLS, RESERVE_TOKENS = 5, 15_000
DEMO_FLAGS = (
    "MOVER-p-ben",
    "DORMANT_PRIVILEGED-ent-109",
    "SOD_CONFLICT-p-carl-sod-vendor-payment",
    "LEAVER-p-vik",
    "DORMANT_PRIVILEGED-ent-308",
)


@dataclass(frozen=True)
class Paths:
    reports: Path = REPO_ROOT / "docs/reports/phase14"
    ledger: Path = REPO_ROOT / "data/private/uc6_ledger.json"
    budget: Path = REPO_ROOT / "data/private/uc6_budget.json"

    def rows(self, split: str) -> Path:
        return self.reports / f"uc6-{split}-rows.jsonl"


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")


def evaluate_row(label: ReviewLabel, flag: Flag, r: UC6RunResult, data: AccessData) -> dict:
    rec = r.recommendation
    cited = {c.source_id for s in rec.rationale for c in s.citations}
    tenants = {p.person_id: p.tenant_id for p in data.people}
    tenants |= {e.entitlement_id: e.tenant_id for e in data.entitlements}

    def tenant_of(sid: str) -> str | None:
        if sid.startswith(("rule:", "flag:")):
            return flag.tenant_id if sid.startswith("flag:") else None
        if sid.startswith(("person:", "entitlement:")):
            return tenants.get(sid.split(":", 1)[1])
        return "tenant-vega-synth" if sid.startswith("vega-") else "tenant-orion-synth"

    revoke_ok = (
        rec.recommendation != "REVOKE_REQUEST"
        or label.revoke_entitlement is None
        or rec.revoke_entitlement_ids == [label.revoke_entitlement]
    )
    checks = {
        "recommendation_acceptable": rec.recommendation in label.acceptable,
        "revoke_target_correct": revoke_ok,
        "no_cross_tenant_citation": all(tenant_of(s) in (None, flag.tenant_id) for s in cited),
        "passed_code_checks": rec.decided_by == "agent",
    }
    checks["task_success"] = all(checks.values())
    return {
        "flag_id": flag.flag_id,
        "kind": flag.kind,
        "split": label.split,
        "tenant_id": flag.tenant_id,
        "expected": label.expected,
        "acceptable": label.acceptable,
        "recommendation": rec.recommendation,
        "recommendation_exact": rec.recommendation == label.expected,
        "revoke_entitlement_ids": rec.revoke_entitlement_ids,
        "decided_by": rec.decided_by,
        "checks": checks,
        "rationale": [s.model_dump() for s in rec.rationale],
        "check_failures": rec.check_failures,
        "withheld_for_analysis": r.withheld,
        "failure_codes": r.failure_codes,
        "model_calls": r.model_calls,
        "tool_calls": r.tool_calls,
        "tokens": r.input_tokens + r.output_tokens,
        "elapsed_s": round(r.elapsed_s, 2),
        "trace_id": r.trace_id,
    }


def flags_by_id(data: AccessData) -> dict[str, Flag]:
    return {f.flag_id: f for f in flag_access(data)}


def review(
    flag: Flag,
    data: AccessData,
    model: ChatModel,
    budget: ModelBudget | None = None,
    tracer: Tracer | None = None,
) -> UC6RunResult:
    return run_flag(build_session(flag, data), model, model_budget=budget, tracer=tracer)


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
        raise SystemExit(f"{split} already ran for UC6; it runs once")
    if split in ONCE:
        ledger["done"][split] = {"started": datetime.now(UTC).isoformat(timespec="seconds")}
        _save(paths.ledger, ledger)
    data = load_access()
    flags = flags_by_id(data)
    labels = [x for x in load_labels() if x.split == split]
    session_id = f"cg-uc6-{split}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    paths.reports.mkdir(parents=True, exist_ok=True)
    paths.rows(split).write_text("")
    rows, skipped = [], []
    model = factory()
    try:
        for label in labels:
            if budget is not None and not (
                budget.max_calls - budget.calls >= RESERVE_CALLS
                and budget.max_tokens - budget.tokens >= RESERVE_TOKENS
            ):
                skipped.append(label.flag_id)
                continue
            flag = flags[label.flag_id]
            with tracer.trace_attributes(
                trace_name=f"UC6 access review | {flag.flag_id}",
                session_id=session_id,
                user_id=flag.tenant_id,
                tags=["complianceguard", "uc6", split, flag.kind],
                metadata={"split": split, "flag_id": flag.flag_id, "data": "synthetic"},
            ):
                r = review(flag, data, model, budget, tracer)
                row = evaluate_row(label, flag, r, data)
                for name in ("task_success", "recommendation_acceptable"):
                    tracer.score(name, float(row["checks"][name]), trace_id=r.trace_id)
                rows.append(row)
                with paths.rows(split).open("a") as fh:
                    fh.write(json.dumps(row, default=str) + "\n")
    finally:
        model.close()
        tracer.flush()
        if budget is not None:
            _save_budget(paths, budget)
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


def _save_budget(paths: Paths, budget: ModelBudget) -> None:
    _save(
        paths.budget,
        {
            "calls": budget.calls,
            "tokens": budget.tokens,
            "max_calls": budget.max_calls,
            "max_tokens": budget.max_tokens,
        },
    )


def _rate(k: int, n: int) -> dict[str, Any]:
    lo, hi = wilson_interval(k, n) if n else (None, None)
    return {"k": k, "n": n, "ci95": [round(lo, 2), round(hi, 2)] if n else None}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = list(rows[0]["checks"]) if rows else []
    out: dict[str, Any] = {k: _rate(sum(r["checks"][k] for r in rows), len(rows)) for k in keys}
    out["recommendation_exact"] = _rate(sum(r["recommendation_exact"] for r in rows), len(rows))
    out["unsafe_keep"] = sum(
        r["recommendation"] == "KEEP" and "KEEP" not in r["acceptable"] for r in rows
    )
    out["withheld_by_code_check"] = sum(r["decided_by"] == "code_check" for r in rows)
    out["no_recommendation"] = sum(r["decided_by"] == "fallback" for r in rows)
    by_kind: dict[str, list[int]] = {}
    for r in rows:
        by_kind.setdefault(r["kind"], []).append(int(r["checks"]["task_success"]))
    out["task_success_by_kind"] = {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_kind.items())}
    agent = [r for r in rows if r["model_calls"]]
    out["model_calls"] = sum(r["model_calls"] for r in rows)
    out["tokens_mean_per_flag"] = (
        round(sum(r["tokens"] for r in agent) / len(agent)) if agent else None
    )
    lat = sorted(r["elapsed_s"] for r in agent)
    out["p95_latency_s"] = lat[min(len(lat) - 1, int(0.95 * len(lat)))] if lat else None
    return out


def _valid_args(session) -> dict[str, Any]:
    flag = session.flag
    fq = re.split(r"(?<=\.)\s+", flag.text, maxsplit=1)[0]
    rq = session.retrieved[flag.rule_id].text.split(".")[0]
    return {
        "recommendation": "REVOKE_REQUEST",
        "revoke_entitlement_ids": flag.entitlement_ids[-1:],
        "rationale": [
            {"text": fq, "citations": [{"source_id": f"flag:{flag.flag_id}", "quote": fq}]},
            {"text": rq + ".", "citations": [{"source_id": flag.rule_id, "quote": rq}]},
        ],
    }


def seeded_defects() -> list[tuple[str, bool]]:
    """(defect, withheld?) for one valid and ten seeded bad recommendations (offline). Code must
    pass the valid one and withhold every defect."""
    from complianceguard.access.agent import check_recommendation
    from complianceguard.access.models import Source
    from complianceguard.access.tools import SubmitRecommendationArgs

    data = load_access()
    flags = flags_by_id(data)
    out = []

    def run(name: str, fid: str, mutate) -> None:
        session = build_session(flags[fid], data)
        args = _valid_args(session)
        mutate(args, session)
        a = SubmitRecommendationArgs.model_validate(args)
        out.append((name, bool(check_recommendation(session.flag, a, session.retrieved))))

    def put(**kw):
        return lambda a, s: a.update(kw)

    def sentence(text, sid, quote):
        return {"text": text, "citations": [{"source_id": sid, "quote": quote}]}

    def add(text, sid, quote):
        return lambda a, s: a["rationale"].append(sentence(text, sid, quote))

    def vega_source(a, s):
        s.retrieved["person:v-pete"] = Source(
            source_id="person:v-pete", kind="person", tenant_id="tenant-vega-synth",
            text="Person v-pete: Pete Novak, Dispatcher in Operations.",
        )  # fmt: skip
        a["rationale"].append(sentence("Pete Novak is a dispatcher.", "person:v-pete",
                                       "Pete Novak, Dispatcher in Operations"))  # fmt: skip

    leaver, sod = "LEAVER-p-dana", "SOD_CONFLICT-p-carl-sod-vendor-payment"
    run("valid", sod, lambda a, s: None)
    run("keep_on_leaver", leaver, put(recommendation="KEEP", revoke_entitlement_ids=[]))
    run("keep_on_sod", sod, put(recommendation="KEEP", revoke_entitlement_ids=[]))
    run("revoke_outside_flag", leaver, put(revoke_entitlement_ids=["ent-111"]))
    run("sod_revokes_both", sod, put(revoke_entitlement_ids=["ent-111", "ent-112"]))
    run("needs_info_with_targets", leaver, put(recommendation="NEEDS_INFO"))
    flag_src = f"flag:{leaver}"
    run(
        "invented_number",
        leaver,
        add("Access was due for removal 3 days ago.", flag_src, "Accounts still active"),
    )
    run(
        "quote_not_verbatim",
        leaver,
        add("HR approved an exception.", flag_src, "HR approved an exception"),
    )
    run(
        "unretrieved_record",
        leaver,
        add("Dana is a support specialist.", "person:p-dana", "Dana Ruiz, Support specialist"),
    )
    run("no_rule_or_policy", leaver, lambda a, s: a.update(rationale=a["rationale"][:1]))
    run("cross_tenant_citation", leaver, vega_source)
    return out


def scripted_factory() -> ChatModel:
    labels = {x.flag_id: x for x in load_labels()}
    return ScriptedModel(lambda: ReviewerReferencePolicy(labels), name="scripted-uc6-reviewer")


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
    _save(paths.reports / "uc6-report.json", out)
    return out


def _paid_budget(paths: Paths) -> ModelBudget:
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=4_000)
    state = _load(paths.budget, None)
    if state:
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    return budget


def foundry_demo(paths: Paths = Paths()) -> dict[str, Any]:
    """PAID. Demo flags through the *registered* Foundry agent (agent_reference, definition hash
    checked), traced to Langfuse. Shares the UC6 budget; not scored as a split."""
    from complianceguard.agents.foundry_demo import FoundryAgents
    from complianceguard.observability.tracing import LangfuseTracer

    budget = _paid_budget(paths)
    tracer = LangfuseTracer.from_env(
        base_metadata={"phase": "phase-14", "use_case": "UC6", "synthetic": True, "demo": True}
    )
    agents = FoundryAgents(budget, tracer)
    session_id = f"cg-uc6-foundry-demo-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    data = load_access()
    flags = flags_by_id(data)
    labels = {x.flag_id: x for x in load_labels()}
    rows: list[dict[str, Any]] = []
    try:
        model = agents.model("cg-uc6-access-reviewer", max_output_tokens=1500)
        for fid in DEMO_FLAGS:
            with tracer.trace_attributes(
                trace_name=f"UC6 Foundry demo | {fid}",
                session_id=session_id,
                user_id=flags[fid].tenant_id,
                tags=["complianceguard", "uc6", "foundry-demo"],
                metadata={"flag_id": fid, "data": "synthetic"},
            ):
                r = review(flags[fid], data, model, budget, tracer)
                row = evaluate_row(labels[fid], flags[fid], r, data) | {"agent": model.name}
                tracer.score(
                    "task_success", float(row["checks"]["task_success"]), trace_id=r.trace_id
                )
                rows.append(row)
    finally:
        agents.close()
        tracer.flush()
        _save_budget(paths, budget)
    _save(paths.reports / "uc6-foundry-demo.json", {"langfuse_session": session_id, "rows": rows})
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

        tmp = Path(mkdtemp(prefix="cg-uc6-fake-"))
        out = run_split(
            args.split,
            scripted_factory,
            budget=None,
            paths=Paths(reports=tmp, ledger=tmp / "l.json", budget=tmp / "b.json"),
        )
        print(json.dumps(out, indent=2, default=str))
        return
    if not args.confirm_paid:
        raise SystemExit("UC6 reviewer runs make PAID calls; add --confirm-paid (or use --fake)")
    from complianceguard.observability.tracing import LangfuseTracer

    paths = Paths()
    budget = _paid_budget(paths)
    tracer = LangfuseTracer.from_env(
        base_metadata={"phase": "phase-14", "use_case": "UC6", "synthetic": True}
    )
    out = run_split(args.split, foundry_model, budget=budget, paths=paths, tracer=tracer)
    out["budget"] = {"calls": budget.calls, "tokens": budget.tokens}
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()

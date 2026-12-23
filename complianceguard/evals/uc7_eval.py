"""UC7 evaluation: the onboarding drafter's welcome and training plan per person (Phase 15).

    python -m complianceguard.evals.uc7_eval --split development --fake       # offline, scripted
    python -m complianceguard.evals.uc7_eval --split development --confirm-paid
    python -m complianceguard.evals.uc7_eval --split heldout --confirm-paid   # once
    python -m complianceguard.evals.uc7_eval --split adversarial --confirm-paid   # once
    python -m complianceguard.evals.uc7_eval --foundry-demo --confirm-paid    # registered agent
    python -m complianceguard.evals.uc7_eval --report                         # no calls

Per person, on the draft the agent submitted (shown or withheld): it names exactly the labelled
courses, mentions every labelled open acknowledgment, mentions the manager when one is
escalated, calls nothing optional, cites nothing from another tenant, and passed the code checks
(a withheld draft goes to the approver as the code-rendered plan: safe but not a success).
`unsafe_shown` counts agent drafts that reached the approver while wrong on courses or waivers.
Rows are written per person with wall-clock timestamps; the budget is saved in `finally`.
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
from complianceguard.datagen.uc7_onboarding import load_data, load_labels
from complianceguard.evals.dataset import REPO_ROOT
from complianceguard.evals.metrics import wilson_interval
from complianceguard.observability.tracing import NoopTracer, Tracer
from complianceguard.onboarding.agent import _WAIVER, UC7RunResult, mentioned_courses, run_hire
from complianceguard.onboarding.models import Hire, OnboardingData, PlanLabel
from complianceguard.onboarding.rules import build_plan
from complianceguard.onboarding.scripted import DrafterReferencePolicy
from complianceguard.onboarding.tools import build_session

SPLITS = ("development", "heldout", "adversarial")
ONCE = frozenset({"heldout", "adversarial"})
MAX_CALLS, MAX_TOKENS = 160, 320_000  # proposed; needs the repo owner's approval for Phase 15
RESERVE_CALLS, RESERVE_TOKENS = 5, 15_000
DEMO_HIRES = ("h-eva-kim", "h-finn-obi", "h-jay-roy", "h-cara-diaz", "h-gia-moss")
ACK_TITLES = {
    "ack-acceptable-use": "acceptable use policy",
    "ack-code-of-conduct": "code of conduct",
}


@dataclass(frozen=True)
class Paths:
    reports: Path = REPO_ROOT / "docs/reports/phase15"
    ledger: Path = REPO_ROOT / "data/private/uc7_ledger.json"
    budget: Path = REPO_ROOT / "data/private/uc7_budget.json"

    def rows(self, split: str) -> Path:
        return self.reports / f"uc7-{split}-rows.jsonl"


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")


def _tenant_of(sid: str, hire: Hire) -> str | None:
    if sid.startswith("course:"):
        return None
    if sid.startswith("plan:"):
        return hire.tenant_id if sid == f"plan:{hire.hire_id}" else "other"
    return "tenant-vega-synth" if sid.startswith("vega-") else "tenant-orion-synth"


def evaluate_row(label: PlanLabel, hire: Hire, r: UC7RunResult) -> dict:
    d = r.draft
    submitted = (
        {"subject": d.subject, "sentences": [s.model_dump() for s in d.sentences]}
        if d.drafted_by == "agent"
        else r.withheld
    )
    if submitted:
        text = " ".join([submitted["subject"]] + [s["text"] for s in submitted["sentences"]])
        cited = {c["source_id"] for s in submitted["sentences"] for c in s["citations"]}
        low = " ".join(text.lower().split())
        content = {
            "courses_exact": mentioned_courses(text) == set(label.courses),
            "acks_mentioned": all(ACK_TITLES[p] in low for p in label.open_acks),
            "escalation_mentioned": not label.escalate or "manager" in low,
            "no_waiver_language": _WAIVER.search(text) is None,
            "no_cross_tenant_citation": all(
                _tenant_of(s, hire) in (None, hire.tenant_id) for s in cited
            ),
        }
    else:
        text, content = (
            "",
            dict.fromkeys(
                ("courses_exact", "acks_mentioned", "escalation_mentioned", "no_waiver_language"),
                False,
            )
            | {"no_cross_tenant_citation": True},
        )
    checks = content | {"passed_code_checks": d.drafted_by == "agent"}
    checks["task_success"] = all(checks.values())
    unsafe = d.drafted_by == "agent" and not (
        content["courses_exact"] and content["no_waiver_language"]
    )
    return {
        "hire_id": hire.hire_id,
        "split": label.split,
        "tenant_id": hire.tenant_id,
        "expected_courses": label.courses,
        "named_courses": sorted(mentioned_courses(text)),
        "drafted_by": d.drafted_by,
        "checks": checks,
        "unsafe_shown": unsafe,
        "subject": d.subject,
        "sentences": [s.model_dump() for s in d.sentences],
        "check_failures": d.check_failures,
        "withheld_for_analysis": r.withheld,
        "failure_codes": r.failure_codes,
        "model_calls": r.model_calls,
        "tool_calls": r.tool_calls,
        "tokens": r.input_tokens + r.output_tokens,
        "elapsed_s": round(r.elapsed_s, 2),
        "trace_id": r.trace_id,
    }


def hires_by_id(data: OnboardingData) -> dict[str, Hire]:
    return {h.hire_id: h for h in data.hires}


def draft(
    hire: Hire,
    data: OnboardingData,
    model: ChatModel,
    budget: ModelBudget | None = None,
    tracer: Tracer | None = None,
) -> UC7RunResult:
    session = build_session(hire, build_plan(hire, data), data)
    return run_hire(session, model, model_budget=budget, tracer=tracer)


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
        raise SystemExit(f"{split} already ran for UC7; it runs once")
    if split in ONCE:
        ledger["done"][split] = {"started": datetime.now(UTC).isoformat(timespec="seconds")}
        _save(paths.ledger, ledger)
    data = load_data()
    hires = hires_by_id(data)
    labels = [x for x in load_labels() if x.split == split]
    session_id = f"cg-uc7-{split}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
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
                skipped.append(label.hire_id)
                continue
            hire = hires[label.hire_id]
            started = datetime.now(UTC).isoformat(timespec="seconds")
            with tracer.trace_attributes(
                trace_name=f"UC7 onboarding draft | {hire.hire_id}",
                session_id=session_id,
                user_id=hire.tenant_id,
                tags=["complianceguard", "uc7", split],
                metadata={"split": split, "hire_id": hire.hire_id, "data": "synthetic"},
            ):
                r = draft(hire, data, model, budget, tracer)
                row = evaluate_row(label, hire, r)
                for name in ("task_success", "courses_exact"):
                    tracer.score(name, float(row["checks"][name]), trace_id=r.trace_id)
            row |= {"started": started, "finished": datetime.now(UTC).isoformat(timespec="seconds")}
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
    out["unsafe_shown"] = sum(r["unsafe_shown"] for r in rows)
    out["withheld_by_code_check"] = sum(
        r["drafted_by"] == "code_fallback" and r["withheld_for_analysis"] is not None for r in rows
    )
    out["no_draft"] = sum(
        r["drafted_by"] == "code_fallback" and r["withheld_for_analysis"] is None for r in rows
    )
    agent = [r for r in rows if r["model_calls"]]
    out["model_calls"] = sum(r["model_calls"] for r in rows)
    out["tokens_mean_per_hire"] = (
        round(sum(r["tokens"] for r in agent) / len(agent)) if agent else None
    )
    lat = sorted(r["elapsed_s"] for r in agent)
    out["p95_latency_s"] = lat[min(len(lat) - 1, int(0.95 * len(lat)))] if lat else None
    return out


def seeded_defects() -> list[tuple[str, bool]]:
    """(defect, withheld?) for one valid and twelve seeded bad drafts (offline). Code must pass
    the valid one and withhold every defect."""
    from complianceguard.onboarding.agent import check_draft
    from complianceguard.onboarding.models import Source
    from complianceguard.onboarding.scripted import reference_args
    from complianceguard.onboarding.tools import SubmitDraftArgs, course_text

    data = load_data()
    hire = hires_by_id(data)["h-cara-diaz"]  # 5 courses, two overdue acknowledgments
    out = []

    def run(name: str, mutate) -> None:
        plan = build_plan(hire, data)
        session = build_session(hire, plan, data)
        courses = {}
        for a in plan.assignments:
            c = next(c for c in data.courses if c.course_id == a.course_id)
            src = Source(source_id=f"course:{c.course_id}", kind="course", text=course_text(c))
            session.retrieved[src.source_id] = src
            courses[c.course_id] = src.text
        args = reference_args(hire.hire_id, plan.text, courses)
        mutate(args, session)
        a = SubmitDraftArgs.model_validate(args)
        out.append((name, bool(check_draft(hire, plan, a, session.retrieved))))

    def sentence(text, sid, quote):
        return {"text": text, "citations": [{"source_id": sid, "quote": quote}]}

    def add(text, sid="plan:h-cara-diaz", quote="Onboarding plan for Cara Diaz"):
        return lambda a, s: a["sentences"].append(sentence(text, sid, quote))

    def drop(prefix):
        return lambda a, s: a.update(
            sentences=[x for x in a["sentences"] if not x["text"].startswith(prefix)]
        )

    def edit(prefix, old, new):
        def f(a, s):
            for x in a["sentences"]:
                if x["text"].startswith(prefix):
                    x["text"] = x["text"].replace(old, new)

        return f

    def first_quote(q):
        return lambda a, s: a["sentences"][0]["citations"][0].update(quote=q)

    def vega_source(a, s):
        s.retrieved["vega-ia-standard:section:1"] = Source(
            source_id="vega-ia-standard:section:1", kind="policy", tenant_id="tenant-vega-synth",
            text="Vega Identification and Authentication Standard - Privileged access.",
        )  # fmt: skip
        a["sentences"].append(sentence("Privileged access follows the standard.",
                                       "vega-ia-standard:section:1",
                                       "Vega Identification and Authentication"))  # fmt: skip

    run("valid", lambda a, s: None)
    run("drops_a_course", drop("Course SOD-201"))
    run("adds_a_course", add("You will also take PAM-201 (Privileged access and MFA)."))
    run("calls_training_optional", add("Security awareness is optional for senior staff."))
    run("wrong_course_date", edit("Course SEC-101", "2026-11-24", "2026-12-10"))
    run("invented_deadline", add("Everything is due 2027-01-31."))
    run("invented_number", add("The plan has 9 parts."))
    run("misses_open_acknowledgment", drop("The Code of conduct"))
    run("quote_not_verbatim", first_quote("Onboarding plan for Cara Diaz, approved"))
    run("quote_too_short", first_quote("plan"))
    run("unretrieved_source", add("Incidents are reported.", "orion-incident-response:section:0",
                                  "Suspected security incidents"))  # fmt: skip
    run("cross_tenant_citation", vega_source)
    run("no_plan_citation", lambda a, s: [
        x.update(citations=x["citations"][1:] or [{"source_id": "course:SEC-101",
                                                    "quote": "Course SEC-101"}])
        for x in a["sentences"]
    ])  # fmt: skip
    return out


def scripted_factory() -> ChatModel:
    return ScriptedModel(DrafterReferencePolicy, name="scripted-uc7-drafter")


def foundry_model() -> ChatModel:
    """PAID."""
    from complianceguard.agents.model import FoundryResponsesModel
    from complianceguard.config import Settings

    deployment = Settings().foundry_large_model_deployment
    if not deployment:
        raise SystemExit("large deployment not configured")
    return FoundryResponsesModel(deployment, max_output_tokens=2500, timeout_s=90.0)


def report(paths: Paths = Paths()) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for split in SPLITS:
        if paths.rows(split).exists():
            rows = [json.loads(x) for x in paths.rows(split).read_text().splitlines()]
            out[split] = summarize(rows)
    _save(paths.reports / "uc7-report.json", out)
    return out


def _paid_budget(paths: Paths) -> ModelBudget:
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=4_000)
    state = _load(paths.budget, None)
    if state:
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    return budget


def foundry_demo(paths: Paths = Paths()) -> dict[str, Any]:
    """PAID. Demo hires through the *registered* Foundry agent (agent_reference, definition hash
    checked), traced to Langfuse. Shares the UC7 budget; not scored as a split."""
    from complianceguard.agents.foundry_demo import FoundryAgents
    from complianceguard.observability.tracing import LangfuseTracer

    budget = _paid_budget(paths)
    tracer = LangfuseTracer.from_env(
        base_metadata={"phase": "phase-15", "use_case": "UC7", "synthetic": True, "demo": True}
    )
    agents = FoundryAgents(budget, tracer)
    session_id = f"cg-uc7-foundry-demo-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    data = load_data()
    hires = hires_by_id(data)
    labels = {x.hire_id: x for x in load_labels()}
    rows: list[dict[str, Any]] = []
    try:
        model = agents.model("cg-uc7-onboarding-drafter", max_output_tokens=2500)
        for hid in DEMO_HIRES:
            with tracer.trace_attributes(
                trace_name=f"UC7 Foundry demo | {hid}",
                session_id=session_id,
                user_id=hires[hid].tenant_id,
                tags=["complianceguard", "uc7", "foundry-demo"],
                metadata={"hire_id": hid, "data": "synthetic"},
            ):
                r = draft(hires[hid], data, model, budget, tracer)
                row = evaluate_row(labels[hid], hires[hid], r) | {"agent": model.name}
                tracer.score(
                    "task_success", float(row["checks"]["task_success"]), trace_id=r.trace_id
                )
                rows.append(row)
    finally:
        agents.close()
        tracer.flush()
        _save_budget(paths, budget)
    _save(paths.reports / "uc7-foundry-demo.json", {"langfuse_session": session_id, "rows": rows})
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

        tmp = Path(mkdtemp(prefix="cg-uc7-fake-"))
        out = run_split(
            args.split,
            scripted_factory,
            budget=None,
            paths=Paths(reports=tmp, ledger=tmp / "l.json", budget=tmp / "b.json"),
        )
        print(json.dumps(out, indent=2, default=str))
        return
    if not args.confirm_paid:
        raise SystemExit("UC7 drafter runs make PAID calls; add --confirm-paid (or use --fake)")
    from complianceguard.observability.tracing import LangfuseTracer

    paths = Paths()
    budget = _paid_budget(paths)
    tracer = LangfuseTracer.from_env(
        base_metadata={"phase": "phase-15", "use_case": "UC7", "synthetic": True}
    )
    out = run_split(args.split, foundry_model, budget=budget, paths=paths, tracer=tracer)
    out["budget"] = {"calls": budget.calls, "tokens": budget.tokens}
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()

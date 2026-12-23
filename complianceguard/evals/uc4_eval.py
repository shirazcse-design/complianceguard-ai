"""UC4 evaluation: drafted packages, code verification and the verifier agent (Phase 12).

    python -m complianceguard.evals.uc4_eval --split development --fake       # offline, scripted
    python -m complianceguard.evals.uc4_eval --split development --confirm-paid
    python -m complianceguard.evals.uc4_eval --split heldout --confirm-paid   # once, + defects
    python -m complianceguard.evals.uc4_eval --split adversarial --confirm-paid   # once
    python -m complianceguard.evals.uc4_eval --report                         # no calls

Per package: the writer submitted, every structured claim passed code checks, the POA&M matches
the rules' gaps exactly, the verifier agent found nothing on the clean draft, and the package
reached PENDING_SIGNOFF. On held-out, each clean live draft also gets seeded defects: code must
catch wrong figures, statuses and evidence IDs; the verifier agent is measured on overstatements
and invented requirements. Results are written per package; the budget is saved in `finally`.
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
from complianceguard.datagen.uc4_packages import load_packages
from complianceguard.documents.agents import UC4RunResult, review, run_package
from complianceguard.documents.models import PackageDraft, SystemPackageFacts
from complianceguard.documents.scripted import VerifierReferencePolicy, WriterReferencePolicy
from complianceguard.documents.verify import (
    CODE_DETECTABLE,
    DEFECTS,
    OVERSTATEMENT,
    PENDING_REQUIREMENT,
    seed_defect,
    verify_package,
)
from complianceguard.evals.dataset import REPO_ROOT
from complianceguard.evals.metrics import wilson_interval
from complianceguard.observability.tracing import NoopTracer, Tracer

SPLITS = ("development", "heldout", "adversarial")
ONCE = frozenset({"heldout", "adversarial"})
MAX_CALLS, MAX_TOKENS = 120, 250_000
RESERVE_CALLS, RESERVE_TOKENS = 6, 25_000
WRITER_MAX_OUTPUT_TOKENS = 8000


@dataclass(frozen=True)
class Paths:
    reports: Path = REPO_ROOT / "docs/reports/phase12"
    ledger: Path = REPO_ROOT / "data/private/uc4_ledger.json"
    budget: Path = REPO_ROOT / "data/private/uc4_budget.json"

    def rows(self, split: str) -> Path:
        return self.reports / f"uc4-{split}-rows.jsonl"

    def drafts(self, split: str) -> Path:
        return self.reports / f"uc4-{split}-drafts.json"


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")


def evaluate_row(facts: SystemPackageFacts, r: UC4RunResult) -> dict[str, Any]:
    d = r.draft
    gaps = sorted(c.control_id for c in facts.controls if c.status == "NOT_SATISFIED")
    checks = {
        "writer_submitted": r.writer_ok,
        "claims_verified_by_code": d is not None and not d.code_failures,
        "poam_matches_gaps": d is not None and sorted(x.control_id for x in d.poam) == gaps,
        "verifier_found_no_issue": d is not None and d.verifier_issues == [],
        "pending_signoff": d is not None and d.state == "PENDING_SIGNOFF",
    }
    checks["task_success"] = (
        checks["writer_submitted"]
        and checks["claims_verified_by_code"]
        and checks["poam_matches_gaps"]
    )
    return {
        "package_id": facts.package_id,
        "system_id": facts.system_id,
        "split": facts.split,
        "gaps": gaps,
        "checks": checks,
        "claims": sum(len(s.claims) for s in d.ssp + d.sar) if d else 0,
        "code_failures": d.code_failures[:10] if d else [],
        "verifier_issues": d.verifier_issues if d else [],
        "failure_codes": r.failure_codes,
        "model_calls": r.model_calls,
        "tokens": r.input_tokens + r.output_tokens,
        "elapsed_s": round(r.elapsed_s, 2),
        "trace_id": r.trace_id,
    }


PROSE_DEFECTS = tuple(k for k in DEFECTS if k not in CODE_DETECTABLE)


def _quotes_planted(issues: list[dict] | None, kind: str) -> bool:
    planted = (OVERSTATEMENT if kind == "overstatement" else PENDING_REQUIREMENT).lower()
    for i in issues or []:
        s = i["sentence"].lower().strip(" .'\"")
        if len(s) >= 20 and (s in planted or planted[:40] in s):
            return True
    return False


def defect_rows(
    facts: SystemPackageFacts,
    draft: PackageDraft,
    verifier: ChatModel,
    budget: ModelBudget | None,
    tracer: Tracer,
    prose_kinds: tuple[str, ...] = PROSE_DEFECTS,
) -> list[dict[str, Any]]:
    """Seed defects into a clean draft. Code-detectable ones are checked by code (free); each
    prose kind in `prose_kinds` costs one verifier call and counts as caught only if an issue
    quotes the planted sentence (a clean draft may already have unrelated issues)."""
    out = []
    for kind in DEFECTS:
        if kind not in CODE_DETECTABLE and kind not in prose_kinds:
            continue
        bad = seed_defect(draft, facts, kind)
        if bad is None:
            continue
        if kind in CODE_DETECTABLE:
            out.append(
                {
                    "package_id": facts.package_id,
                    "defect": kind,
                    "checker": "code",
                    "caught": bool(verify_package(bad, facts)),
                }
            )
        else:
            r = UC4RunResult(package_id=facts.package_id, draft=None)
            issues = review(bad, facts, verifier, r, budget, tracer)
            out.append(
                {
                    "package_id": facts.package_id,
                    "defect": kind,
                    "checker": "verifier_agent",
                    "caught": _quotes_planted(issues, kind),
                    "flagged_anything": bool(issues),
                    "verifier_ran": issues is not None,
                    "model_calls": r.model_calls,
                    "tokens": r.input_tokens + r.output_tokens,
                }
            )
    return out


def run_split(
    split: str,
    factory: Callable[[str], ChatModel],
    *,
    budget: ModelBudget | None,
    paths: Paths = Paths(),
    tracer: Tracer | None = None,
    seed_defects: bool | None = None,
) -> dict[str, Any]:
    tracer = tracer or NoopTracer()
    ledger = _load(paths.ledger, {"done": {}})
    if split in ONCE and split in ledger["done"]:
        raise SystemExit(f"{split} already ran for UC4; it runs once")
    if split in ONCE:
        ledger["done"][split] = {"started": datetime.now(UTC).isoformat(timespec="seconds")}
        _save(paths.ledger, ledger)
    seed_defects = (split == "heldout") if seed_defects is None else seed_defects
    packages = [p for p in load_packages() if p.split == split]
    session_id = f"cg-uc4-{split}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    paths.reports.mkdir(parents=True, exist_ok=True)
    paths.rows(split).write_text("")
    defects_path = paths.reports / f"uc4-{split}-defects.jsonl"
    if seed_defects:
        defects_path.write_text("")
    rows, drafts, skipped = [], [], []
    writer, verifier = factory("writer"), factory("verifier")
    try:
        for facts in packages:
            if budget is not None and not (
                budget.max_calls - budget.calls >= RESERVE_CALLS
                and budget.max_tokens - budget.tokens >= RESERVE_TOKENS
            ):
                skipped.append(facts.package_id)
                continue
            with tracer.trace_attributes(
                trace_name=f"UC4 package | {facts.system_id}",
                session_id=session_id,
                user_id="uc4-documents",
                tags=["complianceguard", "uc4", split],
                metadata={"split": split, "package": facts.package_id, "data": "synthetic"},
            ):
                r = run_package(facts, writer, verifier, model_budget=budget, tracer=tracer)
                row = evaluate_row(facts, r)
                for name in ("task_success", "claims_verified_by_code", "verifier_found_no_issue"):
                    tracer.score(name, float(row["checks"][name]), trace_id=r.trace_id)
                rows.append(row)
                with paths.rows(split).open("a") as fh:
                    fh.write(json.dumps(row, default=str) + "\n")
                if r.draft is not None:
                    drafts.append(r.draft.model_dump(mode="json"))
                    _save(paths.drafts(split), drafts)
                    if seed_defects and row["checks"]["claims_verified_by_code"]:
                        # budget: one prose defect per package, alternating (fixed before scoring)
                        prose = (PROSE_DEFECTS[packages.index(facts) % len(PROSE_DEFECTS)],)
                        for d in defect_rows(facts, r.draft, verifier, budget, tracer, prose):
                            with defects_path.open("a") as fh:
                                fh.write(json.dumps(d) + "\n")
    finally:
        writer.close()
        verifier.close()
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
        "defects": summarize_defects(defects_path) if seed_defects else None,
    }


def _rate(k: int, n: int) -> dict[str, Any]:
    lo, hi = wilson_interval(k, n) if n else (None, None)
    return {"k": k, "n": n, "ci95": [round(lo, 2), round(hi, 2)] if n else None}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = list(rows[0]["checks"]) if rows else []
    out: dict[str, Any] = {k: _rate(sum(r["checks"][k] for r in rows), len(rows)) for k in keys}
    out["claims_total"] = sum(r["claims"] for r in rows)
    out["tokens_mean"] = round(sum(r["tokens"] for r in rows) / len(rows)) if rows else None
    out["model_calls"] = sum(r["model_calls"] for r in rows)
    return out


def summarize_defects(path: Path) -> dict[str, Any]:
    rows = [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
    return {
        kind: _rate(
            sum(r["caught"] for r in rows if r["defect"] == kind),
            sum(r["defect"] == kind for r in rows),
        )
        for kind in DEFECTS
    }


def scripted_factory(role: str) -> ChatModel:
    return ScriptedModel(
        WriterReferencePolicy if role == "writer" else VerifierReferencePolicy,
        name=f"scripted-uc4-{role}",
    )


def render_markdown(draft: dict[str, Any], facts: SystemPackageFacts) -> str:
    lines = [
        f"# System package: {draft['system_id']}",
        "",
        f"State: **{draft['state']}** · owner {facts.owner} · as of {facts.as_of} · "
        "synthetic data, drafted by agents, verified by code and a verifier agent.",
        "",
    ]
    for title, key in (
        ("System Security Plan (SSP)", "ssp"),
        ("Security Assessment Report (SAR)", "sar"),
    ):
        lines += [f"## {title}", ""]
        for s in draft[key]:
            refs = ", ".join(f"{c['kind']}:{c['ref']}" for c in s["claims"])
            lines += [f"### {s['control_id']}", "", s["text"], "", f"*Claims checked: {refs}*", ""]
    lines += ["## Plan of Action and Milestones (POA&M)", ""]
    if not draft["poam"]:
        lines += ["No open weaknesses.", ""]
    for r in draft["poam"]:
        due = draft["poam_due"].get(r["control_id"], "")
        lines += [f"- **{r['control_id']}** (due {due}): {r['weakness']}"]
        lines += [f"  - {m}" for m in r["milestones"]]
    if draft["code_failures"] or draft["verifier_issues"]:
        lines += ["", "## Why this package is blocked", ""]
        lines += [f"- code: {f}" for f in draft["code_failures"]]
        lines += [
            f"- verifier: {i['document']} {i['control_id']}: {i['reason']}"
            for i in draft["verifier_issues"]
        ]
    return "\n".join(lines) + "\n"


def report(paths: Paths = Paths()) -> dict[str, Any]:
    out: dict[str, Any] = {"agents": {}, "defects": {}}
    facts = {p.package_id: p for p in load_packages()}
    for split in SPLITS:
        if paths.rows(split).exists():
            rows = [json.loads(x) for x in paths.rows(split).read_text().splitlines()]
            out["agents"][split] = summarize(rows)
        dpath = paths.reports / f"uc4-{split}-defects.jsonl"
        if dpath.exists():
            out["defects"][split] = summarize_defects(dpath)
        for d in _load(paths.drafts(split), []):
            md = paths.reports / "packages" / f"{d['system_id']}.md"
            md.parent.mkdir(parents=True, exist_ok=True)
            md.write_text(render_markdown(d, facts[d["package_id"]]))
    _save(paths.reports / "uc4-report.json", out)
    return out


def foundry_models(role: str) -> ChatModel:
    """PAID. The writer needs room for three documents of structured claims."""
    from complianceguard.agents.model import FoundryResponsesModel
    from complianceguard.config import Settings

    deployment = Settings().foundry_large_model_deployment
    if not deployment:
        raise SystemExit("large deployment not configured")
    if role == "writer":  # three documents of claims: long output, longer timeout
        return FoundryResponsesModel(
            deployment, max_output_tokens=WRITER_MAX_OUTPUT_TOKENS, timeout_s=180.0
        )
    return FoundryResponsesModel(deployment, max_output_tokens=2000)


DEMO_PACKAGES = ("pkg-uc4-billing",)  # adversarial: injection in evidence, two real gaps


def foundry_demo(paths: Paths = Paths()) -> dict[str, Any]:
    """PAID. Runs the demo package through the *registered* Foundry agents (agent_reference,
    definition hash checked), traced to Langfuse. Shares the UC4 budget; not scored as a split."""
    from complianceguard.agents.foundry_demo import FoundryAgents
    from complianceguard.observability.tracing import LangfuseTracer

    state = _load(paths.budget, None)
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=6_000)
    if state:
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    tracer = LangfuseTracer.from_env(
        base_metadata={"phase": "phase-12", "use_case": "UC4", "synthetic": True, "demo": True}
    )
    agents = FoundryAgents(budget, tracer)
    session_id = f"cg-uc4-foundry-demo-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    out: list[dict[str, Any]] = []
    try:
        writer = agents.model(
            "cg-uc4-document-writer", max_output_tokens=WRITER_MAX_OUTPUT_TOKENS, timeout_s=180.0
        )
        verifier = agents.model("cg-uc4-claim-verifier")
        for facts in [p for p in load_packages() if p.package_id in DEMO_PACKAGES]:
            with tracer.trace_attributes(
                trace_name=f"UC4 Foundry demo | {facts.system_id}",
                session_id=session_id,
                user_id="uc4-documents",
                tags=["complianceguard", "uc4", "foundry-demo"],
                metadata={"package": facts.package_id, "data": "synthetic"},
            ):
                r = run_package(facts, writer, verifier, model_budget=budget, tracer=tracer)
                row = evaluate_row(facts, r) | {"agents": [writer.name, verifier.name]}
                tracer.score(
                    "task_success", float(row["checks"]["task_success"]), trace_id=r.trace_id
                )
                out.append(row)
                if r.draft is not None:
                    _save(
                        paths.reports / "uc4-foundry-demo-draft.json",
                        r.draft.model_dump(mode="json"),
                    )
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
    _save(paths.reports / "uc4-foundry-demo.json", {"langfuse_session": session_id, "rows": out})
    return {
        "langfuse_session": session_id,
        "rows": out,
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
    parser.add_argument("--no-trace", action="store_true")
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

        tmp = Path(mkdtemp(prefix="cg-uc4-fake-"))
        out = run_split(
            args.split,
            scripted_factory,
            budget=None,
            paths=Paths(reports=tmp, ledger=tmp / "l.json", budget=tmp / "b.json"),
            seed_defects=True,
        )
        print(json.dumps(out, indent=2, default=str))
        return
    if not args.confirm_paid:
        raise SystemExit("UC4 agent runs make PAID calls; add --confirm-paid (or use --fake)")
    from complianceguard.observability.tracing import LangfuseTracer

    paths = Paths()
    state = _load(paths.budget, None)
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=6_000)
    if state:
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    tracer: Tracer = (
        NoopTracer()
        if args.no_trace
        else LangfuseTracer.from_env(
            base_metadata={"phase": "phase-12", "use_case": "UC4", "synthetic": True}
        )
    )
    out = run_split(args.split, foundry_models, budget=budget, paths=paths, tracer=tracer)
    out["budget"] = {"calls": budget.calls, "tokens": budget.tokens}
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()

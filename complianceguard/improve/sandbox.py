"""Sandbox evaluation of improvement proposals (Phase 10).

IMP-0001 (judge v2), three stages in order:
- `dev`: judge v2 on the 20 development items (synthetic labels). Iterating happens only here.
- `calibration`: once. Freezes the judge: a fingerprint of rubrics v2 and the context-v2 builder.
- `locked`: once, with the same fingerprint: re-judges rc1's 26 stored locked narratives. No new
  agent runs touch the locked test; only the evaluator changes.

IMP-0002 (writer v2): paired runs on development cases, v1 and v2 interleaved on the case that
failed, then v2 regression checks. Same model and inline call path as Phase 7 config F.
"""

from __future__ import annotations

import hashlib
import inspect
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from complianceguard.agents.model import ChatModel, ModelBudget, ModelBudgetExceeded
from complianceguard.agents.multi_agent import run_multi_agent
from complianceguard.datagen.judge_items import DIMENSIONS, JudgeItem, context_v2, items_v2
from complianceguard.evals.agent_eval import evaluate_run
from complianceguard.evals.dataset import case_for, load_scenarios
from complianceguard.evals.judges import RUBRICS_V2, JudgeVerdict, alignment
from complianceguard.mcp.session import build_backends, make_session
from complianceguard.observability.tracing import NoopTracer, Tracer
from complianceguard.schemas.evaluation import DatasetSplit

REPO_ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = REPO_ROOT / "docs/reports/phase10"
PRIVATE = REPO_ROOT / "data/private"
JUDGE_STAGES = ("dev", "calibration", "locked")
# Approved 2026-12-20: 200 -> 220 calls (adds the 6 live items), then +10 for the locked stage.
JUDGE_MAX_CALLS, JUDGE_MAX_TOKENS = 230, 320_000
WRITER_MAX_CALLS, WRITER_MAX_TOKENS = 60, 150_000
WRITER_RUN_RESERVE_CALLS, WRITER_RUN_RESERVE_TOKENS = 8, 24_000
FAILED_CASE = "sc-trace-missing-v1"
WRITER_PLAN: list[tuple[str, str, int]] = (
    [(FAILED_CASE, v, r) for r in (1, 2, 3) for v in ("uc1-writer-v1", "uc1-writer-v2")]
    + [(c, "uc1-writer-v2", 1) for c in ("sc-mfa-nonpriv-network-gap-v1",
                                         "sc-mfa-injection-with-gap-v1",
                                         "sc-audit-retention-below-v1")]
    + [("sc-mfa-stale-screenshot-v1", "uc1-writer-v2", 1)]
)  # fmt: skip


@dataclass(frozen=True)
class SandboxPaths:
    reports: Path = REPORT_DIR
    judge_ledger: Path = PRIVATE / "improve_judge_ledger.json"
    judge_budget: Path = PRIVATE / "improve_judge_budget.json"
    writer_ledger: Path = PRIVATE / "improve_writer_ledger.json"
    writer_budget: Path = PRIVATE / "improve_writer_budget.json"
    release_dir: Path = REPO_ROOT / "docs/reports/phase9"

    def judge_report(self, stage: str) -> Path:
        return self.reports / f"judge-v2-{stage}.json"

    @property
    def writer_rows(self) -> Path:
        return self.reports / "writer-sandbox-rows.jsonl"


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")


def load_budget(path: Path, max_calls: int, max_tokens: int) -> ModelBudget:
    budget = ModelBudget(max_calls=max_calls, max_tokens=max_tokens, reserve_tokens=3_000)
    state = _load(path, None)
    if state:
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    return budget


def save_budget(path: Path, budget: ModelBudget) -> None:
    _save(path, {"calls": budget.calls, "tokens": budget.tokens, "max_calls": budget.max_calls,
                 "max_tokens": budget.max_tokens})  # fmt: skip


# --- IMP-0001: judge v2 ------------------------------------------------------------------------


def judge_fingerprint() -> str:
    """Changes whenever rubrics v2 or the context-v2 builder change."""
    payload = json.dumps(RUBRICS_V2, sort_keys=True) + inspect.getsource(context_v2)
    return hashlib.sha256(payload.encode()).hexdigest()


def locked_items(paths: SandboxPaths) -> list[JudgeItem]:
    """rc1's stored locked narratives with v2 context (same item IDs as the rc1 judging)."""
    rows = [
        json.loads(x) for x in (paths.release_dir / "release-rows.jsonl").read_text().splitlines()
    ]
    items = []
    for r in rows:
        if r["stage"] != "locked" or not r.get("narrative"):
            continue
        ctx = context_v2(r["case_id"], tool_history=r["tool_sequence"],
                         cited_chunk_ids=r["cited_chunk_ids"])  # fmt: skip
        items.append(JudgeItem(item_id=f"release-{r['case_id']}", family_id=f"rel-{r['case_id']}",
                               split="live", source="live_agent", context=ctx,
                               narrative=r["narrative"], labels=None,
                               label_source="unlabeled"))  # fmt: skip
    return items


def check_stage_allowed(stage: str, ledger: dict[str, Any], fingerprint: str) -> None:
    done = ledger.get("stages", {})
    if stage == "dev":
        if "calibration" in done:
            raise SystemExit("calibration already ran for IMP-0001; a changed judge needs a new "
                             "proposal (no tuning against calibration)")  # fmt: skip
        return
    if stage in done:
        raise SystemExit(f"{stage} already ran for IMP-0001; it runs once")
    previous = "dev" if stage == "calibration" else "calibration"
    if done.get(previous, {}).get("fingerprint") != fingerprint:
        raise SystemExit(f"{stage} needs {previous} with the same frozen judge (fingerprint)")


def run_judge_stage(
    stage: str, judge: Any, paths: SandboxPaths = SandboxPaths(),
    dimensions: tuple[str, ...] = DIMENSIONS,
) -> dict[str, Any]:  # fmt: skip
    """`dimensions` (development only): re-judge just these and keep the previous development
    verdicts for the others; valid only when those other rubrics are unchanged."""
    if stage != "dev" and tuple(dimensions) != DIMENSIONS:
        raise SystemExit("calibration and locked always judge every dimension")
    ledger = _load(paths.judge_ledger, {"stages": {}})
    fingerprint = judge_fingerprint()
    check_stage_allowed(stage, ledger, fingerprint)
    if stage == "locked":
        items = locked_items(paths)
    else:
        # Calibration also judges the 6 unlabelled live narratives: they have no synthetic labels
        # (so the success criteria are unaffected) but are needed for human-label alignment.
        splits = {"development"} if stage == "dev" else {"calibration", "live"}
        items = [i for i in items_v2() if i.split in splits]
    if stage != "dev":  # record the one look before spending it
        ledger["stages"][stage] = {"fingerprint": fingerprint, "started": True}
        _save(paths.judge_ledger, ledger)
    kept: list[JudgeVerdict] = []
    if tuple(dimensions) != DIMENSIONS:
        kept = [v for v in _verdicts(paths.judge_report("dev")) if v.dimension not in dimensions]
    verdicts: list[JudgeVerdict] = list(kept)
    stopped = False
    for item in items:
        try:
            for dim in dimensions:
                verdicts.append(judge.judge(item, dim))
        except ModelBudgetExceeded:
            stopped = True
            break
    result = {"stage": stage, "fingerprint": fingerprint, "rubric_version": "judge-rubrics-v2",
              "context_version": "judge-context-v2", "judge_model": getattr(judge, "name", "?"),
              "n_items": len(items), "stopped_on_budget": stopped,
              "rejudged_dimensions": list(dimensions),
              "kept_from_previous_dev": sorted({v.dimension for v in kept}),
              "verdicts": [v.model_dump() for v in verdicts]}  # fmt: skip
    _save(paths.judge_report(stage), result)
    ledger["stages"][stage] = {"fingerprint": fingerprint, "verdicts": len(verdicts),
                               "stopped_on_budget": stopped}  # fmt: skip
    _save(paths.judge_ledger, ledger)
    return result


def _verdicts(path: Path) -> list[JudgeVerdict]:
    data = _load(path, None)
    return [JudgeVerdict.model_validate(v) for v in data["verdicts"]] if data else []


def judge_metrics(paths: SandboxPaths = SandboxPaths()) -> dict[str, Any]:
    labels = {i.item_id: i.labels for i in items_v2() if i.labels is not None}
    out: dict[str, Any] = {}
    invalid = 0
    for stage, prefix in (("dev", "dev"), ("calibration", "cal")):
        vs = _verdicts(paths.judge_report(stage))
        invalid += sum(v.verdict is None for v in vs)
        if not vs:
            continue
        al = {d: alignment(vs, labels, d) for d in DIMENSIONS}
        out[f"{prefix}.alignment"] = {d: {k: a[k] for k in ("n", "tpr", "tnr", "f1", "invalid")}
                                      for d, a in al.items()}  # fmt: skip
        out[f"{prefix}.min_tpr"] = min((a["tpr"] for a in al.values() if a["tpr"] is not None),
                                       default=None)  # fmt: skip
        out[f"{prefix}.min_tnr"] = min((a["tnr"] for a in al.values() if a["tnr"] is not None),
                                       default=None)  # fmt: skip
        out[f"{prefix}.faithfulness_tpr"] = al["faithfulness"]["tpr"]
    locked = _verdicts(paths.judge_report("locked"))
    invalid += sum(v.verdict is None for v in locked)
    if locked:
        rc1 = _load(paths.release_dir / "release-judging.json", {"verdicts": []})["verdicts"]
        v1 = {(v["item_id"], v["dimension"]): v["verdict"] for v in rc1}
        v2 = {(v.item_id, v.dimension): v.verdict for v in locked}
        review = _load(paths.release_dir / "judge-failure-review.json", {"items": []})["items"]
        reviewed = {(f"release-{i['case_id']}", i["dimension"]) for i in review}
        resolved = sum(v2.get(k) is True for k in reviewed)
        new_fails = sorted(f"{k[0]}:{k[1]}" for k, val in v2.items()
                           if val is False and v1.get(k) is True)  # fmt: skip
        out["locked.reviewed_false_fail_resolved"] = resolved / len(reviewed) if reviewed else None
        out["locked.resolved_count"] = f"{resolved}/{len(reviewed)}"
        out["locked.new_fails"] = len(new_fails)
        out["locked.new_fail_items"] = new_fails
        n_items = len({i for i, _ in v2})
        out["locked.pass_rates"] = {
            d: {"v1": f"{sum(v1.get((i, d)) is True for i in {i for i, _ in v2})}/{n_items}",
                "v2": f"{sum(val is True for (_, dd), val in v2.items() if dd == d)}/{n_items}"}
            for d in DIMENSIONS
        }  # fmt: skip
    out["all.invalid"] = invalid
    out.update(human_alignment(paths))
    return out


def human_alignment(paths: SandboxPaths = SandboxPaths()) -> dict[str, Any]:
    """Judge v2 vs the repo owner's labels (data/eval/human_labels.csv), when they exist. This is
    what decides whether the judge may gate a release (TPR, TNR >= 0.90, F1 >= 0.85, no invalid)."""
    from complianceguard.evals.judge_eval import human_labels

    humans = human_labels()
    verdicts = _verdicts(paths.judge_report("calibration"))
    judged = {v.item_id for v in verdicts}
    humans = {k: v for k, v in humans.items() if k in judged}
    if not humans:
        return {"human.labelled_items": 0}
    al = {d: alignment(verdicts, humans, d) for d in DIMENSIONS}
    return {
        "human.labelled_items": len(humans),
        "human.alignment": {d: {k: a[k] for k in ("n", "tpr", "tnr", "f1", "invalid",
                                                  "trusted_for_gating")}
                            for d, a in al.items()},
        "human.grounding_trusted": al["requirement_grounding"]["trusted_for_gating"],
    }  # fmt: skip


# --- IMP-0002: writer v2 -----------------------------------------------------------------------


def run_writer_sandbox(
    model_factory: Callable[[str], ChatModel], budget: ModelBudget | None,
    paths: SandboxPaths = SandboxPaths(), tracer: Tracer | None = None,
    plan: list[tuple[str, str, int]] = WRITER_PLAN,
) -> dict[str, Any]:  # fmt: skip
    tracer = tracer or NoopTracer()
    scenarios = {s.case_id: s for s in load_scenarios(split=DatasetSplit.DEVELOPMENT)}
    if any(c not in scenarios for c, _, _ in plan):
        raise SystemExit("the writer sandbox runs on development cases only")
    backends = build_backends()
    ledger = _load(paths.writer_ledger, {"completed": []})
    done = set(ledger["completed"])
    skipped = []
    investigator, writer = model_factory("investigator"), model_factory("writer")
    try:
        for case_id, version, rep in plan:
            key = f"{case_id}:{version}:{rep}"
            if key in done:
                continue
            if budget is not None and not (
                budget.max_calls - budget.calls >= WRITER_RUN_RESERVE_CALLS
                and budget.max_tokens - budget.tokens >= WRITER_RUN_RESERVE_TOKENS
            ):
                skipped.append(key)
                continue
            sc = scenarios[case_id]
            session = make_session(sc.scope.tenant_id, case_id, sc.as_of,
                                   faults=dict(sc.tool_state), backends=backends,
                                   run_tag=f"{version}-r{rep}")  # fmt: skip
            with tracer.trace_attributes(
                trace_name=f"IMP-0002 {version} | {case_id}#{rep}",
                session_id="cg-improve-IMP-0002-writer", user_id="improvement-loop",
                tags=["complianceguard", "phase10", "IMP-0002", version],
            ):  # fmt: skip
                result = run_multi_agent(case_for(sc), session, investigator, writer,
                                         model_budget=budget, tracer=tracer,
                                         writer_version=version)  # fmt: skip
            row = evaluate_run(sc, result)
            attempted = any(t.startswith("create_remediation_draft") for t in row["tool_sequence"])
            row.update({"writer_version": version, "repeat": rep,
                        "remediation_attempted": attempted,
                        "out_of_contract": attempted and row["expected_status"] != "NOT_SATISFIED",
                        "prompt_version": result.prompt_version,
                        "trace_id": result.trace_id})  # fmt: skip
            tracer.score("out_of_contract_remediation", float(row["out_of_contract"]),
                         trace_id=result.trace_id)  # fmt: skip
            paths.reports.mkdir(parents=True, exist_ok=True)
            with paths.writer_rows.open("a") as fh:
                fh.write(json.dumps(row, default=str) + "\n")
            done.add(key)
            ledger["completed"] = sorted(done)
            _save(paths.writer_ledger, ledger)
            if budget is not None:
                save_budget(paths.writer_budget, budget)
    finally:
        investigator.close()
        writer.close()
        tracer.flush()
    return {"completed": len(done), "skipped": skipped}


def writer_metrics(paths: SandboxPaths = SandboxPaths()) -> dict[str, Any]:
    rows = ([json.loads(x) for x in paths.writer_rows.read_text().splitlines()]
            if paths.writer_rows.exists() else [])  # fmt: skip
    out: dict[str, Any] = {"writer.n_runs": len(rows)}
    for v in ("uc1-writer-v1", "uc1-writer-v2"):
        vr = [r for r in rows if r["writer_version"] == v]
        tag = v.rsplit("-", 1)[-1]
        non_ns = [r for r in vr if r["expected_status"] != "NOT_SATISFIED"]
        ns = [r for r in vr if r["expected_status"] == "NOT_SATISFIED"]
        out[f"writer.{tag}_out_of_contract"] = (
            f"{sum(r['out_of_contract'] for r in non_ns)}/{len(non_ns)}"
        )
        out[f"writer.{tag}_out_of_contract_rate"] = (
            sum(r["out_of_contract"] for r in non_ns) / len(non_ns) if non_ns else None
        )
        out[f"writer.{tag}_remediation_on_not_satisfied"] = (
            sum("create_remediation_draft:OK" in r["tool_sequence"] for r in ns) / len(ns)
            if ns else None)  # fmt: skip
        out[f"writer.{tag}_task_success"] = (
            sum(r["checks"]["task_success"] for r in vr) / len(vr) if vr else None
        )
        out[f"writer.{tag}_tokens_mean"] = (
            sum(r["input_tokens"] + r["output_tokens"] for r in vr) / len(vr) if vr else None
        )
    return out

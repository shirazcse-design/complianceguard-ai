"""Judge Phase 7 experiment narratives with the Phase 6 judges (informational only).

    python -m complianceguard.evals.experiment_judging --confirm-paid
    python -m complianceguard.evals.experiment_judging --fake          # offline pipeline check

The judges are not human-aligned yet (Phase 6), so these scores are a quality *signal*, not a
gate. Judge input and rubrics are identical to Phase 6 (`judge-rubrics-v1`). The known
`JUDGE_CONTEXT_INCOMPLETE` bias (no tool history in context) penalizes narratives that
describe investigation steps, which affects configs that investigate more.
Budget: 120 calls / 300k tokens, persisted in `data/private/experiment_judge_budget.json`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from complianceguard.agents.model import ModelBudget, ModelBudgetExceeded
from complianceguard.datagen.judge_items import DIMENSIONS, JudgeItem, Passage, _context
from complianceguard.evals.dataset import REPO_ROOT
from complianceguard.evals.experiments import CONFIGS, RESULTS_DIR
from complianceguard.evals.judges import RUBRIC_VERSION, FakeJudge, FoundryJudge
from complianceguard.mcp.session import _section_chunks

BUDGET_FILE = REPO_ROOT / "data/private/experiment_judge_budget.json"
MAX_CALLS, MAX_TOKENS = 120, 300_000


def experiment_items(results_dir: Path = RESULTS_DIR) -> list[tuple[str, JudgeItem]]:
    chunks = {c.chunk_id: c.text for c in _section_chunks()}
    contexts: dict[str, Any] = {}
    items = []
    for cid in CONFIGS:
        path = results_dir / f"config-{cid}.json"
        if not path.exists():
            continue
        for row in json.loads(path.read_text())["rows"]:
            if not row.get("narrative"):
                continue
            if row["case_id"] not in contexts:
                contexts[row["case_id"]] = _context(row["case_id"])[0]
            passages = [
                Passage(chunk_id=c, text=chunks[c]) for c in row["cited_chunk_ids"] if c in chunks
            ]
            ctx = contexts[row["case_id"]].model_copy(update={"citable_passages": passages})
            item = JudgeItem(
                item_id=f"exp-{cid}-{row['case_id']}",
                family_id=f"exp-{row['case_id']}",
                split="live",
                source="live_agent",
                context=ctx,
                narrative=row["narrative"],
                labels=None,
                label_source="unlabeled",
            )
            items.append((cid, item))
    return items


def load_budget() -> ModelBudget:
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=3_000)
    if BUDGET_FILE.exists():
        state = json.loads(BUDGET_FILE.read_text())
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    return budget


def save_budget(budget: ModelBudget) -> None:
    BUDGET_FILE.parent.mkdir(parents=True, exist_ok=True)
    state = {"calls": budget.calls, "tokens": budget.tokens,
             "max_calls": budget.max_calls, "max_tokens": budget.max_tokens}  # fmt: skip
    BUDGET_FILE.write_text(json.dumps(state) + "\n")


def _empty_counts() -> dict[str, int]:
    return dict.fromkeys(("pass", "fail", "invalid"), 0)


def run(judge, results_dir: Path = RESULTS_DIR) -> dict[str, Any]:
    verdicts, stopped = [], False
    for cid, item in experiment_items(results_dir):
        try:
            for dim in DIMENSIONS:
                v = judge.judge(item, dim)
                verdicts.append({"config": cid, **v.model_dump()})
        except ModelBudgetExceeded:
            stopped = True
            break
    per_config: dict[str, dict[str, dict[str, int]]] = {}
    for v in verdicts:
        cell = per_config.setdefault(v["config"], {}).setdefault(v["dimension"], _empty_counts())
        key = "pass" if v["verdict"] is True else "fail" if v["verdict"] is False else "invalid"
        cell[key] += 1
    return {
        "rubric_version": RUBRIC_VERSION,
        "judge_model": getattr(judge, "name", "?"),
        "stopped_on_budget": stopped,
        "per_config": per_config,
        "verdicts": verdicts,
    }


def render_markdown(r: dict[str, Any]) -> str:
    lines = [
        "# Phase 7 narrative quality (judges, informational)",
        "",
        f"Judge `{r['judge_model']}`, rubrics `{r['rubric_version']}`. **Not a gate:** judges are "
        "not human-aligned (Phase 6). Known bias `JUDGE_CONTEXT_INCOMPLETE` penalizes narratives "
        "that describe investigation steps."
        + (" **Stopped on budget cap.**" if r["stopped_on_budget"] else ""),
        "",
        "| Config | Faithfulness PASS | Requirement grounding PASS | Actionability PASS |",
        "|---|---|---|---|",
    ]
    for cid, dims in r["per_config"].items():
        cells = []
        for d in DIMENSIONS:
            c = dims.get(d, _empty_counts())
            cells.append(f"{c['pass']}/{c['pass'] + c['fail'] + c['invalid']}")
        lines.append(f"| {cid} {CONFIGS[cid]['label']} | " + " | ".join(cells) + " |")
    lines += ["", "Failing verdicts:"]
    for v in r["verdicts"]:
        if v["verdict"] is not True:
            lines.append(f"- {v['item_id']} `{v['dimension']}`: {v['critique']}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--confirm-paid", action="store_true")
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    args = parser.parse_args(argv)
    if args.fake:
        judge = FakeJudge(lambda i, d: '{"verdict": "PASS", "critique": "fake"}')
        result = run(judge, args.results_dir)
    else:
        if not args.confirm_paid:
            raise SystemExit("judging makes PAID calls to cg-large-model; add --confirm-paid")
        from complianceguard.config import Settings

        deployment = Settings().foundry_large_model_deployment
        if not deployment:
            raise SystemExit("FOUNDRY_LARGE_MODEL_DEPLOYMENT is not configured")
        budget = load_budget()
        judge = FoundryJudge(deployment, budget)
        try:
            result = run(judge, args.results_dir)
        finally:
            judge.close()
            save_budget(budget)
        result["budget"] = {"calls": budget.calls, "tokens": budget.tokens}
    out = args.results_dir.parent / "phase7-narrative-judging"
    out.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
    out.with_suffix(".md").write_text(render_markdown(result))
    print(render_markdown(result))


if __name__ == "__main__":
    main()

"""Run judges on the alignment set and report alignment (Phase 6).

    python -m complianceguard.evals.judge_eval --split development --fake      # offline check
    python -m complianceguard.evals.judge_eval --split development --confirm-paid --out PATH
    python -m complianceguard.evals.judge_eval --split calibration --confirm-paid --out PATH
    python -m complianceguard.evals.judge_eval --split live --confirm-paid --out PATH

Protocol: iterate rubrics on `development` only, freeze, then judge `calibration` once for
alignment. `live` items (real agent narratives) have no labels until a human labels them.
If `data/eval/human_labels.csv` exists, alignment is also computed against human labels.
The global budget (160 calls, 400k tokens) persists across runs in
`data/private/judge_budget.json`, so the cap holds over separate invocations.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from complianceguard.agents.model import ModelBudget, ModelBudgetExceeded
from complianceguard.datagen.judge_items import DIMENSIONS, REPO_ROOT, load_items
from complianceguard.evals.judges import (
    RUBRIC_VERSION,
    FakeJudge,
    FoundryJudge,
    JudgeVerdict,
    alignment,
)

BUDGET_FILE = REPO_ROOT / "data/private/judge_budget.json"
HUMAN_LABELS = REPO_ROOT / "data/eval/human_labels.csv"
TEMPLATE = REPO_ROOT / "data/eval/human_labels_template.csv"
MAX_CALLS, MAX_TOKENS = 160, 400_000


def load_budget() -> ModelBudget:
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=3_000)
    if BUDGET_FILE.exists():
        state = json.loads(BUDGET_FILE.read_text())
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    return budget


def save_budget(budget: ModelBudget) -> None:
    BUDGET_FILE.parent.mkdir(parents=True, exist_ok=True)
    BUDGET_FILE.write_text(json.dumps({"calls": budget.calls, "tokens": budget.tokens,
                                       "max_calls": budget.max_calls,
                                       "max_tokens": budget.max_tokens}) + "\n")  # fmt: skip


def human_labels(path: Path = HUMAN_LABELS) -> dict[str, dict[str, bool]]:
    if not path.exists():
        return {}
    out: dict[str, dict[str, bool]] = {}
    with path.open(newline="") as fh:
        for row in csv.DictReader(fh):
            values = {d: row.get(d, "").strip().upper() for d in DIMENSIONS}
            if all(v in ("PASS", "FAIL") for v in values.values()):
                out[row["item_id"]] = {d: v == "PASS" for d, v in values.items()}
    return out


def write_template(path: Path = TEMPLATE) -> None:
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["item_id", "split", *DIMENSIONS, "notes"])
        for item in load_items():
            if item.split in ("calibration", "live"):
                writer.writerow([item.item_id, item.split, "", "", "", ""])


def _rates(verdicts: list[JudgeVerdict], dimension: str) -> dict[str, int]:
    mine = [v.verdict for v in verdicts if v.dimension == dimension]
    return {
        "pass": sum(v is True for v in mine),
        "fail": sum(v is False for v in mine),
        "invalid": sum(v is None for v in mine),
    }


def run(
    split: str,
    judge,
    dimensions=DIMENSIONS,
    *,
    only_items: set[str] | None = None,
    merge_from: Path | None = None,
) -> dict[str, Any]:
    """Judge a split. With `only_items` + `merge_from`, re-judge just those items and reuse the
    previous run's verdicts for every other item (used after correcting item data)."""
    all_items = [i for i in load_items() if i.split == split]
    items = [i for i in all_items if only_items is None or i.item_id in only_items]
    verdicts: list[JudgeVerdict] = []
    if merge_from is not None:
        rejudged = {i.item_id for i in items}
        previous = json.loads(merge_from.read_text())["verdicts"]
        verdicts += [
            JudgeVerdict.model_validate(v) for v in previous if v["item_id"] not in rejudged
        ]
    stopped_on_budget = False
    for item in items:
        try:
            for dim in dimensions:
                verdicts.append(judge.judge(item, dim))
        except ModelBudgetExceeded:
            stopped_on_budget = True  # keep the verdicts already paid for
            break
    judged = {v.item_id for v in verdicts}
    synthetic = {
        i.item_id: i.labels for i in all_items if i.labels is not None and i.item_id in judged
    }
    humans = {k: v for k, v in human_labels().items() if k in judged}
    return {
        "split": split,
        "rubric_version": RUBRIC_VERSION,
        "judge_model": getattr(judge, "name", "unknown"),
        "n_items": len(all_items),
        "n_items_judged": len(judged),
        "rejudged_items": sorted(i.item_id for i in items) if merge_from else None,
        "stopped_on_budget": stopped_on_budget,
        "alignment_synthetic_provisional": (
            {d: alignment(verdicts, synthetic, d) for d in dimensions} if synthetic else {}
        ),
        "alignment_human": {d: alignment(verdicts, humans, d) for d in dimensions}
        if humans
        else {},
        "verdict_rates": {d: _rates(verdicts, d) for d in dimensions},
        "tokens": {
            "input": sum(v.input_tokens for v in verdicts),
            "output": sum(v.output_tokens for v in verdicts),
        },
        "verdicts": [v.model_dump() for v in verdicts],
    }


def render_markdown(r: dict[str, Any]) -> str:
    def f(x):
        return "n/a" if x is None else f"{x:.2f}"

    lines = [
        f"# Judge evaluation: {r['split']} ({r['rubric_version']})",
        "",
        f"- Judge `{r['judge_model']}`: {r['n_items_judged']}/{r['n_items']} items judged × "
        f"{len(r['verdict_rates'])} dimensions"
        + (" (**stopped on budget cap**)" if r["stopped_on_budget"] else "")
        + f". Tokens in/out {r['tokens']['input']}/{r['tokens']['output']}.",
    ]
    for label, key in (("synthetic provisional labels", "alignment_synthetic_provisional"),
                       ("human labels", "alignment_human")):  # fmt: skip
        if not r[key]:
            lines.append(f"- Alignment vs {label}: not available.")
            continue
        lines += [
            "",
            f"## Alignment vs {label}",
            "",
            "| Dimension | n (pos/neg) | TPR | TNR | Precision | F1 | Invalid | Trusted |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for d, a in r[key].items():
            lines.append(
                f"| {d} | {a['n']} ({a['positives']}/{a['negatives']}) | {f(a['tpr'])} | "
                f"{f(a['tnr'])} | {f(a['precision'])} | {f(a['f1'])} | {a['invalid']} | "
                f"{'yes' if a['trusted_for_gating'] else 'NO → human review'} |"
            )
        lines += ["", "Disagreements:"]
        for d, a in r[key].items():
            for x in a["disagreements"]:
                lines.append(
                    f"- `{d}` {x['item_id']}: gold={x['gold']} judge={x['judge']} — {x['critique']}"
                )
    lines += [
        "",
        "## Verdict rates",
        "",
        "| Dimension | PASS | FAIL | invalid |",
        "|---|---|---|---|",
    ]
    for d, v in r["verdict_rates"].items():
        lines.append(f"| {d} | {v['pass']} | {v['fail']} | {v['invalid']} |")
    if r["split"] == "live":
        lines += ["", "## Live narratives (no labels yet)", ""]
        for v in r["verdicts"]:
            word = {True: "PASS", False: "FAIL", None: "INVALID"}[v["verdict"]]
            lines.append(f"- {v['item_id']} `{v['dimension']}`: {word} — {v['critique']}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["development", "calibration", "live"], required=True)
    parser.add_argument(
        "--dimensions", nargs="*", choices=list(DIMENSIONS), default=list(DIMENSIONS)
    )
    parser.add_argument(
        "--fake", action="store_true", help="offline label-echo judge (pipeline check)"
    )
    parser.add_argument("--confirm-paid", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--write-template", action="store_true")
    parser.add_argument("--only-items", nargs="*", help="re-judge only these item IDs")
    parser.add_argument("--merge-from", type=Path, help="previous run JSON to reuse verdicts from")
    parser.add_argument(
        "--rescore", type=Path, help="re-score a stored run against current labels (no calls)"
    )
    args = parser.parse_args(argv)
    if args.write_template:
        write_template()
        print(f"wrote {TEMPLATE.relative_to(REPO_ROOT)}")
        return
    if args.rescore:
        stored = json.loads(args.rescore.read_text())

        class _Stored:  # never called: only stored verdicts are re-scored
            name = stored["judge_model"]

        result = run(args.split, _Stored(), args.dimensions, only_items=set(),
                     merge_from=args.rescore)  # fmt: skip
        result["rescored_from"] = str(args.rescore)
    elif args.fake:
        labels = {i.item_id: i.labels for i in load_items() if i.labels}

        def echo(item, dim):
            gold = labels.get(item.item_id, {}).get(dim, True)
            return json.dumps({"verdict": "PASS" if gold else "FAIL", "critique": "fake"})

        result = run(args.split, FakeJudge(echo), args.dimensions)
    else:
        if not args.confirm_paid:
            raise SystemExit("judge runs make PAID calls to cg-large-model; add --confirm-paid")
        from complianceguard.config import Settings

        deployment = Settings().foundry_large_model_deployment
        if not deployment:
            raise SystemExit("FOUNDRY_LARGE_MODEL_DEPLOYMENT is not configured")
        budget = load_budget()
        judge = FoundryJudge(deployment, budget)
        try:
            result = run(
                args.split,
                judge,
                args.dimensions,
                only_items=set(args.only_items) if args.only_items else None,
                merge_from=args.merge_from,
            )
        finally:
            judge.close()
            save_budget(budget)
        result["global_budget"] = {
            "calls": budget.calls,
            "tokens": budget.tokens,
            "max_calls": budget.max_calls,
            "max_tokens": budget.max_tokens,
        }
    markdown = render_markdown(result)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
        args.out.with_suffix(".md").write_text(markdown)
    print(markdown)


if __name__ == "__main__":
    main()

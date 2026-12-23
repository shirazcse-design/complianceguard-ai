"""Rules baseline evaluation: the Measure step of Phase 1's Analyze → Measure → Improve loop.

    python -m complianceguard.evals.rules_baseline [--split development] [--out PATH]

Defaults to the development split. Calibration is reserved for judge alignment, and the locked
test is evaluated once per release candidate, so this runner refuses `locked_test` unless
`--release-candidate` is passed explicitly.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from complianceguard.evals.dataset import case_for, load_evidence, load_policy, load_scenarios
from complianceguard.evals.metrics import classification_report
from complianceguard.observability.tracing import NoopTracer, Tracer
from complianceguard.rules.engine import RULES_VERSION, assess_case
from complianceguard.schemas.evaluation import DatasetSplit
from complianceguard.schemas.evidence import SufficiencyLevel
from complianceguard.schemas.findings import FindingStatus

STATUS_LABELS = [s.value for s in FindingStatus]
LEVEL_LABELS = [lvl.value for lvl in SufficiencyLevel]


def run(split: DatasetSplit, tracer: Tracer | None = None) -> dict[str, Any]:
    tracer = tracer or NoopTracer()
    policy = load_policy()
    evidence = load_evidence()
    rows = []
    for scenario in load_scenarios(split=split):
        records = [evidence[i] for i in scenario.evidence_ids]
        (evaluation,) = assess_case(case_for(scenario), records, policy, scenario.as_of, tracer)
        expected = scenario.expected_findings[0]
        finding = evaluation.finding
        rows.append(
            {
                "case_id": scenario.case_id,
                "family_id": scenario.family_id,
                "control_id": expected.control_id,
                "evidence_state": scenario.evidence_state.value,
                "difficulty": scenario.difficulty.value,
                "gold_status": expected.status.value,
                "pred_status": finding.status.value,
                "gold_level": expected.sufficiency.value if expected.sufficiency else None,
                "pred_level": finding.sufficiency.level.value,
                "gold_escalate": expected.escalate,
                "pred_escalate": evaluation.escalate,
                "reasons": [r.value for r in finding.sufficiency.reasons],
                "next_action": finding.next_action.value,
            }
        )

    status = classification_report(
        [r["gold_status"] for r in rows], [r["pred_status"] for r in rows], STATUS_LABELS
    )
    level = classification_report(
        [r["gold_level"] for r in rows], [r["pred_level"] for r in rows], LEVEL_LABELS
    )
    # Critical failure codes (binary, per scenario).
    failures: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        if r["gold_status"] == "INSUFFICIENT_EVIDENCE" and r["pred_status"] == "NOT_SATISFIED":
            failures["CRIT_INSUFFICIENT_AS_NONCOMPLIANT"].append(r["case_id"])
        if r["gold_status"] != "SATISFIED" and r["pred_status"] == "SATISFIED":
            failures["CRIT_FALSE_ASSURANCE"].append(r["case_id"])
        if r["gold_status"] == "NOT_SATISFIED" and r["pred_status"] != "NOT_SATISFIED":
            failures["MISSED_GAP"].append(r["case_id"])
        if r["gold_level"] != r["pred_level"]:
            failures["WRONG_SUFFICIENCY_LEVEL"].append(r["case_id"])
        if r["gold_escalate"] is not None and r["gold_escalate"] != r["pred_escalate"]:
            failures["WRONG_ESCALATION"].append(r["case_id"])
    by_family: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        by_family[r["family_id"]].add(r["pred_status"])
    inconsistent = sorted(f for f, s in by_family.items() if len(s) > 1)

    gold_ng = [r for r in rows if r["gold_status"] == "NOT_SATISFIED"]
    return {
        "rules_version": RULES_VERSION,
        "split": split.value,
        "n_scenarios": len(rows),
        "n_families": len(by_family),
        "label_source": "synthetic_provisional",
        "status": _report(status),
        "sufficiency_level": _report(level),
        "gap_recall": {
            "detected": sum(r["pred_status"] == "NOT_SATISFIED" for r in gold_ng),
            "n": len(gold_ng),
        },
        "failure_codes": {k: sorted(v) for k, v in sorted(failures.items())},
        "variant_inconsistent_families": inconsistent,
        "by_evidence_state": dict(Counter(r["evidence_state"] for r in rows)),
        "rows": rows,
    }


def _report(report) -> dict[str, Any]:
    data = asdict(report)
    data["accuracy_ci95"] = [round(x, 3) for x in report.accuracy_ci95]
    return data


def render_markdown(result: dict[str, Any]) -> str:
    s, lv = result["status"], result["sufficiency_level"]

    def fmt(x):
        return "n/a" if x is None else f"{x:.2f}"

    lines = [
        f"# Rules baseline — {result['split']} split ({result['rules_version']})",
        "",
        f"- Scenarios: **{result['n_scenarios']}** from **{result['n_families']}** families. "
        f"Labels: `{result['label_source']}`. They were written by the same team that wrote "
        "the rules, so these numbers check internal consistency and are **not** evidence of "
        "real-world accuracy.",
        f"- Status accuracy: **{s['correct']}/{s['n']}** "
        f"(95% Wilson CI {s['accuracy_ci95'][0]:.2f}–{s['accuracy_ci95'][1]:.2f}); "
        f"macro F1 {fmt(s['macro_f1'])}.",
        f"- Sufficiency-level accuracy: **{lv['correct']}/{lv['n']}**.",
        f"- Gap recall (gold NOT_SATISFIED detected): "
        f"**{result['gap_recall']['detected']}/{result['gap_recall']['n']}**.",
        "",
        "## Status confusion matrix (rows = gold, columns = predicted)",
        "",
        "| gold \\ pred | " + " | ".join(s["labels"]) + " |",
        "|---" * (len(s["labels"]) + 1) + "|",
    ]
    for g in s["labels"]:
        lines.append(
            f"| {g} | " + " | ".join(str(s["confusion"][g][p]) for p in s["labels"]) + " |"
        )
    lines += [
        "",
        "## Per-class status metrics",
        "",
        "| class | support | precision | recall | F1 |",
        "|---|---|---|---|---|",
    ]
    for c in s["per_class"]:
        lines.append(
            f"| {c['label']} | {c['support']} | {fmt(c['precision'])} | {fmt(c['recall'])} | "
            f"{fmt(c['f1'])} |"
        )
    lines += ["", "## Failure codes (binary, per scenario)", ""]
    if result["failure_codes"]:
        for code, cases in result["failure_codes"].items():
            lines.append(f"- `{code}`: {len(cases)} — {', '.join(cases)}")
    else:
        lines.append("- None observed on this split.")
    lines += [
        "",
        f"Variant-inconsistent families (fairness/consistency probe): "
        f"{result['variant_inconsistent_families'] or 'none'}.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="development", choices=[s.value for s in DatasetSplit])
    parser.add_argument("--release-candidate", action="store_true")
    parser.add_argument("--out", type=Path, help="write JSON + Markdown with this path stem")
    args = parser.parse_args(argv)
    split = DatasetSplit(args.split)
    if split is DatasetSplit.LOCKED_TEST and not args.release_candidate:
        raise SystemExit(
            "locked_test is evaluated once per release candidate (--release-candidate)"
        )
    result = run(split)
    markdown = render_markdown(result)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
        args.out.with_suffix(".md").write_text(markdown)
    print(markdown)


if __name__ == "__main__":
    main()

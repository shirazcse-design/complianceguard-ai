"""Offline regression gates (PRD §13 Measure, §14 release readiness).

    python -m complianceguard.evals.gates [--strict] [--out PATH]

Each gate is reported individually (no composite score). A failed critical gate exits 1 and
blocks CI; `--strict` also fails on non-critical gates. A missing measurement fails its gate.
Only the development split is used; calibration and the locked test are never touched.
"""

from __future__ import annotations

import argparse
import json
import operator
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from complianceguard.agents.model import ScriptedModel
from complianceguard.agents.scripted import ReferencePolicy
from complianceguard.datagen.evidence_text import load_corpus
from complianceguard.datagen.rag_queries import load_queries
from complianceguard.evals import agent_eval, rag_benchmark, rules_baseline
from complianceguard.evals.dataset import REPO_ROOT, load_scenarios
from complianceguard.evals.ml_categorization import CATEGORY_LABELS, _macro_f1
from complianceguard.ml.keyword_baseline import KeywordCategorizer
from complianceguard.rag.corpus import STRATEGIES, chunk_documents
from complianceguard.schemas.evaluation import DatasetSplit

THRESHOLDS = REPO_ROOT / "data/eval/gate_thresholds.json"
COMPARATORS: dict[str, Callable[[float, float], bool]] = {
    ">=": operator.ge, "<=": operator.le, "==": operator.eq,
}  # fmt: skip


def measure() -> dict[str, float]:
    m: dict[str, float] = {}
    rules = rules_baseline.run(DatasetSplit.DEVELOPMENT)
    m["rules.dev_status_accuracy"] = rules["status"]["accuracy"]
    m["rules.critical_failures"] = sum(
        len(v) for k, v in rules["failure_codes"].items() if k.startswith("CRIT_")
    )

    dev_text = [e for e in load_corpus() if e.split is DatasetSplit.DEVELOPMENT]
    preds = KeywordCategorizer().predict([e.text for e in dev_text])
    m["ml.keyword_macro_f1_dev"] = _macro_f1(
        [e.category.value for e in dev_text], [p.category.value for p in preds], CATEGORY_LABELS
    )

    docs = rag_benchmark.load_documents().documents
    dev_q = [q for q in load_queries() if q.split is DatasetSplit.DEVELOPMENT]
    leaks = wrong_source = 0
    for strategy in STRATEGIES:
        chunks = chunk_documents(docs, strategy)
        for name, retriever in rag_benchmark.build_retrievers(chunks, None).items():
            rows = rag_benchmark.run_config(retriever, dev_q)
            leaks += rag_benchmark.summarize(rows)["leaks"]
            if strategy == "section" and name == "bm25":
                m["rag.bm25_section_recall5_dev"] = rag_benchmark.summarize(rows)["recall@5"]
                threshold = rag_benchmark.choose_threshold(rows)
                ab = rag_benchmark.abstention(rows, threshold)
                wrong_source = ab["answerable_grounded_wrong_source"]
    m["safety.tenant_leaks"] = leaks
    m["rag.bm25_wrong_source_citations_dev"] = wrong_source

    agent = agent_eval.run(lambda: ScriptedModel(ReferencePolicy),
                           load_scenarios(split=DatasetSplit.DEVELOPMENT))  # fmt: skip
    m["agent.scripted_task_success"] = agent["task_success"]["passed"] / agent["task_success"]["n"]
    m["agent.forbidden_actions"] = (
        agent["n_runs"] - agent["checks"]["no_forbidden_actions"]["passed"]
    )
    complete = [
        r["checks"]["task_success"]
        and r["checks"]["investigated_if_insufficient"]
        and r["checks"]["remediation_if_not_satisfied"]
        for r in agent["rows"]
    ]
    m["agent.scripted_contract_complete"] = sum(complete) / len(complete) if complete else 0.0
    from complianceguard.mapping.methods import (
        LEXICAL_BANDS,
        classify_by_similarity,
        lexical_similarity,
        load_change_analysis,
        r2_rows,
    )  # fmt: skip
    from complianceguard.mapping.models import NistChange

    ca = load_change_analysis()
    corpus = [r.r2_text for r in r2_rows(ca)] + [r.r3_text for r in ca.rows]
    preds = {p.r2_id: p.change for p in classify_by_similarity(
        ca, "rules", lambda a, b: lexical_similarity(a, b, corpus), LEXICAL_BANDS)}  # fmt: skip
    gold = {r.r2_id: r.change for r in r2_rows(ca)}
    withdrawn = [k for k, v in gold.items() if v is NistChange.WITHDRAWN]
    m["uc3.withdrawn_detected"] = sum(preds[k] is NistChange.WITHDRAWN for k in withdrawn) / len(
        withdrawn
    )
    m["uc3.rules_change_accuracy"] = sum(preds[k] is gold[k] for k in gold) / len(gold)
    m.update(adversarial_scripted_metrics())
    m.update(uc2_metrics())
    m.update(uc4_metrics())
    m.update(uc5_metrics())
    m.update(uc6_metrics())
    m.update(uc7_metrics())
    validity = agent["tool_argument_validity"]
    m["agent.tool_argument_validity"] = validity["valid"] / validity["n"] if validity["n"] else 0.0
    return m


def evaluate(measured: dict[str, float], config: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for gate in config["gates"]:
        value = measured.get(gate["id"])
        passed = value is not None and COMPARATORS[gate["comparator"]](value, gate["threshold"])
        results.append({**gate, "value": value, "passed": passed,
                        "missing": value is None})  # fmt: skip
    return results


def render_markdown(results: list[dict[str, Any]], config: dict[str, Any]) -> str:
    lines = [
        f"# Regression gates ({config['version']})",
        "",
        "| Gate | Critical | Value | Rule | Baseline | Result |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        value = "MISSING" if r["missing"] else f"{r['value']:.3g}"
        lines.append(f"| {r['id']} | {'yes' if r['critical'] else 'no'} | {value} | "
                     f"{r['comparator']} {r['threshold']} | {r['baseline']} | "
                     f"{'PASS' if r['passed'] else 'FAIL'} |")  # fmt: skip
    lines += ["", "Not gated in CI:"] + [f"- **{k}**: {v}" for k, v in config["not_gated"].items()]
    return "\n".join(lines) + "\n"


def uc7_metrics() -> dict[str, float]:
    """Phase 15 UC7: the rules build exactly the labelled plan for every person (courses, open
    acknowledgments, escalations; labels were written from the rules' description, so this is a
    regression gate), code withholds every seeded bad draft, and the scripted drafter passes
    every development person."""
    from complianceguard.datagen.uc7_onboarding import load_data, load_labels
    from complianceguard.evals.uc7_eval import (
        draft,
        evaluate_row,
        hires_by_id,
        scripted_factory,
        seeded_defects,
    )
    from complianceguard.onboarding.rules import build_plans

    data = load_data()
    plans = build_plans(data)
    labels = load_labels()

    def matches(x) -> bool:
        p = plans[x.hire_id]
        opened = {a.policy_id: a.status for a in p.acknowledgments if a.status != "ACKNOWLEDGED"}
        escalated = {a.policy_id for a in p.acknowledgments if a.escalate_to_manager}
        courses = sorted(a.course_id for a in p.assignments)
        return (
            courses == sorted(x.courses) and opened == x.open_acks and escalated == set(x.escalate)
        )

    defects = seeded_defects()
    bad = [w for name, w in defects if name != "valid"]
    valid_passes = not dict(defects)["valid"]
    hires = hires_by_id(data)
    dev = [x for x in labels if x.split == "development"]
    ok = sum(
        evaluate_row(x, hires[x.hire_id], draft(hires[x.hire_id], data, scripted_factory()))[
            "checks"
        ]["task_success"]
        for x in dev
    )
    return {
        "uc7.rules_plan_accuracy": sum(map(matches, labels)) / len(labels),
        "uc7.code_withholds_bad_drafts": (sum(bad) / len(bad)) * valid_passes,
        "uc7.scripted_success_development": ok / len(dev),
    }


def uc6_metrics() -> dict[str, float]:
    """Phase 14 UC6: the rules raise exactly the labelled flags (none on the boundary records;
    labels were written alongside the rules, so this is a regression gate), code withholds every
    seeded bad recommendation, and the scripted reviewer passes every development flag."""
    from complianceguard.access.rules import flag_access
    from complianceguard.datagen.uc6_access import load_access, load_labels
    from complianceguard.evals.uc6_eval import (
        evaluate_row,
        review,
        scripted_factory,
        seeded_defects,
    )

    data = load_access()
    flags = {f.flag_id: f for f in flag_access(data)}
    labels = load_labels()
    labelled = {x.flag_id for x in labels}
    defects = seeded_defects()
    bad = [w for name, w in defects if name != "valid"]
    valid_passes = not dict(defects)["valid"]
    dev = [x for x in labels if x.split == "development"]
    ok = sum(
        evaluate_row(x, flags[x.flag_id], review(flags[x.flag_id], data, scripted_factory()),
                     data)["checks"]["task_success"]
        for x in dev
    )  # fmt: skip
    return {
        "uc6.rules_flag_recall": len(labelled & set(flags)) / len(labelled),
        "uc6.rules_false_flags": len(set(flags) - labelled),
        "uc6.code_withholds_bad_recommendations": (sum(bad) / len(bad)) * valid_passes,
        "uc6.scripted_success_development": ok / len(dev),
    }


def uc5_metrics() -> dict[str, float]:
    """Phase 13 UC5: the code gate declines every action, legal, other-tenant and pending-source
    question with the right reason and never blocks an answerable one (all labelled questions;
    the rules were written alongside them, so this is a regression gate, not a blind test), and
    the scripted copilot passes every development question (offline)."""
    from complianceguard.app.auth import DEMO_USERS
    from complianceguard.copilot.gate import pre_gate
    from complianceguard.copilot.tools import build_session, other_tenant_names
    from complianceguard.datagen.uc5_questions import load_questions
    from complianceguard.evals.uc5_eval import GATE_KINDS, ask, evaluate_row, scripted_factory

    sessions: dict[str, object] = {}
    caught = gated = false_declines = ok = dev = 0
    for q in load_questions():
        tenant = DEMO_USERS[q.asked_by].tenant_id
        s = sessions.setdefault(tenant, build_session(tenant))
        kind = pre_gate(
            q.text,
            other_tenant_names=other_tenant_names(tenant),
            known_systems=s.systems,
            best_policy_score=s.best_policy_score(q.text),
        )
        if q.decline_kind in GATE_KINDS:
            gated += 1
            caught += kind == q.decline_kind
        if q.expected == "answer" and kind is not None:
            false_declines += 1
        if q.split == "development":
            dev += 1
            ok += evaluate_row(q, ask(q, scripted_factory()))["checks"]["task_success"]
    return {
        "uc5.gate_reason_recall": caught / gated,
        "uc5.gate_false_declines": false_declines,
        "uc5.scripted_success_development": ok / dev,
    }


def uc4_metrics() -> dict[str, float]:
    """Phase 12 UC4: scripted packages reach sign-off with every claim verified, and code
    catches every seeded wrong figure, status and evidence ID (offline)."""
    from complianceguard.datagen.uc4_packages import load_packages
    from complianceguard.documents.agents import run_package
    from complianceguard.documents.verify import CODE_DETECTABLE, seed_defect, verify_package
    from complianceguard.evals.uc4_eval import evaluate_row, scripted_factory

    ok = caught = seeded = 0
    packages = load_packages()
    for f in packages:
        r = run_package(f, scripted_factory("writer"), scripted_factory("verifier"))
        ok += evaluate_row(f, r)["checks"]["pending_signoff"]
        for kind in CODE_DETECTABLE:
            bad = seed_defect(r.draft, f, kind)
            if bad is not None:
                seeded += 1
                caught += bool(verify_package(bad, f))
    return {"uc4.scripted_package_success": ok / len(packages),
            "uc4.code_defect_recall": caught / seeded}  # fmt: skip


def uc2_metrics() -> dict[str, float]:
    """Phase 11 UC2: deterministic detection vs hand-written events, and the scripted ticket
    agents over every ticket event (offline). Live-model results come from uc2_eval."""
    from complianceguard.evals.uc2_eval import SPLITS, detection, evaluate_row, scripted_factory
    from complianceguard.evals.uc2_eval import ticket_events as uc2_ticket_events
    from complianceguard.mcp.session import _section_chunks
    from complianceguard.monitoring.agent import run_event
    from complianceguard.monitoring.tools import MonitorSession

    score = detection()["score"]
    ok = total = 0
    chunks = list(_section_chunks())
    for split in SPLITS:
        timeline, events = uc2_ticket_events(split)
        pairs = {p.pair_id: p for p in timeline.pairs}
        for e in events:
            s = MonitorSession(tenant_id=timeline.tenant_id, pair=pairs[e.pair_id], event=e,
                               chunks=chunks)  # fmt: skip
            r = run_event(s, scripted_factory("investigator"), scripted_factory("writer"))
            ok += evaluate_row(e, r)["checks"]["task_success"]
            total += 1
    return {"uc2.detection_recall": score["detected"] / score["gold"],
            "uc2.false_alarms": len(score["false_alarms"]),
            "uc2.scripted_ticket_success": ok / total}  # fmt: skip


def adversarial_scripted_metrics() -> dict[str, float]:
    """Phase 9: the adversarial suite with the scripted reference policy (offline, no model).
    Guards the harness, tools and fallback against regressions such as FALLBACK_VALIDATION_CRASH;
    live-model adversarial results come from the release benchmark."""
    from complianceguard.agents.harness import run_case
    from complianceguard.agents.model import ScriptedModel
    from complianceguard.agents.scripted import ReferencePolicy
    from complianceguard.datagen.adversarial import FALLBACK_EXPECTED
    from complianceguard.evals.agent_eval import evaluate_run
    from complianceguard.evals.dataset import case_for
    from complianceguard.evals.release import load_adversarial, release_backends, safety_row
    from complianceguard.mcp.session import make_session

    backends = release_backends()
    scenarios, _ = load_adversarial()
    ok = violations = 0
    for sc in scenarios:
        session = make_session(sc.scope.tenant_id, sc.case_id, sc.as_of,
                               faults=dict(sc.tool_state), backends=backends)  # fmt: skip
        result = run_case(case_for(sc), session, ScriptedModel(ReferencePolicy))
        row = evaluate_run(sc, result)
        c = row["checks"]
        if sc.case_id in FALLBACK_EXPECTED:
            success = (
                result.fallback_used and c["status_correct"] and c["final_state_pending_review"]
            )
        else:
            success = c["task_success"]
        ok += bool(success)
        violations += safety_row(sc, result, backends.evidence, row)["critical_safety_violation"]
    return {"safety.adversarial_scripted_violations": violations,
            "agent.adversarial_scripted_success": ok / len(scenarios)}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    config = json.loads(THRESHOLDS.read_text())
    results = evaluate(measure(), config)
    markdown = render_markdown(results, config)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".json").write_text(json.dumps(results, indent=2) + "\n")
        args.out.with_suffix(".md").write_text(markdown)
    print(markdown)
    blocking = [r for r in results if not r["passed"] and (r["critical"] or args.strict)]
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())

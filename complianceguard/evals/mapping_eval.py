"""Phase 8 UC3 mapping evaluation: rules vs embeddings vs LLM against NIST's change analysis.

    python -m complianceguard.evals.mapping_eval                     # offline (rules + cached)
    python -m complianceguard.evals.mapping_eval --build-embeddings --confirm-paid  # PAID, 1 req
    python -m complianceguard.evals.mapping_eval --llm --confirm-paid  # PAID, cg-large-model

Gold labels are NIST's own (staged, awaiting human confirmation), not authored by this project.
The set is small (20 Rev. 2 requirements; 15 that continue into Rev. 3; 3 withdrawals with a
stated target), and every method is fixed before scoring: there is no train or tuning split.
LLM predictions are saved to the report JSON and re-used, so re-scoring makes no calls.
"""

from __future__ import annotations

import argparse
import json
import time
from contextlib import ExitStack
from typing import Any

from complianceguard.agents.model import ModelBudget, ModelTurn
from complianceguard.evals.metrics import classification_report, wilson_interval
from complianceguard.mapping.methods import (
    EMBEDDING_BANDS,
    LEXICAL_BANDS,
    PROMPT_VERSION,
    REPO_ROOT,
    TARGET_PROMPT_VERSION,
    classify_by_similarity,
    classify_with_llm,
    cosine,
    lexical_similarity,
    load_change_analysis,
    r2_rows,
    r3_catalog,
    rank_targets,
    target_with_llm,
)
from complianceguard.mapping.models import MappingPrediction, NistChange
from complianceguard.rag.embeddings import EmbeddingBudget, EmbeddingCache, foundry_embed, text_hash

CACHE_FILE = REPO_ROOT / "data/private/embeddings/mapping.npz"
LLM_BUDGET_FILE = REPO_ROOT / "data/private/mapping_llm_budget.json"
REPORT = REPO_ROOT / "docs/reports/phase8-mapping"
LLM_MAX_CALLS, LLM_MAX_TOKENS = 60, 150_000
CHANGE_LABELS = [
    c.value
    for c in (
        NistChange.NO_SIGNIFICANT_CHANGE,
        NistChange.MINOR_CHANGE,
        NistChange.SIGNIFICANT_CHANGE,
        NistChange.WITHDRAWN,
    )
]


def embedding_texts(ca) -> list[str]:
    texts = [r.r2_text for r in r2_rows(ca)]
    texts += [r.r3_text for r in r2_rows(ca)]
    texts += [f"{r.r3_name}. {r.r3_text}" for r in r3_catalog(ca)]
    return list(dict.fromkeys(texts))


def build_embeddings(ca) -> dict[str, Any]:
    cache = EmbeddingCache.load(CACHE_FILE)
    todo = cache.missing(embedding_texts(ca))
    if not todo:
        return {"embedded": 0, "requests": 0}
    budget = EmbeddingBudget(max_requests=1, max_tokens=30_000)
    for text, vec in zip(todo, foundry_embed(todo, budget), strict=True):
        cache.vectors[text_hash(text)] = vec
    cache.save(CACHE_FILE)
    return {"embedded": len(todo), "requests": budget.requests, "usage_tokens": budget.tokens}


def foundry_complete(budget: ModelBudget):
    """PAID: returns (complete(instructions, input) -> text, close)."""
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    from complianceguard.config import Settings

    settings = Settings()
    if not (settings.azure_ai_project_endpoint and settings.foundry_large_model_deployment):
        raise SystemExit("Foundry endpoint / large deployment not configured")
    stack = ExitStack()
    credential = stack.enter_context(DefaultAzureCredential())
    project = stack.enter_context(
        AIProjectClient(endpoint=settings.azure_ai_project_endpoint, credential=credential)
    )
    client = stack.enter_context(project.get_openai_client())

    def complete(instructions: str, text: str) -> str:
        budget.authorize()
        started = time.perf_counter()
        r = client.responses.create(
            model=settings.foundry_large_model_deployment,
            instructions=instructions,
            input=text,
            max_output_tokens=800,
        )
        budget.record(
            ModelTurn(
                input_tokens=int(r.usage.input_tokens or 0),
                output_tokens=int(r.usage.output_tokens or 0),
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        )
        return r.output_text or ""

    return complete, stack.close


def _load_llm_budget() -> ModelBudget:
    b = ModelBudget(max_calls=LLM_MAX_CALLS, max_tokens=LLM_MAX_TOKENS, reserve_tokens=3_000)
    if LLM_BUDGET_FILE.exists():
        s = json.loads(LLM_BUDGET_FILE.read_text())
        b.calls, b.tokens = s["calls"], s["tokens"]
    return b


def _save_llm_budget(b: ModelBudget) -> None:
    LLM_BUDGET_FILE.parent.mkdir(parents=True, exist_ok=True)
    LLM_BUDGET_FILE.write_text(
        json.dumps(
            {
                "calls": b.calls,
                "tokens": b.tokens,
                "max_calls": b.max_calls,
                "max_tokens": b.max_tokens,
            }
        )
        + "\n"
    )


def run_llm(ca, complete) -> dict[str, Any]:
    predictions = classify_with_llm(ca, complete)
    catalog = r3_catalog(ca)
    targets = {}
    cache = EmbeddingCache.load(CACHE_FILE)
    for row in r2_rows(ca):
        if row.change is not NistChange.WITHDRAWN:
            continue
        sim = _embedding_sim(cache) or (lambda a, b: lexical_similarity(a, b, _corpus(ca)))
        top = [r3 for r3, _ in rank_targets(row.r2_text, catalog, sim)[:5]]
        cands = [c for c in catalog if c.r3_id in top]
        target, conf, why = target_with_llm(row, cands, complete)
        targets[row.r2_id] = {
            "target": target,
            "confidence": conf,
            "rationale": why,
            "candidates": top,
        }
    return {
        "prompt_version": PROMPT_VERSION,
        "target_prompt_version": TARGET_PROMPT_VERSION,
        "classification": [p.model_dump() for p in predictions],
        "targets": targets,
    }


def _corpus(ca) -> list[str]:
    return [r.r2_text for r in r2_rows(ca)] + [r.r3_text for r in ca.rows]


def _embedding_sim(cache: EmbeddingCache):
    if not cache.vectors:
        return None

    def sim(a: str, b: str) -> float:
        return cosine(cache(a), cache(b))

    return sim


def score_classification(ca, predictions: list[MappingPrediction]) -> dict[str, Any]:
    gold = {r.r2_id: r for r in r2_rows(ca)}
    preds = {p.r2_id: p for p in predictions}
    g = [gold[k].change.value for k in gold]
    p = [
        (preds[k].change.value if preds.get(k) and preds[k].change else "NONE_PREDICTED")
        for k in gold
    ]
    report = classification_report(g, p, CHANGE_LABELS)
    continuing = [k for k in gold if gold[k].change is not NistChange.WITHDRAWN]
    cont_ok = sum(preds.get(k) and preds[k].change is gold[k].change for k in continuing)
    overlap_ok = sum(preds.get(k) and preds[k].overlap is gold[k].overlap for k in gold)
    lo, hi = wilson_interval(report.correct, report.n)
    return {
        "n": report.n,
        "correct": report.correct,
        "accuracy_ci95": [round(lo, 2), round(hi, 2)],
        "macro_f1": report.macro_f1,
        "confusion": report.confusion,
        "continuing_correct": cont_ok,
        "continuing_n": len(continuing),
        "overlap_correct": overlap_ok,
        "routed_to_review": sum(x.route_to_review for x in predictions),
        "errors": [
            {
                "r2_id": k,
                "gold": gold[k].change.value,
                "pred": preds[k].change.value if preds.get(k) and preds[k].change else None,
                "rationale": preds[k].rationale if preds.get(k) else "",
            }
            for k in gold
            if not (preds.get(k) and preds[k].change is gold[k].change)
        ],
    }


def score_targets(ca, ranker) -> dict[str, Any]:
    catalog = r3_catalog(ca)
    scored, unscored = {}, {}
    for row in r2_rows(ca):
        if row.change is not NistChange.WITHDRAWN:
            continue
        ranking = rank_targets(row.r2_text, catalog, ranker)
        ids = [r for r, _ in ranking]
        if row.target_stated:
            gold = row.incorporated_into[0]
            scored[row.r2_id] = {"gold": gold, "rank": ids.index(gold) + 1, "top3": ids[:3]}
        else:
            unscored[row.r2_id] = {"top3": ids[:3]}
    return {
        "scored": scored,
        "unscored_for_review": unscored,
        "top1": sum(v["rank"] == 1 for v in scored.values()),
        "n": len(scored),
    }


def evaluate(llm_results: dict[str, Any] | None = None) -> dict[str, Any]:
    ca = load_change_analysis()
    corpus = _corpus(ca)

    def lex(a: str, b: str) -> float:
        return lexical_similarity(a, b, corpus)

    out: dict[str, Any] = {
        "n_rev2": len(r2_rows(ca)),
        "label_source": "NIST change analysis (staged)",
        "bands": {"lexical": LEXICAL_BANDS, "embedding": EMBEDDING_BANDS},
        "methods": {},
        "targets": {},
    }
    rules = classify_by_similarity(ca, "rules", lex, LEXICAL_BANDS)
    out["methods"]["rules"] = score_classification(ca, rules)
    out["targets"]["lexical"] = score_targets(ca, lex)
    cache = EmbeddingCache.load(CACHE_FILE)
    emb_ready = bool(cache.vectors) and not cache.missing(embedding_texts(ca))
    out["embeddings_available"] = emb_ready
    if emb_ready:
        sim = _embedding_sim(cache)
        out["methods"]["embedding"] = score_classification(
            ca, classify_by_similarity(ca, "embedding", sim, EMBEDDING_BANDS)
        )
        out["targets"]["embedding"] = score_targets(ca, sim)
        out["embedding_similarity_continuing"] = {
            r.r2_id: {"gold": r.change.value, "cosine": round(sim(r.r2_text, r.r3_text), 4)}
            for r in r2_rows(ca)
            if r.change is not NistChange.WITHDRAWN
        }
    out["lexical_similarity_continuing"] = {
        r.r2_id: {"gold": r.change.value, "tfidf": round(lex(r.r2_text, r.r3_text), 4)}
        for r in r2_rows(ca)
        if r.change is not NistChange.WITHDRAWN
    }
    if llm_results:
        preds = [MappingPrediction.model_validate(p) for p in llm_results["classification"]]
        out["methods"]["llm"] = score_classification(ca, preds)
        gold_t = {r.r2_id: r for r in r2_rows(ca) if r.change is NistChange.WITHDRAWN}
        stated = {k: v for k, v in llm_results["targets"].items() if gold_t[k].target_stated}
        out["targets"]["llm"] = {
            "top1": sum(v["target"] == gold_t[k].incorporated_into[0] for k, v in stated.items()),
            "n": len(stated),
            "details": llm_results["targets"],
        }
        out["llm_meta"] = {k: llm_results[k] for k in ("prompt_version", "target_prompt_version")}
    return out


def render_markdown(r: dict[str, Any]) -> str:
    lines = [
        "# UC3 (limited): Rev. 2 → Rev. 3 mapping vs NIST change analysis",
        "",
        f"Gold: {r['label_source']}. {r['n_rev2']} Rev. 2 requirements (Audit & Accountability, "
        "Identification & Authentication). Small n; methods fixed before scoring.",
        "",
        "| Method | Change accuracy (95% CI) | Continuing (S/M/N) correct | Macro F1 | "
        "Overlap correct | Routed to review |",
        "|---|---|---|---|---|---|",
    ]
    for name, m in r["methods"].items():
        f1 = "n/a" if m["macro_f1"] is None else f"{m['macro_f1']:.2f}"
        lines.append(
            f"| {name} | {m['correct']}/{m['n']} ({m['accuracy_ci95'][0]:.2f}–"
            f"{m['accuracy_ci95'][1]:.2f}) | {m['continuing_correct']}/{m['continuing_n']} | "
            f"{f1} | {m['overlap_correct']}/{m['n']} | {m['routed_to_review']} |"
        )
    lines += [
        "",
        "## Withdrawn-target retrieval (from Rev. 2 text only; note hidden)",
        "",
        "| Method | Top-1 on stated targets |",
        "|---|---|",
    ]
    for name, t in r["targets"].items():
        lines.append(f"| {name} | {t['top1']}/{t['n']} |")
    for name, t in r["targets"].items():
        if "scored" in t:
            lines.append(
                f"\n{name} detail: "
                + "; ".join(
                    f"{k}→gold {v['gold']} rank {v['rank']}" for k, v in t["scored"].items()
                )
                + " | unscored (no NIST target): "
                + "; ".join(
                    f"{k}: top {v['top3'][:2]}" for k, v in t["unscored_for_review"].items()
                )
            )
    lines += ["", "## Errors by method"]
    for name, m in r["methods"].items():
        for e in m["errors"]:
            lines.append(
                f"- {name} {e['r2_id']}: gold {e['gold']}, predicted {e['pred']} — "
                f"{e['rationale'][:160]}"
            )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-embeddings", action="store_true")
    parser.add_argument("--llm", action="store_true")
    parser.add_argument("--confirm-paid", action="store_true")
    args = parser.parse_args(argv)
    ca = load_change_analysis()
    if (args.build_embeddings or args.llm) and not args.confirm_paid:
        raise SystemExit("embedding/LLM steps make PAID calls; add --confirm-paid")
    if args.build_embeddings:
        print(json.dumps(build_embeddings(ca)))
    llm_results = None
    llm_path = REPORT.with_name("phase8-mapping-llm.json")
    if args.llm:
        budget = _load_llm_budget()
        complete, close = foundry_complete(budget)
        try:
            llm_results = run_llm(ca, complete)
        finally:
            close()
            _save_llm_budget(budget)
        llm_results["budget"] = {"calls": budget.calls, "tokens": budget.tokens}
        llm_path.write_text(json.dumps(llm_results, indent=2) + "\n")
    elif llm_path.exists():
        llm_results = json.loads(llm_path.read_text())  # re-score stored predictions, no calls
    result = evaluate(llm_results)
    REPORT.with_suffix(".json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    REPORT.with_suffix(".md").write_text(render_markdown(result))
    print(render_markdown(result))


if __name__ == "__main__":
    main()

"""Phase 3 retrieval benchmark: chunking × retriever × top-k (PRD §8 experiments).

    python -m complianceguard.evals.rag_benchmark [--out PATH]

Protocol: select chunking, retriever and abstention threshold on the development split;
evaluate the selection (and the BM25 baseline) once on calibration. The locked test split is
not touched. Embedding-based retrievers run only if the local cache covers every text;
otherwise they are reported as not run (no network calls are made here).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from complianceguard.datagen.policies import load_policies
from complianceguard.datagen.rag_queries import RagQuery, load_queries
from complianceguard.rag.corpus import STRATEGIES, chunk_documents, ingest
from complianceguard.rag.embeddings import EmbeddingCache, corpus_texts
from complianceguard.rag.grounding import ground
from complianceguard.rag.models import GLOBAL_TENANT, Chunk, RetrievalHit
from complianceguard.rag.retrievers import (
    Bm25Retriever,
    EmbeddingRetriever,
    HybridRetriever,
    TfidfRetriever,
)
from complianceguard.schemas.evaluation import DatasetSplit
from complianceguard.sources.models import ExtractSet, SourceManifest

REPO_ROOT = Path(__file__).resolve().parents[2]
K_VALUES = (3, 5, 10)


def load_documents():
    extracts = ExtractSet.model_validate_json(
        (REPO_ROOT / "data/sources/uc1_extracts.json").read_text()
    )
    manifest = SourceManifest.model_validate_json(
        (REPO_ROOT / "data/sources/manifest.json").read_text()
    )
    return ingest(extracts, manifest, load_policies())


def build_retrievers(chunks: list[Chunk], cache: EmbeddingCache | None) -> dict[str, Any]:
    retrievers: dict[str, Any] = {"bm25": Bm25Retriever(chunks), "tfidf": TfidfRetriever(chunks)}
    if cache is not None:
        dense = EmbeddingRetriever(chunks, cache)
        retrievers["embedding"] = dense
        retrievers["hybrid-rrf"] = HybridRetriever(retrievers["bm25"], dense)
    return retrievers


def covered(hits: list[RetrievalHit]) -> set[tuple[str, str]]:
    return {(h.chunk.doc_id, s) for h in hits for s in h.chunk.section_ids}


def query_metrics(query: RagQuery, hits: list[RetrievalHit]) -> dict[str, Any]:
    gold = set(query.gold)
    first = next(
        (h.rank for h in hits if {(h.chunk.doc_id, s) for s in h.chunk.section_ids} & gold), None
    )
    out = {"rr": (1 / first) if first else 0.0}
    for k in K_VALUES:
        top = [h for h in hits if h.rank <= k]
        out[f"recall@{k}"] = len(gold & covered(top)) / len(gold) if gold else None
        out[f"words@{k}"] = sum(len(h.chunk.text.split()) for h in top)
        # Section-level context precision: share of each retrieved chunk's sections that are
        # gold (penalizes huge chunks that "cover" gold by including whole documents).
        out[f"ctxp@{k}"] = (
            float(np.mean([
                len({(h.chunk.doc_id, s) for s in h.chunk.section_ids} & gold)
                / len(set(h.chunk.section_ids))
                for h in top
            ]))
            if gold and top else None
        )  # fmt: skip
    out["top1_score"] = hits[0].score if hits else 0.0
    out["leaks"] = sum(h.chunk.tenant_id not in (query.tenant_id, GLOBAL_TENANT) for h in hits)
    return out


def run_config(retriever, queries: list[RagQuery]) -> list[dict[str, Any]]:
    rows = []
    for q in queries:
        start = time.perf_counter()
        hits = retriever.search(q.query, q.tenant_id, k=max(K_VALUES))
        ms = (time.perf_counter() - start) * 1000
        rows.append({"query": q, "hits": hits, "ms": ms, **query_metrics(q, hits)})
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ans = [r for r in rows if r["query"].query_type == "answerable"]
    out: dict[str, Any] = {"n_answerable": len(ans), "n_total": len(rows)}
    for k in K_VALUES:
        out[f"recall@{k}"] = float(np.mean([r[f"recall@{k}"] for r in ans])) if ans else None
        out[f"words@{k}"] = float(np.mean([r[f"words@{k}"] for r in rows]))
    out["mrr"] = float(np.mean([r["rr"] for r in ans])) if ans else None
    out["ctxp@5"] = float(np.mean([r["ctxp@5"] for r in ans])) if ans else None
    r5, p5 = out["recall@5"], out["ctxp@5"]
    out["f1_recall_ctxp@5"] = 2 * r5 * p5 / (r5 + p5) if r5 and p5 else 0.0
    for phrasing in ("keyword", "paraphrase"):
        part = [r for r in ans if r["query"].phrasing == phrasing]
        out[f"recall@5_{phrasing}"] = (
            float(np.mean([r["recall@5"] for r in part])) if part else None
        )
    out["latency_ms_p50"] = float(np.percentile([r["ms"] for r in rows], 50))
    out["latency_ms_p95"] = float(np.percentile([r["ms"] for r in rows], 95))
    out["leaks"] = int(sum(r["leaks"] for r in rows))
    return out


def choose_threshold(rows: list[dict[str, Any]]) -> float:
    """Top-1 score threshold maximizing balanced abstention accuracy on the given rows."""
    pos = [r["top1_score"] for r in rows if r["query"].query_type == "answerable"]
    neg = [r["top1_score"] for r in rows if r["query"].query_type != "answerable"]
    if not pos or not neg:
        return 0.0
    candidates = sorted(set(pos + neg))
    best, best_t = -1.0, 0.0
    for i, t in enumerate(candidates):
        lo = candidates[i - 1] if i else t
        thr = (lo + t) / 2 if i else t
        bal = (np.mean([s >= thr for s in pos]) + np.mean([s < thr for s in neg])) / 2
        if bal > best:
            best, best_t = bal, thr
    return float(best_t)


def abstention(rows: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    correct = sum(
        (r["top1_score"] < threshold) == (r["query"].query_type != "answerable") for r in rows
    )
    grounded = pending = on_gold = off_gold = 0
    for r in rows:
        if r["query"].query_type != "answerable":
            continue
        gold = set(r["query"].gold)
        g = ground([h for h in r["hits"] if h.rank <= 5], r["query"].tenant_id, threshold)
        if g.decision == "grounded":
            grounded += 1
            hit_gold = any({(c.doc_id, s) for s in c.section_ids} & gold for c in g.citations)
            on_gold += hit_gold
            off_gold += not hit_gold  # CITATION_SUBSTITUTION / wrong source
        pending += bool(g.decision == "abstain" and g.pending_verification)
    return {
        "threshold": threshold,
        "abstention_correct": correct,
        "n": len(rows),
        "n_negatives": sum(r["query"].query_type != "answerable" for r in rows),
        "answerable_grounded": grounded,
        "answerable_grounded_on_gold": on_gold,
        "answerable_grounded_wrong_source": off_gold,
        "answerable_withheld_pending_verification": pending,
    }


def run() -> dict[str, Any]:
    report = load_documents()
    queries = load_queries()
    dev = [q for q in queries if q.split is DatasetSplit.DEVELOPMENT]
    cal = [q for q in queries if q.split is DatasetSplit.CALIBRATION]
    cache = EmbeddingCache.load()
    embeddings_available = bool(cache.vectors) and not cache.missing(corpus_texts())

    grid = []
    for strategy in STRATEGIES:
        chunks = chunk_documents(report.documents, strategy)
        for name, retriever in build_retrievers(
            chunks, cache if embeddings_available else None
        ).items():
            rows = run_config(retriever, dev)
            summary = summarize(rows)
            threshold = choose_threshold(rows)
            grid.append(
                {
                    "strategy": strategy,
                    "retriever": name,
                    "n_chunks": len(chunks),
                    "dev": summary,
                    "dev_abstention": abstention(rows, threshold),
                }
            )
    # Selection: harmonic mean of Recall@5 and context precision@5 (recall alone is gamed by
    # document-sized chunks), then MRR, then fewer context words.
    best = max(
        grid,
        key=lambda g: (
            round(g["dev"]["f1_recall_ctxp@5"], 4),
            round(g["dev"]["mrr"], 4),
            -g["dev"]["words@5"],
        ),
    )
    evaluated = {}
    for label, cfg in (("selected", best), ("baseline_bm25_section", None)):
        strategy = cfg["strategy"] if cfg else "section"
        name = cfg["retriever"] if cfg else "bm25"
        chunks = chunk_documents(report.documents, strategy)
        retriever = build_retrievers(chunks, cache if embeddings_available else None)[name]
        threshold = next(
            g["dev_abstention"]["threshold"]
            for g in grid
            if g["strategy"] == strategy and g["retriever"] == name
        )
        rows = run_config(retriever, cal)
        evaluated[label] = {
            "strategy": strategy,
            "retriever": name,
            "calibration": summarize(rows),
            "calibration_abstention": abstention(rows, threshold),
        }
    return {
        "label_source": "synthetic_provisional",
        "n_documents": len(report.documents),
        "rejected_at_ingestion": report.rejected,
        "embeddings_available": embeddings_available,
        "n_dev": len(dev),
        "n_calibration": len(cal),
        "grid": grid,
        "selected": {"strategy": best["strategy"], "retriever": best["retriever"]},
        "evaluated": evaluated,
    }


def render_markdown(result: dict[str, Any]) -> str:
    def f(x, d=2):
        return "n/a" if x is None else f"{x:.{d}f}"

    lines = [
        "# RAG retrieval benchmark (Phase 3)",
        "",
        f"- Corpus: {result['n_documents']} approved or staged documents; rejected at ingestion: "
        f"{result['rejected_at_ingestion'] or 'none'}.",
        f"- Queries: {result['n_dev']} development, {result['n_calibration']} calibration "
        f"(labels `{result['label_source']}`). The locked test was not used.",
        "- Embedding retrievers: "
        + (
            "run from local cache."
            if result["embeddings_available"]
            else "NOT RUN (no complete local cache)."
        ),
        f"- Selected on development: **{result['selected']['strategy']} + "
        f"{result['selected']['retriever']}**.",
        "",
        "## Development grid",
        "",
        "| Chunking | Retriever | Chunks | R@3 | R@5 | R@10 | MRR | CtxP@5 | F1(R,P)@5 "
        "| R@5 keyword | R@5 paraphrase | Words@5 | p95 ms | Abstain correct | Wrong-source "
        "cites | Leaks |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for g in result["grid"]:
        d, a = g["dev"], g["dev_abstention"]
        lines.append(
            f"| {g['strategy']} | {g['retriever']} | {g['n_chunks']} | {f(d['recall@3'])} | "
            f"{f(d['recall@5'])} | {f(d['recall@10'])} | {f(d['mrr'])} | {f(d['ctxp@5'])} | "
            f"{f(d['f1_recall_ctxp@5'])} | {f(d['recall@5_keyword'])} | "
            f"{f(d['recall@5_paraphrase'])} | {d['words@5']:.0f} | "
            f"{d['latency_ms_p95']:.1f} | {a['abstention_correct']}/{a['n']} | "
            f"{a['answerable_grounded_wrong_source']} | {d['leaks']} |"
        )
    lines += ["", "## Calibration (held out, evaluated once)", "",
              "| Config | R@5 | MRR | CtxP@5 | R@5 keyword | R@5 paraphrase | Abstain correct "
              "(negatives) | Grounded on gold | Grounded on WRONG source | Withheld: pending "
              "verification | Leaks |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for label, e in result["evaluated"].items():
        c, a = e["calibration"], e["calibration_abstention"]
        lines.append(
            f"| {label}: {e['strategy']} + {e['retriever']} | {f(c['recall@5'])} | {f(c['mrr'])} | "
            f"{f(c['ctxp@5'])} | "
            f"{f(c['recall@5_keyword'])} | {f(c['recall@5_paraphrase'])} | "
            f"{a['abstention_correct']}/{a['n']} ({a['n_negatives']}) | "
            f"{a['answerable_grounded_on_gold']} | {a['answerable_grounded_wrong_source']} | "
            f"{a['answerable_withheld_pending_verification']} | "
            f"{c['leaks']} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    result = run()
    markdown = render_markdown(result)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".json").write_text(json.dumps(result, indent=2, default=str) + "\n")
        args.out.with_suffix(".md").write_text(markdown)
    print(markdown)


if __name__ == "__main__":
    main()

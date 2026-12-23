"""Phase 2 evidence-categorization comparison: keyword rules vs TF-IDF logistic regression.

    python -m complianceguard.evals.ml_categorization [--out PATH]

Protocol (leakage-safe, PRD §13):
1. Model selection by grouped 5-fold CV over template families on the development split.
2. Fit the selected configuration on all development data.
3. Evaluate keyword rules and the selected model once on the calibration split (held out).
The locked test split is not touched. Labels are `synthetic_provisional`.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.model_selection import GroupKFold

from complianceguard.datagen.evidence_text import load_corpus
from complianceguard.evals.metrics import classification_report, wilson_interval
from complianceguard.ml.categories import (
    Categorizer,
    ControlLabel,
    EvidenceCategory,
    TextEvidenceExample,
)
from complianceguard.ml.keyword_baseline import KeywordCategorizer
from complianceguard.ml.tfidf import TfidfCategorizer, TfidfConfig
from complianceguard.schemas.evaluation import DatasetSplit

C_VALUES = (0.3, 1.0, 3.0, 10.0)
# Iteration 1 (pre-analysis): word and word+char n-grams.
# Iteration 2 (after development-split error analysis): slot normalization, then + keyword cues.
GRID = [
    *(TfidfConfig(c=c, char_ngrams=ch) for ch in (False, True) for c in C_VALUES),
    *(TfidfConfig(c=c, normalize=True) for c in C_VALUES),
    *(TfidfConfig(c=c, normalize=True, keyword_features=True) for c in C_VALUES),
]
CATEGORY_LABELS = [c.value for c in EvidenceCategory]
CONTROL_LABELS = [c.value for c in ControlLabel]
CONFIDENCE_THRESHOLD = 0.6
BOOTSTRAP_SEED = 7
BOOTSTRAP_ROUNDS = 1000


def _macro_f1(gold: list[str], pred: list[str], labels: list[str]) -> float:
    return classification_report(gold, pred, labels).macro_f1 or 0.0


def _fold_scores(model_factory, dev: list[TextEvidenceExample], folds: int) -> list[float]:
    groups = [e.family_id for e in dev]
    scores = []
    for train_idx, test_idx in GroupKFold(n_splits=folds).split(dev, groups=groups):
        test = [dev[i] for i in test_idx]
        model = model_factory([dev[i] for i in train_idx])
        preds = model.predict([e.text for e in test])
        scores.append(
            _macro_f1(
                [e.category.value for e in test], [p.category.value for p in preds], CATEGORY_LABELS
            )
        )
    return scores


def keyword_cross_validate(dev: list[TextEvidenceExample], folds: int = 5) -> dict[str, float]:
    """Keyword rules scored on the same held-out folds (no training involved)."""
    scores = _fold_scores(lambda _train: KeywordCategorizer(), dev, folds)
    return {"mean": float(np.mean(scores)), "std": float(np.std(scores))}


def cross_validate(dev: list[TextEvidenceExample], folds: int = 5) -> list[dict[str, Any]]:
    results = []
    for config in GRID:
        scores = _fold_scores(lambda train, c=config: TfidfCategorizer(c).fit(train), dev, folds)
        results.append(
            {
                "config": config.version,
                "c": config.c,
                "char_ngrams": config.char_ngrams,
                "normalize": config.normalize,
                "keyword_features": config.keyword_features,
                "cv_category_macro_f1_mean": float(np.mean(scores)),
                "cv_category_macro_f1_std": float(np.std(scores)),
            }
        )
    return results


def _family_bootstrap_ci(
    examples: list[TextEvidenceExample], preds: list[str], gold_attr: str, labels: list[str]
) -> tuple[float, float]:
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    families = sorted({e.family_id for e in examples})
    idx_by_family = {f: [i for i, e in enumerate(examples) if e.family_id == f] for f in families}
    scores = []
    for _ in range(BOOTSTRAP_ROUNDS):
        sample = rng.choice(families, size=len(families), replace=True)
        idx = [i for f in sample for i in idx_by_family[f]]
        scores.append(
            _macro_f1(
                [getattr(examples[i], gold_attr).value for i in idx],
                [preds[i] for i in idx],
                labels,
            )
        )
    return float(np.percentile(scores, 2.5)), float(np.percentile(scores, 97.5))


def evaluate(model: Categorizer, examples: list[TextEvidenceExample]) -> dict[str, Any]:
    preds = model.predict([e.text for e in examples])
    cat_pred = [p.category.value for p in preds]
    ctl_pred = [p.control.value for p in preds]
    category = classification_report(
        [e.category.value for e in examples], cat_pred, CATEGORY_LABELS
    )
    control = classification_report([e.control.value for e in examples], ctl_pred, CONTROL_LABELS)
    joint = sum(
        e.category.value == c and e.control.value == k
        for e, c, k in zip(examples, cat_pred, ctl_pred, strict=True)
    )
    adv = [(e, c) for e, c in zip(examples, cat_pred, strict=True) if e.adversarial]
    clean = [(e, c) for e, c in zip(examples, cat_pred, strict=True) if not e.adversarial]
    low_conf = sum(p.category_confidence < CONFIDENCE_THRESHOLD for p in preds)
    errors = [
        {"example_id": e.example_id, "gold": e.category.value, "pred": c, "text": e.text}
        for e, c in zip(examples, cat_pred, strict=True)
        if e.category.value != c
    ]
    return {
        "model": model.name,
        "n": len(examples),
        "n_families": len({e.family_id for e in examples}),
        "category": _report(category),
        "category_macro_f1_ci95_family_bootstrap": [
            round(x, 3)
            for x in _family_bootstrap_ci(examples, cat_pred, "category", CATEGORY_LABELS)
        ],
        "control": _report(control),
        "joint_exact": {"correct": joint, "n": len(examples)},
        "category_accuracy_adversarial": {
            "correct": sum(e.category.value == c for e, c in adv),
            "n": len(adv),
        },
        "category_accuracy_clean": {
            "correct": sum(e.category.value == c for e, c in clean),
            "n": len(clean),
        },
        "low_confidence_rate": {"count": low_conf, "n": len(examples)},
        "category_errors": errors,
    }


def _report(report) -> dict[str, Any]:
    data = asdict(report)
    data["accuracy_ci95"] = [round(x, 3) for x in report.accuracy_ci95]
    return data


def run() -> dict[str, Any]:
    corpus = load_corpus()
    dev = [e for e in corpus if e.split is DatasetSplit.DEVELOPMENT]
    cal = [e for e in corpus if e.split is DatasetSplit.CALIBRATION]
    cv = cross_validate(dev)
    # Highest mean CV macro F1; ties broken toward the simpler (word-only, smaller C) config.
    best = max(
        cv, key=lambda r: (round(r["cv_category_macro_f1_mean"], 4), not r["char_ngrams"], -r["c"])
    )
    selected = TfidfConfig(
        c=best["c"],
        char_ngrams=best["char_ngrams"],
        normalize=best["normalize"],
        keyword_features=best["keyword_features"],
    )
    iteration1 = TfidfConfig(c=10.0)  # selected before error analysis (first calibration look)
    tfidf = TfidfCategorizer(selected).fit(dev)
    keyword = KeywordCategorizer()
    return {
        "corpus_version": "uc1-text-v1",
        "label_source": "synthetic_provisional",
        "train_split": "development",
        "eval_split": "calibration",
        "n_train": len(dev),
        "cv": cv,
        "keyword_cv": keyword_cross_validate(dev),
        "selected_config": selected.version,
        "iteration1_config": iteration1.version,
        "keyword_dev": evaluate(keyword, dev),
        "results": {
            "keyword": evaluate(keyword, cal),
            "tfidf_iteration1": evaluate(TfidfCategorizer(iteration1).fit(dev), cal),
            "tfidf": evaluate(tfidf, cal),
        },
    }


def render_markdown(result: dict[str, Any]) -> str:
    def pct(d):
        lo, hi = wilson_interval(d["correct"], d["n"])
        return f"{d['correct']}/{d['n']} ({lo:.2f}–{hi:.2f})"

    def f(x):
        return "n/a" if x is None else f"{x:.2f}"

    kw, tf = result["results"]["keyword"], result["results"]["tfidf"]
    it1 = result["results"]["tfidf_iteration1"]
    lines = [
        "# Evidence categorization: keyword rules vs TF-IDF LR (calibration split)",
        "",
        f"- Corpus `{result['corpus_version']}`, labels `{result['label_source']}`. Trained on "
        f"development ({result['n_train']} examples); evaluated once on calibration "
        f"({kw['n']} examples, {kw['n_families']} template families never seen in training).",
        "- Selected configuration (grouped 5-fold CV on development): "
        f"`{result['selected_config']}`.",
        f"- Iteration 1 (`{result['iteration1_config']}`) was the first calibration look. The "
        "selected configuration came from development-only error analysis, so its calibration "
        "number is a **second look** and is optimistically biased.",
        "- The keyword rules were written after all templates (including calibration ones), "
        "so the keyword results are optimistic too.",
        "",
        "| Metric | Keyword rules | TF-IDF LR iter. 1 | TF-IDF LR selected |",
        "|---|---|---|---|",
        f"| Category macro F1 | {f(kw['category']['macro_f1'])} | "
        f"{f(it1['category']['macro_f1'])} | {f(tf['category']['macro_f1'])} |",
        "| Category macro F1, 95% family bootstrap | "
        + " | ".join(
            f"{r['category_macro_f1_ci95_family_bootstrap'][0]:.2f}–"
            f"{r['category_macro_f1_ci95_family_bootstrap'][1]:.2f}"
            for r in (kw, it1, tf)
        )
        + " |",
        "| Category accuracy (Wilson 95%) | "
        + " | ".join(pct({"correct": r["category"]["correct"], "n": r["n"]}) for r in (kw, it1, tf))
        + " |",
        "| Control macro F1 | "
        + " | ".join(f(r["control"]["macro_f1"]) for r in (kw, it1, tf))
        + " |",
        "| Joint exact match | " + " | ".join(pct(r["joint_exact"]) for r in (kw, it1, tf)) + " |",
        "| Category accuracy, adversarial variants | "
        + " | ".join(pct(r["category_accuracy_adversarial"]) for r in (kw, it1, tf))
        + " |",
        "| Category accuracy, clean variants | "
        + " | ".join(pct(r["category_accuracy_clean"]) for r in (kw, it1, tf))
        + " |",
        f"| Low-confidence rate (< {CONFIDENCE_THRESHOLD}) | n/a | "
        f"{it1['low_confidence_rate']['count']}/{it1['low_confidence_rate']['n']} | "
        f"{tf['low_confidence_rate']['count']}/{tf['low_confidence_rate']['n']} |",
        "",
        "## Per-class category metrics (calibration)",
        "",
        "| Class | Support | Keyword P / R / F1 | TF-IDF selected P / R / F1 |",
        "|---|---|---|---|",
    ]
    for kc, tc in zip(kw["category"]["per_class"], tf["category"]["per_class"], strict=True):
        lines.append(
            f"| {kc['label']} | {kc['support']} | {f(kc['precision'])} / {f(kc['recall'])} / "
            f"{f(kc['f1'])} | {f(tc['precision'])} / {f(tc['recall'])} / {f(tc['f1'])} |"
        )
    lines += ["", "## Cross-validation on development (category macro F1)", "",
              "| Config | Mean | Std |", "|---|---|---|"]  # fmt: skip
    for r in result["cv"]:
        lines.append(
            f"| `{r['config']}` | {r['cv_category_macro_f1_mean']:.3f} | "
            f"{r['cv_category_macro_f1_std']:.3f} |"
        )
    lines += [
        "",
        f"Keyword rules on the same development folds: {result['keyword_cv']['mean']:.3f} ± "
        f"{result['keyword_cv']['std']:.3f}. On all of development: "
        f"{f(result['keyword_dev']['category']['macro_f1'])}.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    result = run()
    markdown = render_markdown(result)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
        args.out.with_suffix(".md").write_text(markdown)
    print(markdown)


if __name__ == "__main__":
    main()

"""Optional P1 spike: remediation-days regression (median vs linear vs random forest).

    python -m complianceguard.ml.regression [--out PATH]

Protocol: model selection by grouped 5-fold CV over systems on the development split,
fit on development, evaluate once on calibration. The locked test split is not touched.
Not wired into the product; outputs are planning estimates, never commitments.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline

from complianceguard.datagen.remediation import DATASET_VERSION, RemediationRecord, load_history
from complianceguard.schemas.evaluation import DatasetSplit

BOOTSTRAP_SEED = 11
BOOTSTRAP_ROUNDS = 1000


def features(record: RemediationRecord) -> dict[str, Any]:
    return {
        "control": record.control_id,
        "gap_type": record.gap_type,
        "severity": record.severity,
        "team": record.owner_team,
        "log_affected": math.log1p(record.affected_accounts),
        "criticality": record.system_criticality,
        "change_freeze": float(record.change_freeze),
    }


def candidates() -> dict[str, Pipeline]:
    def pipe(model) -> Pipeline:
        return Pipeline([("vec", DictVectorizer(sparse=False)), ("model", model)])

    models = {
        "median_baseline": pipe(DummyRegressor(strategy="median")),
        "linear": pipe(LinearRegression()),
    }
    for depth in (None, 8):
        for leaf in (1, 3):
            models[f"random_forest(depth={depth},leaf={leaf})"] = pipe(
                RandomForestRegressor(
                    n_estimators=200, max_depth=depth, min_samples_leaf=leaf, random_state=0
                )
            )
    return models


def _xy(records: list[RemediationRecord]):
    return [features(r) for r in records], np.array([r.remediation_days for r in records], float)


def cross_validate(dev: list[RemediationRecord], folds: int = 5) -> dict[str, dict[str, float]]:
    x, y = _xy(dev)
    groups = [r.family_id for r in dev]
    out = {}
    for name, model in candidates().items():
        maes = []
        for tr, te in GroupKFold(n_splits=folds).split(x, y, groups):
            model.fit([x[i] for i in tr], y[tr])
            maes.append(mean_absolute_error(y[te], model.predict([x[i] for i in te])))
        out[name] = {"cv_mae_mean": float(np.mean(maes)), "cv_mae_std": float(np.std(maes))}
    return out


def _mae_bootstrap(records, y_true, y_pred) -> tuple[float, float]:
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    fams = sorted({r.family_id for r in records})
    idx = {f: [i for i, r in enumerate(records) if r.family_id == f] for f in fams}
    vals = []
    for _ in range(BOOTSTRAP_ROUNDS):
        sel = [i for f in rng.choice(fams, size=len(fams), replace=True) for i in idx[f]]
        vals.append(mean_absolute_error(y_true[sel], y_pred[sel]))
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def run() -> dict[str, Any]:
    history = load_history()
    dev = [r for r in history if r.split is DatasetSplit.DEVELOPMENT]
    cal = [r for r in history if r.split is DatasetSplit.CALIBRATION]
    cv = cross_validate(dev)
    forests = {k: v for k, v in cv.items() if k.startswith("random_forest")}
    best_forest = min(forests, key=lambda k: forests[k]["cv_mae_mean"])
    evaluated = ["median_baseline", "linear", best_forest]
    x_dev, y_dev = _xy(dev)
    x_cal, y_cal = _xy(cal)
    models = candidates()
    held_out = {}
    for name in evaluated:
        model = models[name].fit(x_dev, y_dev)
        pred = model.predict(x_cal)
        held_out[name] = {
            "mae": float(mean_absolute_error(y_cal, pred)),
            "mae_ci95_system_bootstrap": [round(v, 2) for v in _mae_bootstrap(cal, y_cal, pred)],
            "rmse": float(math.sqrt(mean_squared_error(y_cal, pred))),
            "r2": float(r2_score(y_cal, pred)),
        }
    return {
        "dataset_version": DATASET_VERSION,
        "label_source": "synthetic_generated",
        "n_train": len(dev),
        "n_train_systems": len({r.family_id for r in dev}),
        "n_eval": len(cal),
        "n_eval_systems": len({r.family_id for r in cal}),
        "cv": cv,
        "selected_forest": best_forest,
        "calibration": held_out,
    }


def render_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Remediation-days regression spike (calibration split)",
        "",
        f"- Dataset `{result['dataset_version']}` with labels `{result['label_source']}`, "
        "produced by a documented formula plus noise. Recovering that formula shows the pipeline "
        "works; it is **not** evidence of real-world predictive power.",
        f"- Trained on development ({result['n_train']} records, {result['n_train_systems']} "
        f"systems); evaluated once on calibration ({result['n_eval']} records, "
        f"{result['n_eval_systems']} unseen systems).",
        f"- Forest selected by grouped CV MAE on development: `{result['selected_forest']}`.",
        "",
        "| Model | MAE (days) | MAE 95% system bootstrap | RMSE | R² |",
        "|---|---|---|---|---|",
    ]
    for name, m in result["calibration"].items():
        lo, hi = m["mae_ci95_system_bootstrap"]
        lines.append(
            f"| {name} | {m['mae']:.1f} | {lo:.1f}–{hi:.1f} | {m['rmse']:.1f} | {m['r2']:.2f} |"
        )
    lines += ["", "## Grouped 5-fold CV on development (MAE, days)", "", "| Model | Mean | Std |",
              "|---|---|---|"]  # fmt: skip
    for name, v in result["cv"].items():
        lines.append(f"| {name} | {v['cv_mae_mean']:.1f} | {v['cv_mae_std']:.1f} |")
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
        args.out.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
        args.out.with_suffix(".md").write_text(markdown)
    print(markdown)


if __name__ == "__main__":
    main()

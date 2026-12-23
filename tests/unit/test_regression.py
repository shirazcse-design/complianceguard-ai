from __future__ import annotations

import math

import pytest

from complianceguard.datagen import remediation
from complianceguard.ml import regression
from complianceguard.schemas.evaluation import DatasetSplit


@pytest.fixture(scope="module")
def history():
    return remediation.load_history()


def test_history_matches_generator():
    assert remediation.HISTORY_PATH.read_text() == remediation.render()


def test_history_split_by_system_without_leakage(history):
    by_family = {}
    for r in history:
        by_family.setdefault(r.family_id, set()).add(r.split)
    assert all(len(s) == 1 for s in by_family.values())
    assert {r.split for r in history} == set(DatasetSplit)
    assert len(history) == remediation.N_SYSTEMS * remediation.RECORDS_PER_SYSTEM


def test_features_exclude_identifiers_and_target(history):
    keys = set(regression.features(history[0]))
    assert not keys & {"record_id", "family_id", "split", "remediation_days"}


def test_regression_run_uses_dev_and_calibration_only(monkeypatch):
    small = {
        k: v
        for k, v in regression.candidates().items()
        if k in ("median_baseline", "linear", "random_forest(depth=8,leaf=3)")
    }
    monkeypatch.setattr(regression, "candidates", lambda: small)
    result = regression.run()
    assert set(result["calibration"]) == set(small)
    for metrics in result["calibration"].values():
        assert all(math.isfinite(metrics[k]) for k in ("mae", "rmse", "r2"))
    assert result["calibration"]["linear"]["mae"] < result["calibration"]["median_baseline"]["mae"]

from __future__ import annotations

from collections import Counter

import pytest

from complianceguard.evals.splits import SplitLeakageError, assign_split, check_no_family_leakage
from complianceguard.schemas.evaluation import DatasetSplit, EvaluationScenario


def test_assign_split_is_deterministic():
    assert assign_split("fam-1") is assign_split("fam-1")


def test_assign_split_approximates_40_30_30():
    counts = Counter(assign_split(f"fam-{i}") for i in range(5000))
    assert 0.37 < counts[DatasetSplit.DEVELOPMENT] / 5000 < 0.43
    assert 0.27 < counts[DatasetSplit.CALIBRATION] / 5000 < 0.33
    assert 0.27 < counts[DatasetSplit.LOCKED_TEST] / 5000 < 0.33


def _scenario(case_id: str, family_id: str, split: DatasetSplit) -> EvaluationScenario:
    return EvaluationScenario(
        case_id=case_id,
        family_id=family_id,
        split=split,
        persona="compliance_analyst",
        goal="Assess MFA",
        scope={
            "tenant_id": "t",
            "system_id": "s",
            "environment": "production",
            "control_ids": ["3.5.3"],
        },
        evidence_state="complete_current",
        expected_findings=[{"control_id": "3.5.3", "status": "SATISFIED"}],
        expected_state="draft_pending_review",
        gold_label={
            "findings": [{"control_id": "3.5.3", "status": "SATISFIED"}],
            "label_source": "synthetic_provisional",
        },
    )


def test_family_leakage_detected():
    with pytest.raises(SplitLeakageError):
        check_no_family_leakage(
            [
                _scenario("a", "fam-1", DatasetSplit.DEVELOPMENT),
                _scenario("b", "fam-1", DatasetSplit.LOCKED_TEST),
            ]
        )
    check_no_family_leakage(
        [
            _scenario("a", "fam-1", DatasetSplit.DEVELOPMENT),
            _scenario("b", "fam-1", DatasetSplit.DEVELOPMENT),
        ]
    )

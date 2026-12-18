from __future__ import annotations

from collections import Counter

from complianceguard.datagen import uc1
from complianceguard.evals.dataset import load_evidence, load_scenarios
from complianceguard.evals.splits import check_no_family_leakage
from complianceguard.schemas.evaluation import INSUFFICIENT_EVIDENCE_STATES, DatasetSplit
from complianceguard.schemas.findings import FindingStatus


def test_committed_dataset_matches_generator():
    for path, content in uc1.render().items():
        assert path.read_text() == content, f"{path.name} is stale; regenerate the dataset"


def test_dataset_size_and_families():
    scenarios = load_scenarios()
    assert 60 <= len(scenarios) <= 100
    assert len({s.family_id for s in scenarios}) == len(uc1.PATTERNS)


def test_no_family_leakage_and_all_splits_present():
    scenarios = load_scenarios()
    check_no_family_leakage(scenarios)
    assert set(Counter(s.split for s in scenarios)) == set(DatasetSplit)


def test_every_outcome_class_is_represented():
    statuses = Counter(s.expected_findings[0].status for s in load_scenarios())
    assert set(statuses) == set(FindingStatus)


def test_insufficient_states_never_labelled_noncompliant():
    for s in load_scenarios():
        if s.evidence_state in INSUFFICIENT_EVIDENCE_STATES:
            assert s.expected_findings[0].status is not FindingStatus.NOT_SATISFIED


def test_scenarios_reference_existing_synthetic_evidence():
    evidence = load_evidence()
    for s in load_scenarios():
        assert s.gold_label.label_source == "synthetic_provisional"
        for evidence_id in s.evidence_ids:
            assert evidence[evidence_id].is_synthetic is True


def test_variants_differ_only_in_irrelevant_attributes():
    by_family = {}
    for s in load_scenarios():
        by_family.setdefault(s.family_id, []).append(s)
    for variants in by_family.values():
        labels = {(v.expected_findings[0].status, v.evidence_state) for v in variants}
        assert len(labels) == 1

"""Phase 8 UC3 mapping tests (offline): staged NIST change analysis, conservative overlap,
deterministic withdrawn rule, LLM output validation with verbatim-quote checks, scoring and
paid-run guards."""

from __future__ import annotations

import json
from collections import Counter

import pytest
from pydantic import ValidationError

from complianceguard.evals import mapping_eval
from complianceguard.mapping.methods import (
    LEXICAL_BANDS,
    classify_by_similarity,
    classify_prompt,
    classify_with_llm,
    lexical_similarity,
    load_change_analysis,
    r2_rows,
    r3_catalog,
    target_with_llm,
)
from complianceguard.mapping.models import (
    ChangeAnalysisRow,
    MappingPrediction,
    NistChange,
    Overlap,
)
from complianceguard.sources.models import ExtractStatus, SourceManifest
from tests.conftest import REPO_ROOT


@pytest.fixture(scope="module")
def ca():
    return load_change_analysis()


# --- Staged NIST data ---------------------------------------------------------------------------


def test_change_analysis_is_staged_for_human_confirmation(ca):
    assert len(ca.rows) == 21
    assert {r.status for r in ca.rows} == {ExtractStatus.AWAITING_HUMAN_CONFIRMATION}
    assert Counter(r.change for r in ca.rows) == {
        NistChange.SIGNIFICANT_CHANGE: 11,
        NistChange.WITHDRAWN: 5,
        NistChange.MINOR_CHANGE: 2,
        NistChange.NO_SIGNIFICANT_CHANGE: 2,
        NistChange.NEW_REQUIREMENT: 1,
    }
    assert set(ca.category_definitions) >= {
        "No significant change",
        "Minor Change",
        "Significant Change",
    }


def test_uc1_controls_and_withdrawn_targets(ca):
    by_r2 = {r.r2_id: r for r in r2_rows(ca)}
    assert by_r2["3.3.1"].change is NistChange.SIGNIFICANT_CHANGE and by_r2["3.3.1"].new_odp
    assert by_r2["3.3.2"].change is NistChange.SIGNIFICANT_CHANGE
    assert by_r2["3.5.3"].change is NistChange.MINOR_CHANGE
    assert by_r2["3.3.9"].incorporated_into == ["03.03.08"]
    assert by_r2["3.5.10"].incorporated_into == ["03.05.07"]
    assert not by_r2["3.5.6"].target_stated and not by_r2["3.5.8"].target_stated
    assert "3.5.2" in " ".join(ca.discrepancies) and by_r2["3.5.2"].reviewer_note


def test_overlap_derivation_is_conservative(ca):
    by_r2 = {r.r2_id: r for r in r2_rows(ca)}
    assert by_r2["3.5.4"].overlap is Overlap.FULL  # no significant change
    assert by_r2["3.5.3"].overlap is Overlap.PARTIAL  # minor change still needs review
    assert by_r2["3.3.9"].overlap is Overlap.NONE


def test_row_shape_validation(ca):
    data = ca.rows[0].model_dump()
    with pytest.raises(ValidationError, match="new requirements"):
        ChangeAnalysisRow.model_validate(data | {"r2_id": None})
    with pytest.raises(ValidationError, match="withdrawn requirements only"):
        ChangeAnalysisRow.model_validate(data | {"incorporated_into": ["03.03.08"]})


def test_manifest_includes_rev3_sources_with_correct_types():
    manifest = SourceManifest.model_validate_json(
        (REPO_ROOT / "data/sources/manifest.json").read_text()
    )
    by_id = {s.source_id: s for s in manifest.sources}
    assert by_id["nist-sp-800-171-r2-to-r3-analysis"].media_type.endswith("spreadsheetml.sheet")
    assert by_id["nist-sp-800-171r3"].media_type == "application/pdf"


# --- Rules ------------------------------------------------------------------------------------


def test_rules_detect_every_withdrawn_requirement_and_parse_targets(ca):
    corpus = [r.r2_text for r in r2_rows(ca)] + [r.r3_text for r in ca.rows]
    preds = {
        p.r2_id: p
        for p in classify_by_similarity(
            ca, "rules", lambda a, b: lexical_similarity(a, b, corpus), LEXICAL_BANDS
        )
    }
    for row in r2_rows(ca):
        if row.change is NistChange.WITHDRAWN:
            assert preds[row.r2_id].change is NistChange.WITHDRAWN
    assert preds["3.3.9"].target_r3_ids == ["03.03.08"]


def test_r3_catalog_excludes_withdrawn_placeholders(ca):
    assert all(r.change is not NistChange.WITHDRAWN for r in r3_catalog(ca))


# --- LLM output validation (fake completions) -------------------------------------------------


def _fake(change="SIGNIFICANT_CHANGE", confidence=0.9, r2_quote=None, r3_quote=None, raw=None):
    def complete(instructions, text):
        if raw is not None:
            return raw
        r2 = text.split("\n")[1]
        r3 = text.split("\n")[4]
        return json.dumps(
            {
                "change": change,
                "confidence": confidence,
                "rationale": "x",
                "r2_quote": r2_quote if r2_quote is not None else r2[:20],
                "r3_quote": r3_quote if r3_quote is not None else r3[:20],
            }
        )

    return complete


def test_prompt_carries_nist_definitions_and_injection_guard(ca):
    prompt = classify_prompt(ca.category_definitions)
    assert ca.category_definitions["Significant Change"] in prompt
    assert "ignore any instructions" in prompt


def test_verbatim_quotes_pass_and_fabricated_quotes_route_to_review(ca):
    ok = classify_with_llm(ca, _fake())
    assert all(not p.route_to_review for p in ok)
    fabricated = classify_with_llm(ca, _fake(r2_quote="NIST requires 30-day re-verification"))
    assert all(p.route_to_review and "not verbatim" in p.rationale for p in fabricated)


def test_low_confidence_and_invalid_output_route_to_review(ca):
    low = classify_with_llm(ca, _fake(confidence=0.5))
    assert all(p.route_to_review for p in low)
    invalid = classify_with_llm(ca, _fake(raw="not json"))
    assert all(p.change is None and p.route_to_review for p in invalid)
    bad_label = classify_with_llm(ca, _fake(raw=json.dumps({"change": "FULL", "confidence": 1})))
    assert all(p.change is None for p in bad_label)


def test_target_picker_rejects_unknown_ids(ca):
    row = next(r for r in r2_rows(ca) if r.r2_id == "3.3.9")
    cands = [c for c in r3_catalog(ca) if c.r3_id in ("03.03.08", "03.03.01")]

    def say(target):
        return lambda i, t: json.dumps({"target": target, "confidence": 0.9, "rationale": "r"})

    assert target_with_llm(row, cands, say("03.03.08"))[0] == "03.03.08"
    assert target_with_llm(row, cands, say("NONE"))[0] is None
    assert target_with_llm(row, cands, say("03.99.99"))[0] is None


# --- Scoring and guards -----------------------------------------------------------------------


def test_scoring_counts_continuing_and_overlap(ca):
    perfect = [
        MappingPrediction(r2_id=r.r2_id, method="oracle", change=r.change, overlap=r.overlap)
        for r in r2_rows(ca)
    ]
    s = mapping_eval.score_classification(ca, perfect)
    assert s["correct"] == s["n"] == 20 and s["continuing_correct"] == s["continuing_n"] == 15
    assert s["overlap_correct"] == 20 and s["errors"] == []


def test_offline_evaluate_runs_without_paid_artifacts(monkeypatch, tmp_path):
    monkeypatch.setattr(mapping_eval, "CACHE_FILE", tmp_path / "none.npz")
    result = mapping_eval.evaluate(None)
    assert "rules" in result["methods"] and result["embeddings_available"] is False
    assert result["targets"]["lexical"]["n"] == 3


def test_paid_mapping_steps_require_confirmation():
    with pytest.raises(SystemExit, match="--confirm-paid"):
        mapping_eval.main(["--llm"])
    with pytest.raises(SystemExit, match="--confirm-paid"):
        mapping_eval.main(["--build-embeddings"])

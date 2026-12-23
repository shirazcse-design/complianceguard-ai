from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from complianceguard.schemas.common import VerificationStatus
from complianceguard.schemas.controls import ComplianceControl
from complianceguard.sources.models import ExtractSet, ExtractStatus, SourceManifest
from complianceguard.sources.promote import PromotionError, check_artifacts, promote
from tests.conftest import REPO_ROOT

NOW = datetime(2026, 12, 18, tzinfo=UTC)


def _load():
    scope = json.loads((REPO_ROOT / "data/controls/uc1_scope.json").read_text())
    controls = [ComplianceControl.model_validate(c) for c in scope["controls"]]
    manifest = SourceManifest.model_validate_json(
        (REPO_ROOT / "data/sources/manifest.json").read_text()
    )
    extracts = ExtractSet.model_validate_json(
        (REPO_ROOT / "data/sources/uc1_extracts.json").read_text()
    )
    return controls, manifest, extracts


def test_committed_extracts_await_human_confirmation():
    controls, manifest, extracts = _load()
    assert {e.status for e in extracts.extracts} == {ExtractStatus.AWAITING_HUMAN_CONFIRMATION}
    # The catalog itself must still carry no unverified text.
    for control in controls:
        assert control.requirement_text is None
        assert control.source.verification_status is VerificationStatus.PENDING_SOURCE_VERIFICATION


def test_extract_coverage_matches_uc1_scope():
    _, _, extracts = _load()
    requirements = {e.control_id for e in extracts.extracts if e.kind == "requirement"}
    objectives = sorted(e.objective_id for e in extracts.extracts if e.kind == "objective")
    assert requirements == {"3.5.3", "3.3.1", "3.3.2"}
    assert len(objectives) == 12
    assert {o.split("[")[0] for o in objectives} == requirements


def test_manifest_records_withdrawal_and_applicability_question():
    _, manifest, _ = _load()
    by_id = {s.source_id: s for s in manifest.sources}
    for sid in ("nist-sp-800-171r2", "nist-sp-800-171a"):
        assert by_id[sid].publisher_status == "WITHDRAWN" and by_id[sid].superseded_by
    for sid in ("nist-sp-800-171r3", "nist-sp-800-171ar3", "nist-sp-800-171-r2-to-r3-analysis"):
        assert by_id[sid].publisher_status == "CURRENT"  # Phase 8 additions
    assert any("CMMC" in note for note in manifest.applicability_notes)


def test_withdrawn_source_requires_details():
    _, manifest, _ = _load()
    data = manifest.sources[0].model_dump()
    data["superseded_by"] = None
    with pytest.raises(ValidationError, match="WITHDRAWN"):
        type(manifest.sources[0]).model_validate(data)


def test_promote_requires_named_verifier():
    controls, manifest, extracts = _load()
    with pytest.raises(PromotionError, match="verifier"):
        promote(controls, manifest, extracts, verifier="  ", verified_at=NOW)


def test_promote_produces_verified_controls_with_provenance():
    controls, manifest, extracts = _load()
    promoted, confirmed = promote(
        controls, manifest, extracts, verifier="Test Reviewer", verified_at=NOW
    )
    assert all(e.status is ExtractStatus.CONFIRMED for e in confirmed.extracts)
    by_id = {c.control_id: c for c in promoted}
    mfa = by_id["3.5.3"]
    assert mfa.requirement_text.startswith("Use multifactor authentication")
    assert mfa.source.is_verified and mfa.source.verified_by == "Test Reviewer"
    assert mfa.source.sha256 == manifest.get("nist-sp-800-171r2").sha256
    assert [o.objective_id for o in mfa.objectives] == [f"3.5.3[{x}]" for x in "abcd"]
    assert all(o.source.sha256 == manifest.get("nist-sp-800-171a").sha256 for o in mfa.objectives)


def test_promote_refuses_rejected_extracts():
    controls, manifest, extracts = _load()
    bad = extracts.model_copy(
        update={
            "extracts": [
                extracts.extracts[0].model_copy(update={"status": ExtractStatus.REJECTED}),
                *extracts.extracts[1:],
            ]
        }
    )
    with pytest.raises(PromotionError, match="rejected"):
        promote(controls, manifest, bad, verifier="Reviewer", verified_at=NOW)


def test_check_artifacts_detects_hash_mismatch(tmp_path):
    _, manifest, _ = _load()
    for source in manifest.sources:
        (tmp_path / source.local_filename).write_bytes(b"not the real pdf")
    with pytest.raises(PromotionError, match="hash mismatch"):
        check_artifacts(manifest, tmp_path)


def test_check_artifacts_passes_on_matching_bytes(tmp_path):
    _, manifest, _ = _load()
    fake = {}
    for source in manifest.sources:
        payload = source.source_id.encode()
        (tmp_path / source.local_filename).write_bytes(payload)
        fake[source.source_id] = hashlib.sha256(payload).hexdigest()
    patched = manifest.model_copy(
        update={
            "sources": [
                s.model_copy(update={"sha256": fake[s.source_id]}) for s in manifest.sources
            ]
        }
    )
    check_artifacts(patched, tmp_path)

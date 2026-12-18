"""Human-gated promotion of staged extracts into the verified control catalog.

Run only after a named human has reviewed `data/sources/uc1_extracts.json` against the
source PDFs. The verifier's name is recorded in every promoted SourceReference.

    python -m complianceguard.sources.promote --verifier "Full Name" \
        [--artifacts-dir data/private/sources]

If an artifacts directory is supplied, each local PDF is re-hashed and must match the
manifest; a mismatch aborts without writing anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from complianceguard.schemas.common import SourceReference, VerificationStatus
from complianceguard.schemas.controls import AssessmentObjective, ComplianceControl
from complianceguard.sources.models import (
    ExtractSet,
    ExtractStatus,
    SourceArtifact,
    SourceManifest,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCOPE = REPO_ROOT / "data/controls/uc1_scope.json"
DEFAULT_MANIFEST = REPO_ROOT / "data/sources/manifest.json"
DEFAULT_EXTRACTS = REPO_ROOT / "data/sources/uc1_extracts.json"


class PromotionError(RuntimeError):
    pass


def _verified_reference(
    artifact: SourceArtifact, section: str, verifier: str, verified_at: datetime
) -> SourceReference:
    return SourceReference(
        document_title=f"{artifact.series_number}: {artifact.document_title}",
        publisher=artifact.publisher,
        version=artifact.version,
        uri=artifact.canonical_uri,
        section=section,
        sha256=artifact.sha256,
        verification_status=VerificationStatus.VERIFIED,
        verified_by=verifier,
        verified_at=verified_at,
    )


def check_artifacts(manifest: SourceManifest, artifacts_dir: Path) -> None:
    for artifact in manifest.sources:
        path = artifacts_dir / artifact.local_filename
        if not path.is_file():
            raise PromotionError(f"missing local artifact {artifact.local_filename}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != artifact.sha256:
            raise PromotionError(f"hash mismatch for {artifact.local_filename}")


def promote(
    controls: list[ComplianceControl],
    manifest: SourceManifest,
    extracts: ExtractSet,
    *,
    verifier: str,
    verified_at: datetime,
) -> tuple[list[ComplianceControl], ExtractSet]:
    """Return verified controls and the extract set marked CONFIRMED. Pure; no I/O."""
    if not verifier.strip():
        raise PromotionError("a named human verifier is required")
    rejected = [e.extract_id for e in extracts.extracts if e.status is ExtractStatus.REJECTED]
    if rejected:
        raise PromotionError(f"rejected extracts must be resolved first: {rejected}")

    promoted: list[ComplianceControl] = []
    for control in controls:
        mine = [e for e in extracts.extracts if e.control_id == control.control_id]
        requirements = [e for e in mine if e.kind == "requirement"]
        if len(requirements) != 1:
            raise PromotionError(f"{control.control_id}: expected exactly one requirement extract")
        req = requirements[0]
        objectives = [
            AssessmentObjective(
                objective_id=e.objective_id,
                text=e.text,
                source=_verified_reference(
                    manifest.get(e.source_id), e.section, verifier, verified_at
                ),
            )
            for e in mine
            if e.kind == "objective"
        ]
        if not objectives:
            raise PromotionError(f"{control.control_id}: no objective extracts")
        promoted.append(
            control.model_copy(
                update={
                    "requirement_text": req.text,
                    "objectives": objectives,
                    "source": _verified_reference(
                        manifest.get(req.source_id), req.section, verifier, verified_at
                    ),
                }
            )
        )
    # Re-validate through the schema so VERIFIED invariants are enforced.
    promoted = [ComplianceControl.model_validate(c.model_dump()) for c in promoted]
    confirmed = extracts.model_copy(
        update={
            "extracts": [
                e.model_copy(update={"status": ExtractStatus.CONFIRMED}) for e in extracts.extracts
            ]
        }
    )
    return promoted, confirmed


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verifier", required=True)
    parser.add_argument("--artifacts-dir", type=Path)
    args = parser.parse_args(argv)

    raw_scope = json.loads(DEFAULT_SCOPE.read_text())
    controls = [ComplianceControl.model_validate(c) for c in raw_scope["controls"]]
    manifest = SourceManifest.model_validate_json(DEFAULT_MANIFEST.read_text())
    extracts = ExtractSet.model_validate_json(DEFAULT_EXTRACTS.read_text())
    if args.artifacts_dir:
        check_artifacts(manifest, args.artifacts_dir)

    promoted, confirmed = promote(
        controls, manifest, extracts, verifier=args.verifier, verified_at=datetime.now(UTC)
    )
    raw_scope["_comment"] = (
        "UC1 control scope. Requirement and objective text promoted from staged extracts after "
        "human verification (see data/sources/). Working labels are project paraphrases."
    )
    raw_scope["controls"] = [c.model_dump(mode="json") for c in promoted]
    DEFAULT_SCOPE.write_text(json.dumps(raw_scope, indent=2) + "\n")
    DEFAULT_EXTRACTS.write_text(confirmed.model_dump_json(indent=2) + "\n")
    print(f"Promoted {len(promoted)} controls; verifier recorded.")


if __name__ == "__main__":
    main()

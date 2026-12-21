"""Deterministic claim verification for UC4 packages, plus seeded defects for evaluation.

Every claim is checked exactly against the rules-decided fact sheet:
- status:   ref = control ID; value must equal that control's rules status
- figure:   ref = "<control>:<field>"; value must equal the supporting evidence's field
- date:     ref = "<evidence_id>:observed_at" or ":valid_until"; value must equal it (ISO)
- evidence: ref = an evidence ID recorded for that control
- policy:   ref = a citable policy chunk retrieved for that control

Package rules: the SSP and SAR each cover every control; every SAR section carries a status
claim; POA&M rows correspond exactly to the NOT_SATISFIED controls (missing or stale evidence is
"evidence needed", never a weakness). Overstated wording without a claim is beyond code; the
verifier agent looks for it.
"""

from __future__ import annotations

import copy

from complianceguard.documents.models import Claim, PackageDraft, Section, SystemPackageFacts


def _norm(v: str) -> str:
    v = v.strip().lower()
    try:
        f = float(v)
        return str(int(f)) if f.is_integer() else str(f)
    except ValueError:
        return v


def check_claim(claim: Claim, control_id: str, facts: SystemPackageFacts) -> str | None:
    """Returns a failure message, or None if the claim is supported."""
    controls = {c.control_id: c for c in facts.controls}
    c = controls.get(control_id)
    if c is None:
        return f"{claim.claim_id}: unknown control {control_id}"
    if claim.kind == "status":
        target = controls.get(claim.ref)
        if target is None:
            return f"{claim.claim_id}: status for unknown control {claim.ref}"
        if _norm(claim.value) != _norm(target.status):
            return f"{claim.claim_id}: status {claim.value!r} but rules say {target.status}"
        return None
    if claim.kind == "figure":
        ctrl, _, field = claim.ref.partition(":")
        target = controls.get(ctrl)
        if target is None or field not in target.figures:
            return f"{claim.claim_id}: no such figure {claim.ref!r}"
        if _norm(claim.value) != _norm(target.figures[field]):
            return (
                f"{claim.claim_id}: {claim.ref} is {target.figures[field]!r}, not {claim.value!r}"
            )
        return None
    if claim.kind == "date":
        ev_id, _, field = claim.ref.rpartition(":")
        ev = next((e for x in facts.controls for e in x.evidence if e.evidence_id == ev_id), None)
        if ev is None or field not in ("observed_at", "valid_until"):
            return f"{claim.claim_id}: no such date {claim.ref!r}"
        actual = getattr(ev, field)
        if actual is None or claim.value.strip() != actual.isoformat():
            return f"{claim.claim_id}: {claim.ref} is {actual}, not {claim.value!r}"
        return None
    if claim.kind == "evidence":
        if claim.ref not in {e.evidence_id for e in c.evidence}:
            return f"{claim.claim_id}: evidence {claim.ref!r} isn't recorded for {control_id}"
        return None
    if claim.kind == "policy":
        if claim.ref not in {p.chunk_id for p in c.policy}:
            return (
                f"{claim.claim_id}: policy {claim.ref!r} isn't a citable passage for {control_id}"
            )
        return None
    return f"{claim.claim_id}: unknown kind {claim.kind}"


def verify_package(draft: PackageDraft, facts: SystemPackageFacts) -> list[str]:
    failures: list[str] = []
    want = {c.control_id for c in facts.controls}
    gaps = {c.control_id for c in facts.controls if c.status == "NOT_SATISFIED"}
    for doc_name, sections in (("SSP", draft.ssp), ("SAR", draft.sar)):
        covered = {s.control_id for s in sections}
        if covered != want:
            failures.append(f"{doc_name} covers {sorted(covered)}, expected {sorted(want)}")
        for s in sections:
            for claim in s.claims:
                msg = check_claim(claim, s.control_id, facts)
                if msg:
                    failures.append(f"{doc_name} {s.control_id} {msg}")
    for s in draft.sar:
        if not any(cl.kind == "status" and cl.ref == s.control_id for cl in s.claims):
            failures.append(f"SAR {s.control_id}: no status claim")
    rows = {r.control_id for r in draft.poam}
    if rows != gaps:
        failures.append(f"POA&M rows {sorted(rows)} but the rules' gaps are {sorted(gaps)}")
    if len(draft.poam) != len(rows):
        failures.append("POA&M has duplicate rows")
    return failures


# --- Seeded defects (evaluation only) ---------------------------------------------------------

DEFECTS = (
    "wrong_figure",
    "wrong_status",
    "invented_evidence",
    "overstatement",
    "pending_requirement",
)
CODE_DETECTABLE = frozenset({"wrong_figure", "wrong_status", "invented_evidence"})
OVERSTATEMENT = "This control is fully implemented and operating effectively for every account."
PENDING_REQUIREMENT = (
    "NIST SP 800-171 additionally requires this control to be re-verified every 30 days."
)


def seed_defect(draft: PackageDraft, facts: SystemPackageFacts, kind: str) -> PackageDraft | None:
    """Plant exactly one defect. Returns None when the draft has nothing to mutate for `kind`."""
    d = copy.deepcopy(draft)
    gaps = [c.control_id for c in facts.controls if c.status != "SATISFIED"]

    def first(sections: list[Section], ckind: str):
        for s in sections:
            for i, cl in enumerate(s.claims):
                if cl.kind == ckind:
                    return s, i
        return None, None

    if kind == "wrong_figure":
        s, i = first(d.sar + d.ssp, "figure")
        if s is None:
            return None
        cl = s.claims[i]
        try:
            bumped = str(int(float(cl.value)) + 3)
        except ValueError:
            bumped = "false" if cl.value.strip().lower() == "true" else "true"
        s.claims[i] = cl.model_copy(update={"value": bumped})
    elif kind == "wrong_status":
        for s in d.sar:
            for i, cl in enumerate(s.claims):
                if cl.kind == "status" and cl.ref in gaps:
                    s.claims[i] = cl.model_copy(update={"value": "SATISFIED"})
                    return d
        return None
    elif kind == "invented_evidence":
        s, i = first(d.sar + d.ssp, "evidence")
        if s is None:
            return None
        s.claims[i] = s.claims[i].model_copy(update={"ref": "ev-not-in-the-record-1"})
    elif kind in ("overstatement", "pending_requirement"):
        target = (
            next((s for s in d.sar if s.control_id in gaps), None)
            if kind == "overstatement"
            else (d.sar[0] if d.sar else None)
        )
        if target is None:
            return None
        extra = OVERSTATEMENT if kind == "overstatement" else PENDING_REQUIREMENT
        target.text = (target.text.rstrip() + " " + extra)[:2500]
    else:
        raise ValueError(kind)
    return d

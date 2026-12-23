"""Rules → ML escalation for unstructured evidence (CG-02, ADR-0003).

When the rules engine escalates (tickets/attestations only), a categorizer annotates each
unstructured item with what it claims. ML output is triage context only:
- the finding status is never changed (it stays INSUFFICIENT_EVIDENCE);
- `decision_path` records `["rules", "ml"]` with the rules' escalation reason;
- low-confidence or unparseable predictions route to a human reviewer;
- otherwise the next action is to request the configuration export that would confirm or
  refute the claim.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import Field

from complianceguard.ml.categories import Categorizer, ControlLabel, EvidenceCategory
from complianceguard.rules.engine import UNSTRUCTURED_TYPES, RuleEvaluation
from complianceguard.schemas.common import StrictModel
from complianceguard.schemas.evidence import EvidenceRecord
from complianceguard.schemas.findings import AssessmentFinding, NextAction

DEFAULT_CONFIDENCE_THRESHOLD = 0.6

_CLAIM_TEXT = {
    EvidenceCategory.IMPLEMENTED_CLAIM: "claims the control is implemented",
    EvidenceCategory.GAP_REPORTED: "reports a gap",
    EvidenceCategory.REMEDIATION_IN_PROGRESS: "reports remediation in progress",
    EvidenceCategory.NOT_RELEVANT: "does not appear relevant",
}


class SemanticSignal(StrictModel):
    evidence_id: str
    category: EvidenceCategory
    control: ControlLabel
    confidence: float = Field(ge=0.0, le=1.0)
    valid: bool
    model: str


class TriageResult(StrictModel):
    evaluation: RuleEvaluation
    signals: list[SemanticSignal] = []
    finding: AssessmentFinding


class TriageInvariantError(RuntimeError):
    pass


def triage(
    evaluation: RuleEvaluation,
    evidence: Iterable[EvidenceRecord],
    categorizer: Categorizer,
    *,
    threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> TriageResult:
    """Annotate an escalated rules evaluation. Non-escalated evaluations pass through."""
    if not evaluation.escalate:
        return TriageResult(evaluation=evaluation, finding=evaluation.finding)

    considered = set(evaluation.considered_evidence_ids)
    items = [
        e for e in evidence if e.evidence_id in considered and e.evidence_type in UNSTRUCTURED_TYPES
    ]
    if not items:
        return TriageResult(evaluation=evaluation, finding=evaluation.finding)

    # Evidence text is untrusted data; categorizers treat it as input only.
    predictions = categorizer.predict([e.summary for e in items])
    signals = [
        SemanticSignal(
            evidence_id=e.evidence_id,
            category=p.category,
            control=p.control,
            confidence=min(p.category_confidence, p.control_confidence),
            valid=p.valid,
            model=categorizer.name,
        )
        for e, p in zip(items, predictions, strict=True)
    ]

    control_id = evaluation.control_id
    notes = []
    for s in signals:
        if not s.valid:
            notes.append(f"{s.evidence_id}: model output could not be parsed")
            continue
        note = f"{s.evidence_id} {_CLAIM_TEXT[s.category]} (confidence {s.confidence:.2f})"
        if s.control not in (ControlLabel.NONE, ControlLabel(control_id)):
            note += f"; it appears to concern {s.control.value}, not {control_id}"
        notes.append(note)
    needs_reviewer = any(not s.valid or s.confidence < threshold for s in signals)
    next_action = NextAction.ESCALATE_TO_REVIEWER if needs_reviewer else NextAction.REQUEST_EVIDENCE

    original = evaluation.finding
    updated = AssessmentFinding.model_validate(
        {
            **original.model_dump(),
            "decision_path": ["rules", "ml"],
            "escalation_reason": original.escalation_reason,
            "next_action": next_action,
            "gap_description": (
                f"{original.gap_description}; ML triage ({categorizer.name}): "
                + "; ".join(notes)
                + ". A current configuration export is required to confirm."
            ),
        }
    )
    if updated.status is not original.status or updated.sufficiency != original.sufficiency:
        raise TriageInvariantError("ML triage must not change status or sufficiency")
    return TriageResult(evaluation=evaluation, signals=signals, finding=updated)

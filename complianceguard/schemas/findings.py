"""Assessment finding schema (CG-02/CG-03).

Three distinct outcomes:
- SATISFIED: sufficient evidence shows the control objective is met.
- NOT_SATISFIED: sufficient evidence positively shows a gap.
- INSUFFICIENT_EVIDENCE: the evidence cannot support either conclusion.

Missing evidence is never proof of noncompliance, so NOT_SATISFIED requires SUFFICIENT
evidence and a described gap. Findings are drafts; approval state lives in schemas.review.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from complianceguard.schemas.common import Identifier, StrictModel, utcnow
from complianceguard.schemas.evidence import EvidenceSufficiency, SufficiencyLevel


class FindingStatus(StrEnum):
    SATISFIED = "SATISFIED"
    NOT_SATISFIED = "NOT_SATISFIED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class NextAction(StrEnum):
    NONE = "NONE"
    REQUEST_EVIDENCE = "REQUEST_EVIDENCE"
    RECOLLECT_CURRENT_EVIDENCE = "RECOLLECT_CURRENT_EVIDENCE"
    INVESTIGATE_CONFLICT = "INVESTIGATE_CONFLICT"
    ESCALATE_TO_REVIEWER = "ESCALATE_TO_REVIEWER"
    DRAFT_REMEDIATION = "DRAFT_REMEDIATION"


class AuthorType(StrEnum):
    SYSTEM = "SYSTEM"  # deterministic rules engine
    AGENT = "AGENT"
    HUMAN = "HUMAN"


class Citation(StrictModel):
    kind: Literal["evidence", "requirement"]
    source_id: Identifier
    locator: str | None = None
    quoted_passage: str | None = Field(default=None, max_length=1000)


class AssessmentFinding(StrictModel):
    finding_id: Identifier
    case_id: Identifier
    tenant_id: Identifier
    control_id: Identifier
    objective_id: str | None = None
    status: FindingStatus
    sufficiency: EvidenceSufficiency
    supporting_evidence_ids: list[Identifier] = []
    citations: list[Citation] = []
    rationale: str = Field(min_length=1)
    uncertainty: float = Field(ge=0.0, le=1.0)
    gap_description: str | None = None
    next_action: NextAction
    # CG-02: ordered record of which layers decided, and why escalation happened.
    decision_path: list[Literal["rules", "ml", "llm"]] = Field(min_length=1)
    escalation_reason: str | None = None
    authored_by: AuthorType
    created_at: datetime = Field(default_factory=utcnow)

    @model_validator(mode="after")
    def _status_consistency(self) -> AssessmentFinding:
        if self.sufficiency.control_id != self.control_id:
            raise ValueError("sufficiency control_id must match finding control_id")

        cited_evidence = {c.source_id for c in self.citations if c.kind == "evidence"}

        if self.status in (FindingStatus.SATISFIED, FindingStatus.NOT_SATISFIED):
            if self.sufficiency.level is not SufficiencyLevel.SUFFICIENT:
                raise ValueError(
                    f"{self.status} requires SUFFICIENT evidence; "
                    "use INSUFFICIENT_EVIDENCE for missing, stale or conflicting evidence"
                )
            if not self.supporting_evidence_ids:
                raise ValueError(f"{self.status} requires supporting evidence ids")
            unknown = set(self.supporting_evidence_ids) - set(self.sufficiency.evidence_ids)
            if unknown:
                raise ValueError(f"supporting evidence not in sufficiency set: {sorted(unknown)}")
            uncited = set(self.supporting_evidence_ids) - cited_evidence
            if uncited:
                raise ValueError(f"supporting evidence lacks citations: {sorted(uncited)}")

        if self.status is FindingStatus.NOT_SATISFIED and not self.gap_description:
            raise ValueError("NOT_SATISFIED requires a gap_description grounded in evidence")

        if self.status is FindingStatus.INSUFFICIENT_EVIDENCE:
            if self.sufficiency.level is SufficiencyLevel.SUFFICIENT:
                raise ValueError("INSUFFICIENT_EVIDENCE contradicts SUFFICIENT evidence")
            if not self.gap_description:
                raise ValueError("INSUFFICIENT_EVIDENCE requires a gap_description")
            if self.next_action is NextAction.NONE:
                raise ValueError("INSUFFICIENT_EVIDENCE requires a next action")

        if len(self.decision_path) > 1 and not self.escalation_reason:
            raise ValueError("escalation beyond the first layer requires escalation_reason")
        return self

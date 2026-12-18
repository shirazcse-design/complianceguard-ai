"""Draft records written by the two draft-only tools (PRD §10). Drafts are never decisions:
an ApprovalRecord starts in DRAFT and only a human can approve, reject or override."""

from __future__ import annotations

from pydantic import Field

from complianceguard.schemas.common import Identifier, StrictModel
from complianceguard.schemas.findings import AssessmentFinding, FindingStatus
from complianceguard.schemas.review import ApprovalRecord


class AssessmentDraft(StrictModel):
    draft_id: Identifier
    idempotency_key: Identifier
    finding: AssessmentFinding  # status from deterministic rules (+ ML triage notes)
    narrative: str  # agent-written, redacted
    cited_evidence_ids: list[str] = []
    cited_chunk_ids: list[str] = []
    agent_assessment: FindingStatus | None = None
    reviewer_attention: list[str] = []
    approval: ApprovalRecord
    authored_by: str = Field(description="agent principal id, or 'harness-fallback'")


class RemediationDraft(StrictModel):
    draft_id: Identifier
    idempotency_key: Identifier
    control_id: str
    finding_id: str
    steps: list[str]

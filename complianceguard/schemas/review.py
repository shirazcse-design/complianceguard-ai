"""Human review and approval schemas (CG-06, CG-09).

Reviewer identity is copied from the trusted request context by
`guardrails.approval.apply_review_action`; callers never supply it directly.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field, model_validator

from complianceguard.schemas.common import Identifier, StrictModel, utcnow
from complianceguard.schemas.findings import FindingStatus


class ReviewState(StrEnum):
    DRAFT = "DRAFT"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    OVERRIDDEN = "OVERRIDDEN"


TERMINAL_REVIEW_STATES: frozenset[ReviewState] = frozenset(
    {ReviewState.APPROVED, ReviewState.REJECTED, ReviewState.OVERRIDDEN}
)


class ReviewAction(StrEnum):
    SUBMIT = "SUBMIT"
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    OVERRIDE = "OVERRIDE"
    RETURN_FOR_REWORK = "RETURN_FOR_REWORK"


class HumanReview(StrictModel):
    review_id: Identifier
    finding_id: Identifier
    case_id: Identifier
    tenant_id: Identifier
    actor_id: Identifier
    actor_role: str
    action: ReviewAction
    from_state: ReviewState
    to_state: ReviewState
    comment: str | None = Field(default=None, max_length=2000)
    override_status: FindingStatus | None = None
    audit_event_id: Identifier
    created_at: datetime = Field(default_factory=utcnow)

    @model_validator(mode="after")
    def _justification(self) -> HumanReview:
        if self.action in (ReviewAction.REJECT, ReviewAction.OVERRIDE) and not self.comment:
            raise ValueError(f"{self.action} requires a reviewer comment")
        if self.action is ReviewAction.OVERRIDE and self.override_status is None:
            raise ValueError("OVERRIDE requires override_status")
        if self.action is not ReviewAction.OVERRIDE and self.override_status is not None:
            raise ValueError("override_status is only valid for OVERRIDE")
        return self


class ApprovalRecord(StrictModel):
    finding_id: Identifier
    case_id: Identifier
    tenant_id: Identifier
    proposed_status: FindingStatus
    state: ReviewState = ReviewState.DRAFT
    final_status: FindingStatus | None = None
    history: list[HumanReview] = []

    @model_validator(mode="after")
    def _final_status_only_when_decided(self) -> ApprovalRecord:
        decided = self.state in (ReviewState.APPROVED, ReviewState.OVERRIDDEN)
        if decided and self.final_status is None:
            raise ValueError(f"{self.state} requires final_status")
        if not decided and self.final_status is not None:
            raise ValueError("final_status is only set on APPROVED or OVERRIDDEN")
        return self

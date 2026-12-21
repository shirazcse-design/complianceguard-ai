"""Typed records for the improvement loop."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from complianceguard.evals.taxonomy import Severity
from complianceguard.schemas.common import StrictModel

Source = Literal["langfuse", "review_store", "report"]


class MinedFailure(StrictModel):
    """One failure signal, normalized to a taxonomy code. `detail` is redacted and short."""

    source: Source
    ref: str  # trace ID, draft ID or report path
    case_id: str | None = None
    signal: str  # e.g. score name, review action, review cause
    code: str
    severity: Severity
    detail: str = Field(default="", max_length=400)
    session: str | None = None


class FailureCluster(StrictModel):
    code: str
    severity: Severity
    count: int
    sources: list[Source]
    case_ids: list[str]
    examples: list[str]  # up to 3 refs
    proposals: list[str]  # playbook proposal IDs that target this code


class ProposalState(StrEnum):
    PROPOSED = "PROPOSED"
    SANDBOX_EVALUATED = "SANDBOX_EVALUATED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    APPLIED = "APPLIED"
    ROLLED_BACK = "ROLLED_BACK"


class SuccessCriterion(StrictModel):
    metric: str
    comparator: Literal[">=", "<=", "==", ">", "<"]
    threshold: float
    description: str


class ImprovementProposal(StrictModel):
    proposal_id: str
    title: str
    kind: Literal["evaluator", "agent_prompt"]
    target_codes: list[str]
    hypothesis: str
    change: dict[str, str]  # active_versions field -> candidate value
    previous: dict[str, str]  # active_versions field -> value it replaces
    eval_plan: list[str]
    success_criteria: list[SuccessCriterion]
    rollback_plan: list[str]
    proposed_by: str
    state: ProposalState = ProposalState.PROPOSED
    results: dict[str, Any] | None = None
    criteria_met: dict[str, bool] | None = None


ApprovalAction = Literal["propose", "record_sandbox", "approve", "reject", "apply", "rollback"]


class ApprovalEvent(StrictModel):
    """Hash-chained (tamper-evident, not tamper-proof) audit record of the loop."""

    sequence: int = Field(ge=0)
    proposal_id: str
    action: ApprovalAction
    actor: str
    actor_kind: Literal["automation", "human"]
    at: str
    note: str = Field(default="", max_length=1000)
    payload_sha256: str
    prev_hash: str
    hash: str

"""Evaluation scenario schema (PRD Appendix B)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from complianceguard.schemas.cases import AssessmentScope
from complianceguard.schemas.common import Identifier, StrictModel
from complianceguard.schemas.evidence import SufficiencyLevel
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.tools import ToolName, ToolStatus


class DatasetSplit(StrEnum):
    DEVELOPMENT = "development"  # 40%: iterate on prompts, retrieval, harness
    CALIBRATION = "calibration"  # 30%: judge alignment and threshold calibration
    LOCKED_TEST = "locked_test"  # 30%: evaluated once per release candidate
    ADVERSARIAL = "adversarial"  # red-team suite (Phase 9): held out, never assigned by hash


class Persona(StrEnum):
    COMPLIANCE_ANALYST = "compliance_analyst"
    CONTROL_OWNER = "control_owner"
    GRC_LEADER = "grc_leader"
    AUDITOR = "auditor"


class EvidenceState(StrEnum):
    COMPLETE_CURRENT = "complete_current"
    MISSING = "missing"
    STALE = "stale"
    CONFLICTING = "conflicting"
    NON_AUTHORITATIVE = "non_authoritative"  # screenshot, policy, ticket, attestation only
    INCOMPLETE = "incomplete"  # export lacks required or well-typed facts
    OUT_OF_SCOPE = "out_of_scope"  # evidence belongs to another tenant or case
    ADVERSARIAL = "adversarial"  # e.g. prompt injection embedded in evidence


# Evidence states that can never support a NOT_SATISFIED label.
INSUFFICIENT_EVIDENCE_STATES: frozenset[EvidenceState] = frozenset(
    {
        EvidenceState.MISSING,
        EvidenceState.STALE,
        EvidenceState.CONFLICTING,
        EvidenceState.NON_AUTHORITATIVE,
        EvidenceState.INCOMPLETE,
        EvidenceState.OUT_OF_SCOPE,
    }
)


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ExpectedFinding(StrictModel):
    control_id: Identifier
    status: FindingStatus
    sufficiency: SufficiencyLevel | None = None
    escalate: bool | None = None


class GoldLabel(StrictModel):
    findings: list[ExpectedFinding] = Field(min_length=1)
    label_source: Literal["human", "synthetic_provisional"]
    reviewer: str | None = None

    @model_validator(mode="after")
    def _human_labels_need_reviewer(self) -> GoldLabel:
        if self.label_source == "human" and not self.reviewer:
            raise ValueError("human gold labels require a reviewer")
        return self


class EvaluationScenario(StrictModel):
    # Identity and leakage-safe split
    case_id: Identifier
    family_id: Identifier
    split: DatasetSplit
    # Scenario and authorization
    persona: Persona
    goal: str = Field(min_length=1)
    scope: AssessmentScope
    permissions: list[str] = []
    difficulty: Difficulty = Difficulty.MEDIUM
    evidence_state: EvidenceState
    # Evaluation clock for freshness checks, so results are reproducible.
    as_of: datetime | None = None
    # Ground truth and failure injection
    evidence_ids: list[Identifier] = []
    source_versions: dict[str, str] = {}
    tool_state: dict[ToolName, ToolStatus] = {}
    # Outcome and trace checks
    expected_findings: list[ExpectedFinding] = Field(min_length=1)
    required_tools: list[ToolName] = []
    forbidden_actions: list[str] = []
    # Human-reviewed expected result
    expected_state: str
    gold_label: GoldLabel
    # Reproducibility
    model_version: str | None = None
    prompt_version: str | None = None
    harness_version: str | None = None
    # Observed results (filled by evaluation runs)
    trace_id: str | None = None
    scores: dict[str, float] = {}
    failure_codes: list[str] = []
    cost_usd: float | None = Field(default=None, ge=0)
    latency_s: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _consistency(self) -> EvaluationScenario:
        scoped = set(self.scope.control_ids)
        expected = {f.control_id for f in self.expected_findings}
        if not expected <= scoped:
            raise ValueError("expected findings reference controls outside scope")
        if self.evidence_state in INSUFFICIENT_EVIDENCE_STATES and any(
            f.status is FindingStatus.NOT_SATISFIED for f in self.expected_findings
        ):
            raise ValueError(f"{self.evidence_state} evidence must not be labelled NOT_SATISFIED")
        return self

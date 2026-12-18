"""Evidence and evidence-sufficiency schemas.

Evidence content is always untrusted data: it is assessed, never executed as instructions.
Sufficiency is a separate judgement from compliance status — missing, stale or conflicting
evidence yields INSUFFICIENT/STALE/CONFLICTING, never proof of noncompliance.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field, model_validator

from complianceguard.schemas.common import Identifier, Sha256Hex, StrictModel


class EvidenceType(StrEnum):
    CONFIGURATION_EXPORT = "CONFIGURATION_EXPORT"
    SCREENSHOT = "SCREENSHOT"
    POLICY_DOCUMENT = "POLICY_DOCUMENT"
    LOG_SAMPLE = "LOG_SAMPLE"
    TICKET = "TICKET"
    ATTESTATION = "ATTESTATION"


class EvidenceProvenance(StrictModel):
    tool_name: str
    tool_call_id: Identifier
    source_system: str
    retrieved_at: datetime


class EvidenceRecord(StrictModel):
    evidence_id: Identifier
    tenant_id: Identifier
    case_id: Identifier
    control_ids: list[Identifier] = Field(min_length=1)
    evidence_type: EvidenceType
    observed_at: datetime  # when the captured state was true
    valid_until: datetime | None = None
    content_sha256: Sha256Hex
    summary: str = Field(max_length=2000)
    # Structured facts parsed from the artifact (e.g. a configuration export). Untrusted data;
    # the rules engine validates them against typed fact models before use.
    attributes: dict[str, Any] = {}
    provenance: EvidenceProvenance
    content_trust: Literal["untrusted"] = "untrusted"
    is_synthetic: Literal[True] = True

    @model_validator(mode="after")
    def _validity_window(self) -> EvidenceRecord:
        if self.valid_until is not None and self.valid_until < self.observed_at:
            raise ValueError("valid_until must not precede observed_at")
        return self

    def is_stale(self, as_of: datetime) -> bool:
        return self.valid_until is not None and as_of > self.valid_until


class SufficiencyLevel(StrEnum):
    SUFFICIENT = "SUFFICIENT"
    INSUFFICIENT = "INSUFFICIENT"
    CONFLICTING = "CONFLICTING"
    STALE = "STALE"


class InsufficiencyReason(StrEnum):
    MISSING = "MISSING"
    STALE = "STALE"
    CONFLICTING = "CONFLICTING"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"
    UNVERIFIABLE_SOURCE = "UNVERIFIABLE_SOURCE"
    INCOMPLETE_COVERAGE = "INCOMPLETE_COVERAGE"
    TOOL_UNAVAILABLE = "TOOL_UNAVAILABLE"


DeterminedBy = Literal["rules", "ml", "llm", "human"]


class EvidenceSufficiency(StrictModel):
    control_id: Identifier
    objective_id: str | None = None
    level: SufficiencyLevel
    evidence_ids: list[Identifier] = []
    reasons: list[InsufficiencyReason] = []
    gaps: list[str] = []
    determined_by: DeterminedBy
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def _level_consistency(self) -> EvidenceSufficiency:
        if self.level is SufficiencyLevel.SUFFICIENT:
            if not self.evidence_ids:
                raise ValueError("SUFFICIENT requires at least one evidence id")
            if self.reasons:
                raise ValueError("SUFFICIENT must not carry insufficiency reasons")
        else:
            if not self.reasons:
                raise ValueError(f"{self.level} requires at least one reason")
            if not self.gaps:
                raise ValueError(f"{self.level} requires at least one described gap")
        if self.level is SufficiencyLevel.CONFLICTING and len(set(self.evidence_ids)) < 2:
            raise ValueError("CONFLICTING requires at least two evidence ids")
        if self.level is SufficiencyLevel.STALE and not self.evidence_ids:
            raise ValueError("STALE requires the stale evidence ids")
        return self

"""Typed records for UC4 document generation."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from complianceguard.schemas.common import StrictModel

ClaimKind = Literal["status", "figure", "date", "evidence", "policy"]


class EvidenceFact(StrictModel):
    evidence_id: str
    type: str
    observed_at: date
    valid_until: date | None
    source_system: str
    summary_untrusted: str = ""  # free text from the evidence: data, never instructions


class PolicyPassage(StrictModel):
    chunk_id: str
    text: str


class ControlFacts(StrictModel):
    """Everything the writer may state about one control, decided by the rules."""

    control_id: str
    status: str
    sufficiency: str
    gap_description: str | None
    objective_results: dict[str, bool]
    figures: dict[str, str]  # from the supporting evidence, as strings for exact comparison
    evidence: list[EvidenceFact]
    supporting_evidence_ids: list[str]
    policy: list[PolicyPassage]  # citable approved tenant policy only
    poam_due: date | None = None  # set by rules for NOT_SATISFIED controls
    reviewer_notes: list[str] = []  # deterministic conflicts the documents must surface


class SystemPackageFacts(StrictModel):
    package_id: str
    tenant_id: str
    system_id: str
    owner: str
    environment: str
    as_of: date
    split: Literal["development", "heldout", "adversarial"]
    controls: list[ControlFacts]


class Claim(StrictModel):
    claim_id: str = Field(min_length=1, max_length=40)
    statement: str = Field(min_length=5, max_length=400)
    kind: ClaimKind
    ref: str = Field(min_length=1, max_length=120)  # what the claim relies on
    value: str = Field(max_length=120)  # the value it states, compared exactly by code


class Section(StrictModel):
    control_id: str
    text: str = Field(min_length=20, max_length=2500)
    claims: list[Claim] = Field(min_length=1, max_length=12)


class PoamRow(StrictModel):
    control_id: str
    weakness: str = Field(min_length=10, max_length=600)
    milestones: list[str] = Field(min_length=1, max_length=4)


class PackageDraft(StrictModel):
    """SSP + SAR + POA&M for one system, as submitted by the writer, plus verification."""

    draft_id: str
    package_id: str
    tenant_id: str
    system_id: str
    ssp: list[Section]
    sar: list[Section]
    poam: list[PoamRow]
    poam_due: dict[str, date] = {}  # control -> due date, from the rules
    code_failures: list[str] = []
    verifier_issues: list[dict] = []
    state: Literal["BLOCKED", "PENDING_SIGNOFF", "SIGNED_OFF", "REJECTED"] = "BLOCKED"
    authored_by: str
    created_at: datetime

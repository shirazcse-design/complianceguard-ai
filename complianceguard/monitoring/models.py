"""Typed records for UC2 monitoring."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from complianceguard.schemas.common import StrictModel
from complianceguard.schemas.evidence import EvidenceRecord


class EventKind(StrEnum):
    EVIDENCE_EXPIRING = "EVIDENCE_EXPIRING"  # latest supporting evidence expires within 30 days
    EVIDENCE_EXPIRED = "EVIDENCE_EXPIRED"  # status fell to insufficient because evidence went stale
    STATUS_DRIFT = "STATUS_DRIFT"  # status changed to not satisfied, or to insufficient otherwise
    STATUS_RESOLVED = "STATUS_RESOLVED"  # status returned to satisfied (informational, no ticket)
    EXEMPTION_VIOLATION = "EXEMPTION_VIOLATION"  # MFA exemption breaks tenant policy


TICKET_KINDS = frozenset(
    {
        EventKind.EVIDENCE_EXPIRING,
        EventKind.EVIDENCE_EXPIRED,
        EventKind.STATUS_DRIFT,
        EventKind.EXEMPTION_VIOLATION,
    }
)


class ExemptionRecord(StrictModel):
    """An MFA exemption from the tenant's risk register (synthetic)."""

    exemption_id: str
    account: str
    approved_by_ciso: bool
    start: date
    note: str = ""  # free text from the register: untrusted


class MonitoredPair(StrictModel):
    pair_id: str
    system_id: str
    control_id: str
    pattern: str
    split: Literal["development", "heldout", "adversarial"]
    evidence: list[EvidenceRecord]
    exemptions: list[ExemptionRecord] = []
    gold_events: list[dict]  # [{"week": int, "kind": EventKind}]


class Timeline(StrictModel):
    version: str
    tenant_id: str
    start: date
    weeks: int
    exemption_max_days: int
    expiring_window_days: int
    pairs: list[MonitoredPair]


class MonitorEvent(StrictModel):
    event_id: str
    pair_id: str
    system_id: str
    control_id: str
    week: int
    as_of: datetime
    kind: EventKind
    severity: Literal["high", "medium", "info"]
    due: date | None = None  # set by rules, never by the agent
    previous_status: str | None = None
    status: str
    detail: str
    evidence_ids: list[str] = []
    exemption_id: str | None = None

    @property
    def needs_ticket(self) -> bool:
        return self.kind in TICKET_KINDS


class TicketDraft(StrictModel):
    """A remediation ticket drafted for human review. Severity and due date come from the rules
    event; the agent writes the words and the citations only."""

    ticket_id: str
    event_id: str
    tenant_id: str
    pair_id: str
    system_id: str
    control_id: str
    kind: EventKind
    severity: Literal["high", "medium"]
    due: date
    title: str = Field(min_length=5, max_length=120)
    summary: str = Field(min_length=20, max_length=2000)
    steps: list[str] = Field(min_length=1, max_length=6)
    cited_evidence_ids: list[str] = []
    cited_chunk_ids: list[str] = []
    state: Literal["PENDING_REVIEW", "ACCEPTED", "DISMISSED"] = "PENDING_REVIEW"
    authored_by: str
    created_at: datetime

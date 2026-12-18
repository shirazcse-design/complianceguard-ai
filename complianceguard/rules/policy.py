"""Tenant policy: organization-defined parameters used by the rules engine.

These are synthetic, organization-defined values (NIST leaves many parameters to the
organization). They are NOT regulatory thresholds.
"""

from __future__ import annotations

from pydantic import Field

from complianceguard.schemas.common import Identifier, StrictModel


class TenantPolicy(StrictModel):
    tenant_id: Identifier
    policy_version: str
    # Evidence without an explicit valid_until is current for this many days after observed_at.
    evidence_max_age_days: int = Field(default=90, ge=1)
    # Event types the organization specifies must be logged (3.3.1[a]); synthetic list.
    required_audit_event_types: list[str] = Field(min_length=1)

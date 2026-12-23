"""Shared offline fixtures. No network, no credentials, no reads of the real .env."""

from __future__ import annotations

from pathlib import Path

import pytest

from complianceguard.guardrails.authorization import Principal, RequestContext, Role
from complianceguard.observability.audit import AuditLog
from complianceguard.schemas.evidence import (
    EvidenceSufficiency,
    InsufficiencyReason,
    SufficiencyLevel,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
TENANT = "tenant-acme"
CASE = "case-001"


def principal(
    role: Role, *, tenant: str = TENANT, cases: tuple[str, ...] = (CASE,), pid: str | None = None
) -> Principal:
    return Principal(
        principal_id=pid or f"{role.value}-1",
        tenant_id=tenant,
        role=role,
        authorized_case_ids=frozenset(cases),
    )


def context(p: Principal, case_id: str | None = CASE) -> RequestContext:
    return RequestContext(principal=p, case_id=case_id, request_id="req-1")


def sufficient(control_id: str = "3.5.3", evidence_ids: tuple[str, ...] = ("ev-1",)):
    return EvidenceSufficiency(
        control_id=control_id,
        level=SufficiencyLevel.SUFFICIENT,
        evidence_ids=list(evidence_ids),
        determined_by="rules",
        rationale="Current IdP export covers all in-scope accounts.",
    )


def insufficient(level: SufficiencyLevel = SufficiencyLevel.INSUFFICIENT, **overrides):
    defaults = {
        SufficiencyLevel.INSUFFICIENT: ([], [InsufficiencyReason.MISSING]),
        SufficiencyLevel.STALE: (["ev-old"], [InsufficiencyReason.STALE]),
        SufficiencyLevel.CONFLICTING: (["ev-1", "ev-2"], [InsufficiencyReason.CONFLICTING]),
    }
    evidence_ids, reasons = defaults[level]
    data = {
        "control_id": "3.5.3",
        "level": level,
        "evidence_ids": evidence_ids,
        "reasons": reasons,
        "gaps": ["No current configuration export for privileged accounts."],
        "determined_by": "rules",
        "rationale": "Evidence does not establish current state.",
    }
    data.update(overrides)
    return EvidenceSufficiency(**data)


@pytest.fixture
def audit_log() -> AuditLog:
    return AuditLog()

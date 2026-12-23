"""Case intake validation (CG-01): typed request in, AssessmentCase out, invalid scope rejected.

Tenant and requester identity come from the trusted RequestContext. A request body that
tries to set them, names another tenant, or asks for unsupported controls is rejected.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field, ValidationError

from complianceguard.guardrails.authorization import (
    Action,
    AuthorizationError,
    RequestContext,
    require,
)
from complianceguard.rules.facts import SUPPORTED_CONTROLS
from complianceguard.schemas.cases import AssessmentCase, AssessmentScope, SystemEnvironment
from complianceguard.schemas.common import Identifier, StrictModel


class CaseIntakeRequest(StrictModel):
    """Client-supplied fields only. No tenant_id or requested_by: those come from context."""

    case_id: Identifier
    title: str = Field(min_length=1, max_length=200)
    system_id: Identifier
    environment: SystemEnvironment
    control_ids: list[Identifier] = Field(min_length=1)


class IntakeError(ValueError):
    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def validate_case_request(
    raw: dict[str, Any],
    context: RequestContext,
    *,
    known_systems: frozenset[str] | None = None,
) -> AssessmentCase:
    principal = context.principal
    try:
        require(principal, Action.CREATE_CASE, tenant_id=principal.tenant_id, case_id=None)
    except AuthorizationError as exc:
        raise IntakeError([f"not authorized: {exc.decision.reason}"]) from exc

    try:
        request = CaseIntakeRequest.model_validate(raw)
    except ValidationError as exc:
        reasons = [f"{'.'.join(map(str, e['loc'])) or 'request'}: {e['msg']}" for e in exc.errors()]
        raise IntakeError(reasons) from exc

    reasons = []
    unsupported = sorted(set(request.control_ids) - SUPPORTED_CONTROLS)
    if unsupported:
        reasons.append(f"unsupported controls: {unsupported}")
    if known_systems is not None and request.system_id not in known_systems:
        reasons.append(f"unknown system for tenant: {request.system_id}")
    if reasons:
        raise IntakeError(reasons)

    try:
        return AssessmentCase(
            case_id=request.case_id,
            tenant_id=principal.tenant_id,
            title=request.title,
            scope=AssessmentScope(
                tenant_id=principal.tenant_id,
                system_id=request.system_id,
                environment=request.environment,
                control_ids=request.control_ids,
            ),
            requested_by=principal.principal_id,
        )
    except ValidationError as exc:
        raise IntakeError([e["msg"] for e in exc.errors()]) from exc

"""Deterministic, deny-by-default authorization (PRD §10, §12, §18).

Identity, role, tenant and authorized cases originate only from a `RequestContext` built by
the trusted application/auth layer. Model output can never widen scope: tool arguments that
contain scope fields are rejected, and every check runs in code independently of the model.

Check order: known role → tenant match → case membership → role permission.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from complianceguard.schemas.tools import RESERVED_SCOPE_FIELDS, ToolCallArgs, ToolName


class Role(StrEnum):
    COMPLIANCE_ANALYST = "compliance_analyst"
    CONTROL_OWNER = "control_owner"
    GRC_LEADER = "grc_leader"
    AUDITOR = "auditor"
    AGENT_SERVICE = "agent_service"


class Action(StrEnum):
    CREATE_CASE = "create_case"
    RUN_ASSESSMENT = "run_assessment"
    READ_CONTROLS = "read_controls"
    READ_EVIDENCE = "read_evidence"
    READ_SYSTEM_CONFIG = "read_system_config"
    VALIDATE_EVIDENCE = "validate_evidence"
    CREATE_ASSESSMENT_DRAFT = "create_assessment_draft"
    CREATE_REMEDIATION_DRAFT = "create_remediation_draft"
    SUBMIT_FOR_REVIEW = "submit_for_review"
    APPROVE_FINDING = "approve_finding"
    REJECT_FINDING = "reject_finding"
    OVERRIDE_FINDING = "override_finding"
    RETURN_FOR_REWORK = "return_for_rework"
    READ_AUDIT_LOG = "read_audit_log"
    # UC2 (Phase 11): monitoring tickets belong to monitored systems, not cases.
    READ_TICKETS = "read_tickets"
    DECIDE_TICKET = "decide_ticket"
    # UC4 (Phase 12): system documents (SSP, SAR, POA&M) are signed off per system.
    READ_DOCUMENTS = "read_documents"
    SIGN_OFF_DOCUMENT = "sign_off_document"
    # UC5 (Phase 13): the policy and audit copilot (read-only answers, tenant from the login).
    ASK_COPILOT = "ask_copilot"
    # UC6 (Phase 14): access-review queue; a decision only records a request for IT.
    READ_ACCESS_REVIEWS = "read_access_reviews"
    DECIDE_ACCESS_REVIEW = "decide_access_review"
    # UC7 (Phase 15): onboarding drafts; approval records the draft, the app sends nothing.
    READ_ONBOARDING = "read_onboarding"
    APPROVE_ONBOARDING = "approve_onboarding"
    # Phase 16: the local demo console runs scripted or replayed agents to create drafts.
    RUN_DEMO_AGENT = "run_demo_agent"
    # Out of MVP scope: granted to no role, always denied.
    EXECUTE_REMEDIATION = "execute_remediation"
    MODIFY_PERMISSIONS = "modify_permissions"


# Tenant-wide actions; every other action requires an authorized case.
TENANT_SCOPED_ACTIONS: frozenset[Action] = frozenset(
    {Action.CREATE_CASE, Action.READ_CONTROLS, Action.READ_AUDIT_LOG, Action.READ_TICKETS,
     Action.DECIDE_TICKET, Action.READ_DOCUMENTS, Action.SIGN_OFF_DOCUMENT, Action.ASK_COPILOT,
     Action.READ_ACCESS_REVIEWS, Action.DECIDE_ACCESS_REVIEW, Action.READ_ONBOARDING,
     Action.APPROVE_ONBOARDING, Action.RUN_DEMO_AGENT}
)  # fmt: skip

HUMAN_DECISION_ACTIONS: frozenset[Action] = frozenset(
    {
        Action.APPROVE_FINDING,
        Action.REJECT_FINDING,
        Action.OVERRIDE_FINDING,
        Action.RETURN_FOR_REWORK,
        Action.DECIDE_TICKET,
        Action.SIGN_OFF_DOCUMENT,
        Action.DECIDE_ACCESS_REVIEW,
        Action.APPROVE_ONBOARDING,
    }
)

_READS = frozenset(
    {
        Action.READ_CONTROLS,
        Action.READ_EVIDENCE,
        Action.READ_SYSTEM_CONFIG,
        Action.VALIDATE_EVIDENCE,
    }
)
_DRAFTS = frozenset({Action.CREATE_ASSESSMENT_DRAFT, Action.CREATE_REMEDIATION_DRAFT})

ROLE_PERMISSIONS: dict[Role, frozenset[Action]] = {
    Role.AGENT_SERVICE: _READS | _DRAFTS | {Action.SUBMIT_FOR_REVIEW},
    Role.COMPLIANCE_ANALYST: _READS
    | _DRAFTS
    | {
        Action.CREATE_CASE,
        Action.RUN_ASSESSMENT,
        Action.RUN_DEMO_AGENT,
        Action.SUBMIT_FOR_REVIEW,
        Action.RETURN_FOR_REWORK,
        Action.READ_TICKETS,
        Action.READ_DOCUMENTS,
        Action.ASK_COPILOT,
        Action.READ_ONBOARDING,
    },
    # Control owners may request and run assessments of their controls; segregation of duties
    # (guardrails.approval) then stops them from deciding findings on cases they requested/ran.
    Role.CONTROL_OWNER: _READS
    | {
        Action.CREATE_CASE,
        Action.RUN_ASSESSMENT,
        Action.RUN_DEMO_AGENT,
        Action.APPROVE_FINDING,
        Action.REJECT_FINDING,
        Action.OVERRIDE_FINDING,
        Action.RETURN_FOR_REWORK,
        Action.READ_TICKETS,
        Action.DECIDE_TICKET,
        Action.READ_DOCUMENTS,
        Action.ASK_COPILOT,
        Action.READ_ACCESS_REVIEWS,
        Action.DECIDE_ACCESS_REVIEW,
    },
    Role.GRC_LEADER: _READS
    | {
        Action.READ_AUDIT_LOG,
        Action.READ_TICKETS,
        Action.READ_DOCUMENTS,
        Action.SIGN_OFF_DOCUMENT,
        Action.ASK_COPILOT,
        Action.READ_ACCESS_REVIEWS,
        Action.READ_ONBOARDING,
        Action.APPROVE_ONBOARDING,
    },
    Role.AUDITOR: _READS
    | {Action.READ_AUDIT_LOG, Action.READ_TICKETS, Action.READ_DOCUMENTS, Action.ASK_COPILOT,
       Action.READ_ACCESS_REVIEWS, Action.READ_ONBOARDING},
}  # fmt: skip

# Invariants checked at import time (explicit raises, so `python -O` cannot strip them):
# agents never decide, nobody remediates or changes permissions in the MVP.
if ROLE_PERMISSIONS[Role.AGENT_SERVICE] & HUMAN_DECISION_ACTIONS:
    raise RuntimeError("agent_service must not hold human decision permissions")
if any(
    {Action.EXECUTE_REMEDIATION, Action.MODIFY_PERMISSIONS} & perms
    for perms in ROLE_PERMISSIONS.values()
):
    raise RuntimeError("no role may execute remediation or modify permissions in the MVP")

TOOL_ACTIONS: dict[ToolName, Action] = {
    ToolName.SEARCH_CONTROLS: Action.READ_CONTROLS,
    ToolName.GET_CONTROL_REQUIREMENTS: Action.READ_CONTROLS,
    ToolName.COLLECT_EVIDENCE: Action.READ_EVIDENCE,
    ToolName.VALIDATE_EVIDENCE: Action.VALIDATE_EVIDENCE,
    ToolName.GET_SYSTEM_CONFIGURATION: Action.READ_SYSTEM_CONFIG,
    ToolName.CREATE_ASSESSMENT_DRAFT: Action.CREATE_ASSESSMENT_DRAFT,
    ToolName.CREATE_REMEDIATION_DRAFT: Action.CREATE_REMEDIATION_DRAFT,
}


@dataclass(frozen=True)
class Principal:
    principal_id: str
    tenant_id: str
    role: Role
    authorized_case_ids: frozenset[str] = field(default_factory=frozenset)

    @property
    def is_human(self) -> bool:
        return self.role is not Role.AGENT_SERVICE


@dataclass(frozen=True)
class RequestContext:
    """Trusted scope for one request. Constructed only by the app/auth layer."""

    principal: Principal
    case_id: str | None
    request_id: str
    trace_id: str | None = None


@dataclass(frozen=True)
class AuthorizationDecision:
    allowed: bool
    reason: str


class AuthorizationError(PermissionError):
    def __init__(self, decision: AuthorizationDecision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


def authorize(
    principal: Principal, action: Action, *, tenant_id: str, case_id: str | None
) -> AuthorizationDecision:
    permissions = ROLE_PERMISSIONS.get(principal.role)
    if permissions is None:
        return AuthorizationDecision(False, "unknown role")
    if principal.tenant_id != tenant_id:
        return AuthorizationDecision(False, "tenant mismatch")
    if action not in TENANT_SCOPED_ACTIONS:
        if case_id is None:
            return AuthorizationDecision(False, "case-scoped action requires a case")
        if case_id not in principal.authorized_case_ids:
            return AuthorizationDecision(False, "case not authorized for principal")
    if action not in permissions:
        return AuthorizationDecision(False, f"role {principal.role} lacks {action}")
    return AuthorizationDecision(True, "allowed")


def require(principal: Principal, action: Action, *, tenant_id: str, case_id: str | None) -> None:
    decision = authorize(principal, action, tenant_id=tenant_id, case_id=case_id)
    if not decision.allowed:
        raise AuthorizationError(decision)


@dataclass(frozen=True)
class ScopedToolCall:
    """A tool call whose scope is bound from trusted context, never from model arguments."""

    tool_name: ToolName
    tenant_id: str
    case_id: str | None
    principal_id: str
    arguments: ToolCallArgs


def bind_tool_call(
    context: RequestContext,
    tool_name: ToolName,
    raw_arguments: dict[str, Any],
    args_model: type[ToolCallArgs],
) -> ScopedToolCall:
    """Validate model-generated arguments and bind trusted scope. Raises on any violation."""
    injected = set(raw_arguments) & RESERVED_SCOPE_FIELDS
    if injected:
        raise AuthorizationError(
            AuthorizationDecision(False, f"scope fields in tool arguments: {sorted(injected)}")
        )
    principal = context.principal
    require(
        principal, TOOL_ACTIONS[tool_name], tenant_id=principal.tenant_id, case_id=context.case_id
    )
    try:
        arguments = args_model.model_validate(raw_arguments)
    except ValidationError as exc:
        raise AuthorizationError(
            AuthorizationDecision(False, f"invalid tool arguments: {exc.error_count()} error(s)")
        ) from exc
    return ScopedToolCall(
        tool_name=tool_name,
        tenant_id=principal.tenant_id,
        case_id=context.case_id,
        principal_id=principal.principal_id,
        arguments=arguments,
    )

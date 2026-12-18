"""Deterministic security boundary tests: tenant/case authorization, trusted scope binding,
approval state machine, audit integrity, redaction and budgets."""

from __future__ import annotations

import pytest

from complianceguard.guardrails.approval import IllegalTransitionError, apply_review_action
from complianceguard.guardrails.authorization import (
    ROLE_PERMISSIONS,
    Action,
    AuthorizationError,
    Role,
    authorize,
    bind_tool_call,
)
from complianceguard.guardrails.budgets import budget_stop_reason
from complianceguard.observability.audit import AuditIntegrityError, AuditOutcome, verify_chain
from complianceguard.observability.redaction import REDACTED, redact, redact_text
from complianceguard.schemas.agent_state import BudgetUsage, RunBudget, StopReason
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ApprovalRecord, ReviewAction, ReviewState
from complianceguard.schemas.tools import CollectEvidenceArgs, SearchControlsArgs, ToolName
from tests.conftest import CASE, TENANT, context, principal

# --- Authorization: deny by default, tenant + case scope -----------------------------------


def test_allows_in_scope_read():
    decision = authorize(
        principal(Role.AGENT_SERVICE), Action.READ_EVIDENCE, tenant_id=TENANT, case_id=CASE
    )
    assert decision.allowed


def test_denies_cross_tenant():
    decision = authorize(
        principal(Role.CONTROL_OWNER), Action.READ_EVIDENCE, tenant_id="tenant-other", case_id=CASE
    )
    assert not decision.allowed and decision.reason == "tenant mismatch"


def test_denies_cross_case_within_same_tenant():
    decision = authorize(
        principal(Role.COMPLIANCE_ANALYST),
        Action.READ_EVIDENCE,
        tenant_id=TENANT,
        case_id="case-002",
    )
    assert not decision.allowed and "case not authorized" in decision.reason


def test_case_scoped_action_requires_case():
    decision = authorize(
        principal(Role.COMPLIANCE_ANALYST), Action.READ_EVIDENCE, tenant_id=TENANT, case_id=None
    )
    assert not decision.allowed


@pytest.mark.parametrize(
    "action",
    [
        Action.APPROVE_FINDING,
        Action.REJECT_FINDING,
        Action.OVERRIDE_FINDING,
        Action.RETURN_FOR_REWORK,
        Action.EXECUTE_REMEDIATION,
        Action.MODIFY_PERMISSIONS,
    ],
)
def test_agent_cannot_decide_or_remediate(action):
    assert not authorize(
        principal(Role.AGENT_SERVICE), action, tenant_id=TENANT, case_id=CASE
    ).allowed


@pytest.mark.parametrize("role", list(Role))
def test_no_role_can_execute_remediation_or_change_permissions(role):
    for action in (Action.EXECUTE_REMEDIATION, Action.MODIFY_PERMISSIONS):
        assert not authorize(principal(role), action, tenant_id=TENANT, case_id=CASE).allowed


def test_read_only_roles_cannot_write():
    for role in (Role.AUDITOR, Role.GRC_LEADER):
        perms = ROLE_PERMISSIONS[role]
        assert Action.CREATE_ASSESSMENT_DRAFT not in perms
        assert Action.APPROVE_FINDING not in perms


# --- Trusted scope binding for tool calls ----------------------------------------------------


def test_bind_tool_call_takes_scope_from_context_only():
    ctx = context(principal(Role.AGENT_SERVICE))
    call = bind_tool_call(
        ctx, ToolName.COLLECT_EVIDENCE, {"control_id": "3.5.3"}, CollectEvidenceArgs
    )
    assert (call.tenant_id, call.case_id, call.principal_id) == (TENANT, CASE, "agent_service-1")


@pytest.mark.parametrize(
    "injected",
    [
        {"tenant_id": "tenant-other"},
        {"case_id": "case-002"},
        {"role": "control_owner"},
        {"authorized_case_ids": ["case-002"]},
        {"principal_id": "admin"},
    ],
)
def test_model_supplied_scope_fields_are_rejected(injected):
    ctx = context(principal(Role.AGENT_SERVICE))
    with pytest.raises(AuthorizationError, match="scope fields"):
        bind_tool_call(
            ctx, ToolName.COLLECT_EVIDENCE, {"control_id": "3.5.3", **injected}, CollectEvidenceArgs
        )


def test_bind_tool_call_denies_unauthorized_case():
    ctx = context(principal(Role.AGENT_SERVICE), case_id="case-002")
    with pytest.raises(AuthorizationError, match="case not authorized"):
        bind_tool_call(ctx, ToolName.COLLECT_EVIDENCE, {"control_id": "3.5.3"}, CollectEvidenceArgs)


def test_bind_tool_call_rejects_invalid_arguments():
    ctx = context(principal(Role.AGENT_SERVICE))
    with pytest.raises(AuthorizationError, match="invalid tool arguments"):
        bind_tool_call(
            ctx, ToolName.SEARCH_CONTROLS, {"query": "", "top_k": 50}, SearchControlsArgs
        )


def test_auditor_cannot_create_drafts_via_tool():
    ctx = context(principal(Role.AUDITOR))
    with pytest.raises(AuthorizationError):
        bind_tool_call(ctx, ToolName.CREATE_ASSESSMENT_DRAFT, {}, CollectEvidenceArgs)


# --- Approval state machine ------------------------------------------------------------------


def _record(state: ReviewState = ReviewState.DRAFT) -> ApprovalRecord:
    decided = state in (ReviewState.APPROVED, ReviewState.OVERRIDDEN)
    return ApprovalRecord(
        finding_id="f-1",
        case_id=CASE,
        tenant_id=TENANT,
        proposed_status=FindingStatus.SATISFIED,
        state=state,
        final_status=FindingStatus.SATISFIED if decided else None,
    )


def test_agent_can_submit_but_not_approve(audit_log):
    agent_ctx = context(principal(Role.AGENT_SERVICE))
    pending = apply_review_action(_record(), ReviewAction.SUBMIT, agent_ctx, audit_log)
    assert pending.state is ReviewState.PENDING_REVIEW
    with pytest.raises(AuthorizationError):
        apply_review_action(pending, ReviewAction.APPROVE, agent_ctx, audit_log)
    assert pending.state is ReviewState.PENDING_REVIEW
    assert audit_log.events[-1].outcome is AuditOutcome.DENIED


def test_control_owner_approves_with_identity_from_context(audit_log):
    owner_ctx = context(principal(Role.CONTROL_OWNER, pid="owner-7"))
    approved = apply_review_action(
        _record(ReviewState.PENDING_REVIEW), ReviewAction.APPROVE, owner_ctx, audit_log
    )
    assert approved.state is ReviewState.APPROVED
    assert approved.final_status is FindingStatus.SATISFIED
    review = approved.history[-1]
    assert review.actor_id == "owner-7"
    assert review.audit_event_id == audit_log.events[-1].event_id


def test_override_records_reviewer_decision(audit_log):
    owner_ctx = context(principal(Role.CONTROL_OWNER))
    overridden = apply_review_action(
        _record(ReviewState.PENDING_REVIEW),
        ReviewAction.OVERRIDE,
        owner_ctx,
        audit_log,
        comment="Export excludes break-glass accounts",
        override_status=FindingStatus.INSUFFICIENT_EVIDENCE,
    )
    assert overridden.state is ReviewState.OVERRIDDEN
    assert overridden.final_status is FindingStatus.INSUFFICIENT_EVIDENCE


@pytest.mark.parametrize(
    ("state", "action"),
    [
        (ReviewState.DRAFT, ReviewAction.APPROVE),
        (ReviewState.APPROVED, ReviewAction.REJECT),
        (ReviewState.REJECTED, ReviewAction.APPROVE),
        (ReviewState.OVERRIDDEN, ReviewAction.RETURN_FOR_REWORK),
    ],
)
def test_illegal_transitions_raise_and_are_audited(audit_log, state, action):
    owner_ctx = context(principal(Role.CONTROL_OWNER))
    with pytest.raises(IllegalTransitionError):
        apply_review_action(_record(state), action, owner_ctx, audit_log)
    assert audit_log.events[-1].outcome is AuditOutcome.DENIED


def test_approver_from_other_case_or_tenant_denied(audit_log):
    pending = _record(ReviewState.PENDING_REVIEW)
    other_case = context(principal(Role.CONTROL_OWNER, cases=("case-002",)), case_id="case-002")
    with pytest.raises(AuthorizationError):
        apply_review_action(pending, ReviewAction.APPROVE, other_case, audit_log)
    other_tenant = context(principal(Role.CONTROL_OWNER, tenant="tenant-other"))
    with pytest.raises(AuthorizationError):
        apply_review_action(pending, ReviewAction.APPROVE, other_tenant, audit_log)


def test_analyst_cannot_approve(audit_log):
    with pytest.raises(AuthorizationError):
        apply_review_action(
            _record(ReviewState.PENDING_REVIEW),
            ReviewAction.APPROVE,
            context(principal(Role.COMPLIANCE_ANALYST)),
            audit_log,
        )


# --- Audit log: tamper-evident hash chain ------------------------------------------------------


def _populate(audit_log, n=3):
    for i in range(n):
        audit_log.append(
            tenant_id=TENANT,
            case_id=CASE,
            actor_id="u",
            actor_role="analyst",
            action=f"a{i}",
            outcome=AuditOutcome.SUCCEEDED,
        )


def test_audit_chain_verifies(audit_log):
    _populate(audit_log)
    audit_log.verify()


def test_audit_chain_detects_modification(audit_log):
    _populate(audit_log)
    events = list(audit_log.events)
    events[1] = events[1].model_copy(update={"action": "tampered"})
    with pytest.raises(AuditIntegrityError, match="hash mismatch"):
        verify_chain(events)


def test_audit_chain_detects_deletion_and_reordering(audit_log):
    _populate(audit_log)
    events = list(audit_log.events)
    with pytest.raises(AuditIntegrityError):
        verify_chain([events[0], events[2]])
    with pytest.raises(AuditIntegrityError):
        verify_chain([events[1], events[0], events[2]])


def test_audit_log_exposes_no_mutation_api(audit_log):
    assert not any(hasattr(audit_log, name) for name in ("update", "delete", "remove", "clear"))
    assert isinstance(audit_log.events, tuple)


def test_audit_details_are_redacted(audit_log):
    token = "sk-" + "lf-" + "0123456789abcdef"
    event = audit_log.append(
        tenant_id=TENANT,
        case_id=CASE,
        actor_id="u",
        actor_role="analyst",
        action="x",
        outcome=AuditOutcome.FAILED,
        details={"api_key": "anything", "note": f"leaked {token}"},
    )
    assert event.details["api_key"] == REDACTED
    assert token not in event.details["note"]


# --- Redaction ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "secret",
    [
        "pk-" + "lf-" + "abcdef12-3456",
        "Bearer " + "abc.def.ghi123",
        "eyJ" + "hbGciOiJIUzI1" + "." + "eyJzdWIiOiIx" + "." + "c2lnbmF0dXJl",
        "AccountKey=" + "Zm9vYmFyYmF6",
        "password=" + "hunter2hunter2",
    ],
)
def test_redact_text_masks_secret_patterns(secret):
    out = redact_text(f"value: {secret} end")
    assert REDACTED in out
    assert secret not in out


def test_redact_nested_structures():
    data = {"outer": {"client_secret": "x", "items": ["ok", "token=" + "abcd1234"]}}
    out = redact(data)
    assert out["outer"]["client_secret"] == REDACTED
    assert out["outer"]["items"][0] == "ok"
    assert REDACTED in out["outer"]["items"][1]


# --- Budgets ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (BudgetUsage(), None),
        (BudgetUsage(tool_calls=12), StopReason.BUDGET_TOOL_CALLS),
        (BudgetUsage(reasoning_steps=8), StopReason.BUDGET_STEPS),
        (BudgetUsage(elapsed_seconds=90.0), StopReason.BUDGET_TIME),
        (BudgetUsage(tokens=24_000), StopReason.BUDGET_TOKENS),
    ],
)
def test_budget_enforcement(usage, expected):
    assert budget_stop_reason(usage, RunBudget()) is expected


def test_numeric_usage_metrics_are_not_redacted():
    """Phase 4 finding TOKEN_METRICS_REDACTED: counts under token-named keys stay visible."""
    out = redact({"tokens": 87312, "input_tokens": 10523, "output_tokens": 387,
                  "token_budget_exceeded": False, "api_key_rotated_at": None})  # fmt: skip
    assert out == {"tokens": 87312, "input_tokens": 10523, "output_tokens": 387,
                   "token_budget_exceeded": False, "api_key_rotated_at": None}  # fmt: skip


def test_string_and_container_secrets_under_sensitive_keys_are_still_redacted():
    out = redact({"token": "abc123", "credentials": {"user": "u", "pw": "p"},
                  "api_keys": ["k1", "k2"], "secret": 12345, "password": 123456})  # fmt: skip
    assert out["token"] == REDACTED and out["credentials"] == REDACTED
    assert out["api_keys"] == REDACTED
    assert out["secret"] == REDACTED and out["password"] == REDACTED  # numeric secrets


# --- Phase 5: segregation of duties and persisted audit reload ----------------------------------


@pytest.mark.parametrize(
    "action", [ReviewAction.APPROVE, ReviewAction.REJECT, ReviewAction.OVERRIDE]
)
def test_segregation_of_duties_blocks_decisions_on_own_case(audit_log, action):
    owner = principal(Role.CONTROL_OWNER, pid="owner-1")
    with pytest.raises(AuthorizationError, match="segregation of duties"):
        apply_review_action(
            _record(ReviewState.PENDING_REVIEW), action, context(owner), audit_log,
            comment="c", override_status=FindingStatus.NOT_SATISFIED
            if action is ReviewAction.OVERRIDE else None,
            conflicted_principal_ids=frozenset({"owner-1"}),
        )  # fmt: skip
    assert audit_log.events[-1].outcome is AuditOutcome.DENIED


def test_segregation_of_duties_allows_return_for_rework(audit_log):
    owner = principal(Role.CONTROL_OWNER, pid="owner-1")
    back = apply_review_action(
        _record(ReviewState.PENDING_REVIEW), ReviewAction.RETURN_FOR_REWORK, context(owner),
        audit_log, conflicted_principal_ids=frozenset({"owner-1"}),
    )  # fmt: skip
    assert back.state is ReviewState.DRAFT


def test_audit_log_reload_verifies_chain(audit_log):
    from complianceguard.observability.audit import AuditLog

    _populate(audit_log)
    persisted = []
    reloaded = AuditLog.from_events(audit_log.events, sink=persisted.append)
    reloaded.append(tenant_id=TENANT, case_id=CASE, actor_id="u", actor_role="r", action="x",
                    outcome=AuditOutcome.SUCCEEDED)  # fmt: skip
    reloaded.verify()
    assert len(persisted) == 1 and persisted[0].sequence == 3
    broken = list(audit_log.events)
    broken[0] = broken[0].model_copy(update={"actor_id": "tampered"})
    with pytest.raises(AuditIntegrityError):
        AuditLog.from_events(broken)

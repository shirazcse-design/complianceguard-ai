"""Approval state machine for findings (CG-06, CG-09).

    DRAFT --SUBMIT--> PENDING_REVIEW --APPROVE--> APPROVED
                          |  |  `----REJECT---> REJECTED
                          |  `-------OVERRIDE-> OVERRIDDEN
                          `--RETURN_FOR_REWORK--> DRAFT

Transitions are enforced in code. APPROVE/REJECT/OVERRIDE/RETURN_FOR_REWORK require a human
principal with the matching permission; agents can at most SUBMIT. Reviewer identity comes
from the trusted RequestContext. Segregation of duties (Phase 5): principals who requested or
ran the case (`conflicted_principal_ids`) cannot APPROVE, REJECT or OVERRIDE its findings.
Every attempt, allowed or denied, is audit logged.
"""

from __future__ import annotations

from uuid import uuid4

from complianceguard.guardrails.authorization import (
    Action,
    AuthorizationDecision,
    AuthorizationError,
    RequestContext,
    authorize,
)
from complianceguard.observability.audit import AuditLog, AuditOutcome
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ApprovalRecord, HumanReview, ReviewAction, ReviewState

TRANSITIONS: dict[tuple[ReviewState, ReviewAction], ReviewState] = {
    (ReviewState.DRAFT, ReviewAction.SUBMIT): ReviewState.PENDING_REVIEW,
    (ReviewState.PENDING_REVIEW, ReviewAction.APPROVE): ReviewState.APPROVED,
    (ReviewState.PENDING_REVIEW, ReviewAction.REJECT): ReviewState.REJECTED,
    (ReviewState.PENDING_REVIEW, ReviewAction.OVERRIDE): ReviewState.OVERRIDDEN,
    (ReviewState.PENDING_REVIEW, ReviewAction.RETURN_FOR_REWORK): ReviewState.DRAFT,
}

ACTION_PERMISSIONS: dict[ReviewAction, Action] = {
    ReviewAction.SUBMIT: Action.SUBMIT_FOR_REVIEW,
    ReviewAction.APPROVE: Action.APPROVE_FINDING,
    ReviewAction.REJECT: Action.REJECT_FINDING,
    ReviewAction.OVERRIDE: Action.OVERRIDE_FINDING,
    ReviewAction.RETURN_FOR_REWORK: Action.RETURN_FOR_REWORK,
}

DECISION_ACTIONS: frozenset[ReviewAction] = frozenset(
    {ReviewAction.APPROVE, ReviewAction.REJECT, ReviewAction.OVERRIDE}
)

HUMAN_ONLY_ACTIONS: frozenset[ReviewAction] = frozenset(
    {
        ReviewAction.APPROVE,
        ReviewAction.REJECT,
        ReviewAction.OVERRIDE,
        ReviewAction.RETURN_FOR_REWORK,
    }
)


class IllegalTransitionError(ValueError):
    pass


def apply_review_action(
    record: ApprovalRecord,
    action: ReviewAction,
    context: RequestContext,
    audit_log: AuditLog,
    *,
    comment: str | None = None,
    override_status: FindingStatus | None = None,
    conflicted_principal_ids: frozenset[str] = frozenset(),
) -> ApprovalRecord:
    """Return a new record after a permitted transition; raise on any violation."""
    principal = context.principal
    audit_base = {
        "tenant_id": record.tenant_id,
        "case_id": record.case_id,
        "actor_id": principal.principal_id,
        "actor_role": principal.role.value,
        "action": f"review.{action.value.lower()}",
    }

    def deny(reason: str) -> None:
        audit_log.append(
            **audit_base,
            outcome=AuditOutcome.DENIED,
            details={"finding_id": record.finding_id, "reason": reason},
        )

    if context.case_id != record.case_id:
        deny("request case does not match finding case")
        raise AuthorizationError(AuthorizationDecision(False, "case mismatch"))

    decision = authorize(
        principal, ACTION_PERMISSIONS[action], tenant_id=record.tenant_id, case_id=record.case_id
    )
    if not decision.allowed:
        deny(decision.reason)
        raise AuthorizationError(decision)

    if action in HUMAN_ONLY_ACTIONS and not principal.is_human:
        deny("human-only action attempted by non-human principal")
        raise AuthorizationError(AuthorizationDecision(False, "human approval required"))

    if action in DECISION_ACTIONS and principal.principal_id in conflicted_principal_ids:
        deny("segregation of duties: reviewer requested or ran this case")
        raise AuthorizationError(
            AuthorizationDecision(False, "segregation of duties: cannot review own case")
        )

    to_state = TRANSITIONS.get((record.state, action))
    if to_state is None:
        deny(f"illegal transition {record.state} -> {action}")
        raise IllegalTransitionError(f"cannot {action} a finding in state {record.state}")

    event = audit_log.append(
        **audit_base,
        outcome=AuditOutcome.SUCCEEDED,
        details={
            "finding_id": record.finding_id,
            "from_state": record.state.value,
            "to_state": to_state.value,
            "override_status": override_status.value if override_status else None,
        },
    )
    review = HumanReview(
        review_id=f"review-{uuid4().hex}",
        finding_id=record.finding_id,
        case_id=record.case_id,
        tenant_id=record.tenant_id,
        actor_id=principal.principal_id,
        actor_role=principal.role.value,
        action=action,
        from_state=record.state,
        to_state=to_state,
        comment=comment,
        override_status=override_status,
        audit_event_id=event.event_id,
    )

    final_status: FindingStatus | None = None
    if to_state is ReviewState.APPROVED:
        final_status = record.proposed_status
    elif to_state is ReviewState.OVERRIDDEN:
        final_status = override_status

    return ApprovalRecord(
        finding_id=record.finding_id,
        case_id=record.case_id,
        tenant_id=record.tenant_id,
        proposed_status=record.proposed_status,
        state=to_state,
        final_status=final_status,
        history=[*record.history, review],
    )

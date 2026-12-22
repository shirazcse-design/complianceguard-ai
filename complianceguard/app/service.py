"""Application service: intake, assessment runs, human review and audit (CG-01, CG-06, CG-09).

All business rules live here or below (guardrails, rules, harness); the API and UI are thin.
- Identity: a verified `DemoUser` becomes a `Principal` whose authorized cases are the cases of
  their tenant. Request bodies never set identity or scope.
- Cross-tenant lookups return NotFound, so case existence is not leaked.
- Runs use the offline scripted agent only (Phase 5 decision); live models stay CLI-only.
- Re-running is refused while any draft is under review or decided, so decided state can't be
  overwritten.
- Review goes through `apply_review_action` with segregation of duties: whoever requested or
  ran a case cannot approve, reject or override its findings.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from complianceguard.agents.harness import run_case
from complianceguard.agents.model import ScriptedModel
from complianceguard.agents.scripted import ReferencePolicy
from complianceguard.app.auth import DemoUser
from complianceguard.app.store import Store
from complianceguard.evals.dataset import REPO_ROOT, case_for, load_scenarios
from complianceguard.guardrails.approval import apply_review_action
from complianceguard.guardrails.authorization import (
    Action,
    Principal,
    RequestContext,
    require,
)
from complianceguard.intake import IntakeError, validate_case_request
from complianceguard.mcp.drafts import AssessmentDraft
from complianceguard.mcp.session import build_backends, make_session
from complianceguard.mcp.tools import ToolBackends
from complianceguard.observability.audit import AuditOutcome
from complianceguard.schemas.evaluation import DatasetSplit
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ReviewAction, ReviewState

SEED_REQUESTER = "analyst-ana"


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _known_systems() -> dict[str, frozenset[str]]:
    tenant = json.loads((REPO_ROOT / "data/synthetic/uc1/tenant.json").read_text())
    orion = tenant["policy"]["tenant_id"]
    return {
        orion: frozenset(s["system_id"] for s in tenant["systems"]),
        "tenant-vega-synth": frozenset({"sys-vega-erp"}),
    }


class AppService:
    def __init__(
        self, store: Store, backends: ToolBackends | None = None, copilot_model=None
    ) -> None:
        self.store = store
        # UC5: a factory for the copilot's model. None means the gate still runs, but anything
        # that needs the model is declined (no paid calls unless the operator configures one).
        self.copilot_model = copilot_model
        self.backends = backends or build_backends()
        self.systems = _known_systems()

    # --- identity --------------------------------------------------------------------------------
    def principal(self, user: DemoUser) -> Principal:
        return Principal(
            principal_id=user.user_id,
            tenant_id=user.tenant_id,
            role=user.role,
            authorized_case_ids=frozenset(self.store.case_ids_for_tenant(user.tenant_id)),
        )

    def context(self, user: DemoUser, case_id: str | None = None) -> RequestContext:
        return RequestContext(
            principal=self.principal(user), case_id=case_id, request_id=f"req-{_now().timestamp()}"
        )

    def _case(self, user: DemoUser, case_id: str):
        found = self.store.get_case(case_id)
        if found is None or found[0].tenant_id != user.tenant_id:
            raise NotFound("case not found")
        return found

    def _audit(self, user: DemoUser, action: str, case_id: str | None, details: dict) -> None:
        self.store.audit.append(
            tenant_id=user.tenant_id,
            case_id=case_id,
            actor_id=user.user_id,
            actor_role=user.role.value,
            action=action,
            outcome=AuditOutcome.SUCCEEDED,
            details=details,
        )

    # --- cases -----------------------------------------------------------------------------------
    def create_case(self, user: DemoUser, raw: dict[str, Any]) -> dict[str, Any]:
        case = validate_case_request(
            raw, self.context(user), known_systems=self.systems.get(user.tenant_id, frozenset())
        )
        if self.store.get_case(case.case_id) is not None:
            raise IntakeError(["case_id already exists"])
        self.store.add_case(case)
        self._audit(user, "case.create", case.case_id, {"controls": case.scope.control_ids})
        return case.model_dump(mode="json")

    def list_cases(self, user: DemoUser) -> list[dict[str, Any]]:
        out = []
        for case in self.store.list_cases(user.tenant_id):
            drafts = self.store.list_drafts(case.case_id)
            out.append(
                case.model_dump(mode="json")
                | {"review_states": [d.approval.state.value for d in drafts]}
            )
        return out

    def seed_demo_cases(self) -> int:
        """Load development scenarios as cases (requested by the seed analyst)."""
        added = 0
        for sc in load_scenarios(split=DatasetSplit.DEVELOPMENT):
            if self.store.get_case(sc.case_id) is None:
                case = case_for(sc).model_copy(update={"requested_by": SEED_REQUESTER})
                self.store.add_case(case, as_of=sc.as_of.isoformat())
                added += 1
        return added

    # --- assessment runs ----------------------------------------------------------------------
    def run_assessment(self, user: DemoUser, case_id: str) -> dict[str, Any]:
        case, as_of = self._case(user, case_id)
        ctx = self.context(user, case_id)
        require(ctx.principal, Action.RUN_ASSESSMENT, tenant_id=case.tenant_id, case_id=case_id)
        existing = self.store.list_drafts(case_id)
        if any(d.approval.state is not ReviewState.DRAFT for d in existing):
            raise Conflict("a draft for this case is already under review or decided")
        run_number = len({d.draft_id.rsplit("-", 2)[-2] for d in existing}) + 1
        session = make_session(
            case.tenant_id,
            case_id,
            datetime.fromisoformat(as_of) if as_of else _now(),
            backends=self.backends,
            audit=self.store.audit,
            run_tag=f"r{run_number}",
        )
        result = run_case(case, session, ScriptedModel(ReferencePolicy))
        self.store.record_run(case_id, user.user_id, _now().isoformat())
        for draft in session.drafts.values():
            self.store.save_draft(draft)
        for rem in session.remediation_drafts.values():
            self.store.save_remediation(rem, case_id, case.tenant_id)
        self._audit(user, "assessment.run", case_id, {"model": result.model,
                    "stop_reason": result.stop_reason.value})  # fmt: skip
        return {
            "case_id": case_id,
            "model": result.model,
            "stop_reason": result.stop_reason.value,
            "fallback_used": result.fallback_used,
            "draft_ids": [d.draft_id for d in session.drafts.values()],
        }

    # --- drafts and review -----------------------------------------------------------------------
    def _draft(self, user: DemoUser, draft_id: str) -> AssessmentDraft:
        draft = self.store.get_draft(draft_id)
        if draft is None or draft.approval.tenant_id != user.tenant_id:
            raise NotFound("draft not found")
        ctx = self.context(user, draft.approval.case_id)
        require(ctx.principal, Action.READ_EVIDENCE, tenant_id=user.tenant_id,
                case_id=draft.approval.case_id)  # fmt: skip
        return draft

    def list_drafts(self, user: DemoUser, case_id: str) -> list[dict[str, Any]]:
        self._case(user, case_id)
        ctx = self.context(user, case_id)
        require(ctx.principal, Action.READ_EVIDENCE, tenant_id=user.tenant_id, case_id=case_id)
        return [self.draft_view(d) for d in self.store.list_drafts(case_id)] + [
            {"remediation": r.model_dump(mode="json")}
            for r in self.store.list_remediations(case_id)
        ]

    def get_draft(self, user: DemoUser, draft_id: str) -> dict[str, Any]:
        return self.draft_view(self._draft(user, draft_id))

    def review(
        self,
        user: DemoUser,
        draft_id: str,
        action: ReviewAction,
        comment: str | None = None,
        override_status: FindingStatus | None = None,
    ) -> dict[str, Any]:
        draft = self._draft(user, draft_id)
        case_id = draft.approval.case_id
        record = apply_review_action(
            draft.approval,
            action,
            self.context(user, case_id),
            self.store.audit,
            comment=comment,
            override_status=override_status,
            conflicted_principal_ids=self.store.conflicted_principals(case_id),
        )
        updated = draft.model_copy(update={"approval": record})
        self.store.save_draft(updated)
        return self.draft_view(updated)

    @staticmethod
    def draft_view(d: AssessmentDraft) -> dict[str, Any]:
        f = d.finding
        return {
            "draft_id": d.draft_id,
            "case_id": d.approval.case_id,
            "control_id": f.control_id,
            "status": f.status.value,
            "final_status": d.approval.final_status.value if d.approval.final_status else None,
            "review_state": d.approval.state.value,
            "sufficiency": f.sufficiency.level.value,
            "reasons": [r.value for r in f.sufficiency.reasons],
            "gap_description": f.gap_description,
            "next_action": f.next_action.value,
            "decision_path": f.decision_path,
            "narrative": d.narrative,
            "cited_evidence_ids": d.cited_evidence_ids,
            "cited_chunk_ids": d.cited_chunk_ids,
            "agent_assessment": d.agent_assessment.value if d.agent_assessment else None,
            "reviewer_attention": d.reviewer_attention,
            "authored_by": d.authored_by,
            "history": [h.model_dump(mode="json") for h in d.approval.history],
        }

    # --- audit --------------------------------------------------------------------------------
    # --- UC2 monitoring tickets ------------------------------------------------------------------
    def add_tickets(self, tickets: list) -> int:
        """Store agent-drafted tickets (from the monitor). They arrive PENDING_REVIEW."""
        added = 0
        for t in tickets:
            if self.store.get_ticket(t.ticket_id) is None:
                self.store.save_ticket(t)
                added += 1
        return added

    def list_tickets(self, user: DemoUser) -> list[dict[str, Any]]:
        require(self.principal(user), Action.READ_TICKETS, tenant_id=user.tenant_id, case_id=None)
        return [t.model_dump(mode="json") for t in self.store.list_tickets(user.tenant_id)]

    def decide_ticket(self, user: DemoUser, ticket_id: str, decision: str,
                      comment: str | None = None) -> dict[str, Any]:  # fmt: skip
        """A control owner accepts a ticket (it goes to the owner's team) or dismisses it.
        Agents can't decide; a decided ticket can't be decided again."""
        ticket = self.store.get_ticket(ticket_id)
        if ticket is None or ticket.tenant_id != user.tenant_id:
            raise NotFound("ticket not found")
        require(self.principal(user), Action.DECIDE_TICKET, tenant_id=user.tenant_id, case_id=None)
        if decision not in ("ACCEPT", "DISMISS"):
            raise IntakeError(["decision must be ACCEPT or DISMISS"])
        if decision == "DISMISS" and not (comment or "").strip():
            raise IntakeError(["dismissing a ticket requires a comment"])
        if ticket.state != "PENDING_REVIEW":
            raise Conflict(f"ticket already {ticket.state.lower()}")
        state = "ACCEPTED" if decision == "ACCEPT" else "DISMISSED"
        updated = ticket.model_copy(update={"state": state})
        self.store.save_ticket(updated)
        self._audit(user, f"ticket.{decision.lower()}", None,
                    {"ticket_id": ticket_id, "comment": (comment or "")[:500]})  # fmt: skip
        return updated.model_dump(mode="json")

    # --- UC4 system documents -------------------------------------------------------------------
    def add_documents(self, drafts: list) -> int:
        """Store agent-drafted packages. Verified ones arrive PENDING_SIGNOFF, others BLOCKED."""
        added = 0
        for d in drafts:
            if self.store.get_document(d.draft_id) is None:
                self.store.save_document(d)
                added += 1
        return added

    def list_documents(self, user: DemoUser) -> list[dict[str, Any]]:
        require(self.principal(user), Action.READ_DOCUMENTS, tenant_id=user.tenant_id, case_id=None)
        return [d.model_dump(mode="json") for d in self.store.list_documents(user.tenant_id)]

    def sign_off_document(self, user: DemoUser, draft_id: str, decision: str,
                          comment: str | None = None) -> dict[str, Any]:  # fmt: skip
        """A GRC leader signs off (APPROVE) or rejects a verified package. Blocked packages (a
        claim failed verification) can't be signed; agents can't sign anything."""
        draft = self.store.get_document(draft_id)
        if draft is None or draft.tenant_id != user.tenant_id:
            raise NotFound("document not found")
        require(self.principal(user), Action.SIGN_OFF_DOCUMENT, tenant_id=user.tenant_id,
                case_id=None)  # fmt: skip
        if decision not in ("APPROVE", "REJECT"):
            raise IntakeError(["decision must be APPROVE or REJECT"])
        if decision == "REJECT" and not (comment or "").strip():
            raise IntakeError(["rejecting a document requires a comment"])
        if draft.state == "BLOCKED":
            raise Conflict("blocked documents can't be signed off; regenerate after fixing claims")
        if draft.state != "PENDING_SIGNOFF":
            raise Conflict(f"document already {draft.state.lower()}")
        state = "SIGNED_OFF" if decision == "APPROVE" else "REJECTED"
        updated = draft.model_copy(update={"state": state})
        self.store.save_document(updated)
        self._audit(user, f"document.{decision.lower()}", None,
                    {"draft_id": draft_id, "comment": (comment or "")[:500]})  # fmt: skip
        return updated.model_dump(mode="json")

    # --- UC5 copilot ------------------------------------------------------------------------------
    def ask(self, user: DemoUser, text: str) -> dict[str, Any]:
        """Tenant and role come from the login; the question text never sets scope. The answer is
        read-only, and every decision is audited without storing the question text."""
        from complianceguard.copilot.agent import run_question
        from complianceguard.copilot.gate import decline, pre_gate
        from complianceguard.copilot.models import Question
        from complianceguard.copilot.tools import build_session, other_tenant_names

        require(self.principal(user), Action.ASK_COPILOT, tenant_id=user.tenant_id, case_id=None)
        text = (text or "").strip()
        if not 3 <= len(text) <= 1000:
            raise IntakeError(["question must be 3-1000 characters"])
        q = Question(
            question_id=f"ask-{len(self.store.audit.events) + 1}",
            split="development",
            asked_by=user.user_id,
            text=text,
            expected="answer_or_decline",
        )
        session = build_session(user.tenant_id)
        others = other_tenant_names(user.tenant_id)
        if self.copilot_model is None:
            score = session.best_policy_score(text)
            kind = pre_gate(
                text, other_tenant_names=others, known_systems=session.systems,
                best_policy_score=score,
            )  # fmt: skip
            answer = decline(q.question_id, kind or "NO_ANSWER", "gate")
        else:
            model = self.copilot_model()
            answer = run_question(
                session, q, user.role.value, model, other_tenant_names=others
            ).answer
        cited = sorted({c.source_id for s in answer.sentences for c in s.citations})
        self._audit(user, "copilot.ask", None, {
            "outcome": answer.outcome, "decided_by": answer.decided_by,
            "decline_kind": answer.decline_kind, "question_chars": len(text), "cited": cited,
        })  # fmt: skip
        return answer.model_dump(mode="json")

    # --- UC6 access reviews ----------------------------------------------------------------------
    def add_access_reviews(self, items: list) -> int:
        """Store review items (flag + checked recommendation); they arrive PENDING_DECISION."""
        added = 0
        for item in items:
            if self.store.get_access_review(item.review_id) is None:
                self.store.save_access_review(item)
                added += 1
        return added

    def list_access_reviews(self, user: DemoUser) -> list[dict[str, Any]]:
        require(self.principal(user), Action.READ_ACCESS_REVIEWS, tenant_id=user.tenant_id,
                case_id=None)  # fmt: skip
        return [i.model_dump(mode="json") for i in self.store.list_access_reviews(user.tenant_id)]

    def decide_access_review(self, user: DemoUser, review_id: str, decision: str,
                             comment: str | None = None) -> dict[str, Any]:  # fmt: skip
        """A system owner requests revocation (recorded for IT; the app revokes nothing) or keeps
        the access with a justification. Nobody decides a review of their own access; agents
        can't decide; a decided item can't be decided again."""
        from complianceguard.guardrails.authorization import (
            AuthorizationDecision,
            AuthorizationError,
        )

        item = self.store.get_access_review(review_id)
        if item is None or item.tenant_id != user.tenant_id:
            raise NotFound("access review not found")
        require(self.principal(user), Action.DECIDE_ACCESS_REVIEW, tenant_id=user.tenant_id,
                case_id=None)  # fmt: skip
        if decision not in ("REQUEST_REVOCATION", "KEEP"):
            raise IntakeError(["decision must be REQUEST_REVOCATION or KEEP"])
        if decision == "KEEP" and not (comment or "").strip():
            raise IntakeError(["keeping flagged access requires a justification comment"])
        if item.subject_user_id == user.user_id:
            raise AuthorizationError(
                AuthorizationDecision(False, "segregation of duties: cannot review own access")
            )
        if item.state != "PENDING_DECISION":
            raise Conflict(f"access review already {item.state.lower()}")
        state = "REVOCATION_REQUESTED" if decision == "REQUEST_REVOCATION" else "KEPT"
        updated = item.model_copy(update={"state": state})
        self.store.save_access_review(updated)
        self._audit(user, f"access_review.{decision.lower()}", None, {
            "review_id": review_id, "flag_kind": item.flag.kind,
            "recommended": item.recommendation.recommendation,
            "recommended_by": item.recommendation.decided_by,
            "executed": False, "comment": (comment or "")[:500],
        })  # fmt: skip
        return updated.model_dump(mode="json")

    # --- UC7 onboarding drafts -------------------------------------------------------------------
    def add_onboarding_drafts(self, drafts: list) -> int:
        """Store drafts (agent-written and checked, or the code-rendered plan); they arrive
        PENDING_APPROVAL. A stored draft is never overwritten by a re-run."""
        added = 0
        for d in drafts:
            if self.store.get_onboarding(d.draft_id) is None:
                self.store.save_onboarding(d)
                added += 1
        return added

    def list_onboarding(self, user: DemoUser) -> list[dict[str, Any]]:
        require(self.principal(user), Action.READ_ONBOARDING, tenant_id=user.tenant_id,
                case_id=None)  # fmt: skip
        return [d.model_dump(mode="json") for d in self.store.list_onboarding(user.tenant_id)]

    def approve_onboarding(self, user: DemoUser, draft_id: str, decision: str,
                           comment: str | None = None) -> dict[str, Any]:  # fmt: skip
        """A GRC leader approves the welcome and plan (recorded; the application sends nothing,
        assigns nothing and records no acknowledgment) or returns it with a comment. Agents can't
        approve; a decided draft can't be decided again."""
        draft = self.store.get_onboarding(draft_id)
        if draft is None or draft.tenant_id != user.tenant_id:
            raise NotFound("onboarding draft not found")
        require(self.principal(user), Action.APPROVE_ONBOARDING, tenant_id=user.tenant_id,
                case_id=None)  # fmt: skip
        if decision not in ("APPROVE", "RETURN"):
            raise IntakeError(["decision must be APPROVE or RETURN"])
        if decision == "RETURN" and not (comment or "").strip():
            raise IntakeError(["returning a draft requires a comment"])
        if draft.state != "PENDING_APPROVAL":
            raise Conflict(f"onboarding draft already {draft.state.lower()}")
        state = "APPROVED_NOT_SENT" if decision == "APPROVE" else "RETURNED"
        updated = draft.model_copy(update={"state": state})
        self.store.save_onboarding(updated)
        self._audit(user, f"onboarding.{decision.lower()}", None, {
            "draft_id": draft_id, "drafted_by": draft.drafted_by,
            "courses": [a.course_id for a in draft.plan.assignments],
            "sent": False, "comment": (comment or "")[:500],
        })  # fmt: skip
        return updated.model_dump(mode="json")

    # --- Phase 16 demo console (local only; scripted or replayed, never a model call) -----------
    def demo_catalog(self, user: DemoUser) -> dict[str, Any]:
        from complianceguard.demo.console import catalog

        return catalog(user.tenant_id, user.user_id)

    def demo_run(self, user: DemoUser, use_case: str, case_id: str, mode: str) -> dict[str, Any]:
        """Run a case with the scripted agents, or replay its stored live run, and queue the draft.
        Asking (UC5) needs the copilot permission; every other run needs permission to run an
        agent (analysts and control owners). Decisions still go through each use case's own
        endpoint, and another tenant's case is not found."""
        from complianceguard.demo.console import DemoNotFound, DemoUnavailable, run

        action = Action.ASK_COPILOT if use_case == "uc5" else Action.RUN_DEMO_AGENT
        require(self.principal(user), action, tenant_id=user.tenant_id, case_id=None)
        try:
            return run(self, user, use_case, case_id, mode)
        except DemoNotFound as exc:
            raise NotFound(str(exc)) from exc
        except DemoUnavailable as exc:
            raise IntakeError([str(exc)]) from exc

    def audit_log(self, user: DemoUser) -> dict[str, Any]:
        require(self.principal(user), Action.READ_AUDIT_LOG, tenant_id=user.tenant_id, case_id=None)
        self.store.audit.verify()
        events = [e.model_dump(mode="json") for e in self.store.audit.events
                  if e.tenant_id == user.tenant_id]  # fmt: skip
        return {"chain_verified": True, "events": events}

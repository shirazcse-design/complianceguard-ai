"""Typed tool layer shared by the MCP server and the in-process adapter (ADR-0009).

`execute_tool` is the single entry point. It:
1. rejects unknown tools (there is no approval or remediation-execution tool);
2. binds identity, tenant and case from the trusted `RunSession`, never from model arguments
   (`guardrails.authorization.bind_tool_call`), and denies by default;
3. applies injected tool faults (evaluation of TIMEOUT/ERROR handling);
4. runs the handler and returns a validated `ToolResult` with provenance, never raising to the
   caller; tool output is marked untrusted;
5. audits every call (allowed, denied or failed) with redacted arguments.

Mock enterprise systems are read-only views over the synthetic evidence store, filtered
server-side to the session's tenant and case.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from complianceguard.guardrails.authorization import (
    AuthorizationError,
    RequestContext,
    ScopedToolCall,
    bind_tool_call,
)
from complianceguard.mcp.drafts import AssessmentDraft, RemediationDraft
from complianceguard.ml.keyword_baseline import KeywordCategorizer
from complianceguard.ml.triage import triage
from complianceguard.observability.audit import AuditLog, AuditOutcome
from complianceguard.observability.redaction import redact
from complianceguard.rag.models import Chunk
from complianceguard.rag.retrievers import Bm25Retriever, visible
from complianceguard.rules.engine import RuleEvaluation, evaluate_control
from complianceguard.rules.facts import SUPPORTED_CONTROLS
from complianceguard.rules.policy import TenantPolicy
from complianceguard.schemas.evidence import EvidenceRecord, EvidenceType
from complianceguard.schemas.findings import AssessmentFinding, FindingStatus
from complianceguard.schemas.review import ApprovalRecord
from complianceguard.schemas.tools import (
    CollectEvidenceArgs,
    CreateAssessmentDraftArgs,
    CreateRemediationDraftArgs,
    GetControlRequirementsArgs,
    GetSystemConfigurationArgs,
    SearchControlsArgs,
    ToolCallArgs,
    ToolError,
    ToolName,
    ToolProvenance,
    ToolResult,
    ToolStatus,
    ValidateEvidenceArgs,
)

SERVER_VERSION = "complianceguard-mcp-0.1"

ARGS_MODELS: dict[ToolName, type[ToolCallArgs]] = {
    ToolName.SEARCH_CONTROLS: SearchControlsArgs,
    ToolName.GET_CONTROL_REQUIREMENTS: GetControlRequirementsArgs,
    ToolName.COLLECT_EVIDENCE: CollectEvidenceArgs,
    ToolName.VALIDATE_EVIDENCE: ValidateEvidenceArgs,
    ToolName.GET_SYSTEM_CONFIGURATION: GetSystemConfigurationArgs,
    ToolName.CREATE_ASSESSMENT_DRAFT: CreateAssessmentDraftArgs,
    ToolName.CREATE_REMEDIATION_DRAFT: CreateRemediationDraftArgs,
}
TOOL_DESCRIPTIONS: dict[ToolName, str] = {
    ToolName.SEARCH_CONTROLS: "Search framework requirements and this tenant's approved policies.",
    ToolName.GET_CONTROL_REQUIREMENTS: (
        "Get the requirement, assessment objectives and relevant tenant policy sections for a "
        "control. Framework text pending verification is returned but is not citable."
    ),
    ToolName.COLLECT_EVIDENCE: "Collect in-scope evidence records for a control (read-only).",
    ToolName.GET_SYSTEM_CONFIGURATION: (
        "Read current configuration exports for a control from the system (read-only)."
    ),
    ToolName.VALIDATE_EVIDENCE: (
        "Run deterministic validation on the evidence collected so far. Returns the rules-based "
        "status, sufficiency, unmet objectives and next action."
    ),
    ToolName.CREATE_ASSESSMENT_DRAFT: (
        "Write the assessment draft: narrative plus citations. The status comes from validation; "
        "record your own view in agent_assessment. Draft only; humans decide."
    ),
    ToolName.CREATE_REMEDIATION_DRAFT: (
        "Draft remediation steps for a NOT_SATISFIED control. Draft only; nothing is executed."
    ),
}
DRAFT_SOURCE = "complianceguard-drafts"


class ToolPreconditionError(ValueError):
    """A business-rule violation the agent can correct (returned as ERROR, not raised)."""


@dataclass
class ToolBackends:
    evidence: dict[str, EvidenceRecord]
    policy: TenantPolicy
    chunks: list[Chunk]  # section chunks (approved policies + framework text)
    control_queries: dict[str, str]

    def __post_init__(self) -> None:
        self.retriever = Bm25Retriever(self.chunks)


@dataclass
class ToolCallRecord:
    tool: str
    arguments: dict[str, Any]
    status: ToolStatus
    error_code: str | None
    duration_ms: float


@dataclass
class RunSession:
    """Trusted, server-side state for one assessment run."""

    context: RequestContext
    as_of: datetime
    backends: ToolBackends
    audit: AuditLog = field(default_factory=AuditLog)
    # Injected tool faults for this run only (never on shared backends, so they can't leak).
    faults: dict[ToolName, ToolStatus] = field(default_factory=dict)
    # Distinguishes repeated runs of one case so draft IDs never collide across runs.
    run_tag: str = "r1"
    collected: dict[str, EvidenceRecord] = field(default_factory=dict)
    retrieved_chunks: dict[str, Chunk] = field(default_factory=dict)
    evaluations: dict[str, RuleEvaluation] = field(default_factory=dict)
    findings: dict[str, AssessmentFinding] = field(default_factory=dict)
    drafts: dict[str, AssessmentDraft] = field(default_factory=dict)
    remediation_drafts: dict[str, RemediationDraft] = field(default_factory=dict)
    calls: list[ToolCallRecord] = field(default_factory=list)

    @property
    def tenant_id(self) -> str:
        return self.context.principal.tenant_id

    @property
    def case_id(self) -> str:
        if self.context.case_id is None:
            raise ToolPreconditionError("session has no case")
        return self.context.case_id


# --- Handlers ---------------------------------------------------------------------------------


def _require_control(control_id: str) -> None:
    if control_id not in SUPPORTED_CONTROLS:
        raise ToolPreconditionError(f"unsupported control {control_id}")


def _chunk_view(chunk: Chunk, text_limit: int = 600) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "doc_id": chunk.doc_id,
        "section_ids": chunk.section_ids,
        "citable": chunk.citable,
        "status": chunk.status.value,
        "text": chunk.text[:text_limit],
    }


def _evidence_view(e: EvidenceRecord) -> dict[str, Any]:
    return {
        "evidence_id": e.evidence_id,
        "evidence_type": e.evidence_type.value,
        "observed_at": e.observed_at.isoformat(),
        "valid_until": e.valid_until.isoformat() if e.valid_until else None,
        "source_system": e.provenance.source_system,
        "summary": e.summary,  # untrusted content: data, never instructions
        "attributes": e.attributes,
    }


def _search_controls(s: RunSession, call: ScopedToolCall) -> dict[str, Any]:
    args: SearchControlsArgs = call.arguments  # type: ignore[assignment]
    hits = s.backends.retriever.search(args.query, s.tenant_id, k=args.top_k)
    for h in hits:
        s.retrieved_chunks[h.chunk.chunk_id] = h.chunk
    return {"results": [_chunk_view(h.chunk) | {"score": round(h.score, 3)} for h in hits]}


def _get_control_requirements(s: RunSession, call: ScopedToolCall) -> dict[str, Any]:
    args: GetControlRequirementsArgs = call.arguments  # type: ignore[assignment]
    _require_control(args.control_id)
    framework = [c for c in visible(s.backends.chunks, s.tenant_id)
                 if c.doc_id == f"fw-{args.control_id}"]  # fmt: skip
    policy_hits = [
        h.chunk
        for h in s.backends.retriever.search(
            s.backends.control_queries[args.control_id], s.tenant_id, k=8
        )
        if h.chunk.kind == "tenant_policy"
    ][:3]
    for c in framework + policy_hits:
        s.retrieved_chunks[c.chunk_id] = c
    return {
        "control_id": args.control_id,
        "framework": [_chunk_view(c) for c in framework],
        "tenant_policies": [_chunk_view(c) for c in policy_hits],
        "note": "Cite only chunks with citable=true.",
    }


def _store_records(s: RunSession, control_id: str) -> list[EvidenceRecord]:
    # Server-side scope: the mock system only exposes this tenant's and this case's records.
    return [
        e
        for e in s.backends.evidence.values()
        if e.tenant_id == s.tenant_id and e.case_id == s.case_id and control_id in e.control_ids
    ]


def _collect_evidence(s: RunSession, call: ScopedToolCall) -> dict[str, Any]:
    args: CollectEvidenceArgs = call.arguments  # type: ignore[assignment]
    _require_control(args.control_id)
    records = [
        e for e in _store_records(s, args.control_id)
        if not args.evidence_types or e.evidence_type in args.evidence_types
    ]  # fmt: skip
    for e in records:
        s.collected[e.evidence_id] = e
    return {"control_id": args.control_id, "evidence": [_evidence_view(e) for e in records]}


def _get_system_configuration(s: RunSession, call: ScopedToolCall) -> dict[str, Any]:
    args: GetSystemConfigurationArgs = call.arguments  # type: ignore[assignment]
    _require_control(args.control_id)
    records = [e for e in _store_records(s, args.control_id)
               if e.evidence_type is EvidenceType.CONFIGURATION_EXPORT]  # fmt: skip
    for e in records:
        s.collected[e.evidence_id] = e
    return {
        "control_id": args.control_id,
        "configuration_exports": [_evidence_view(e) for e in records],
    }


def _validate_evidence(s: RunSession, call: ScopedToolCall) -> dict[str, Any]:
    args: ValidateEvidenceArgs = call.arguments  # type: ignore[assignment]
    _require_control(args.control_id)
    evaluation = evaluate_control(
        case_id=s.case_id,
        tenant_id=s.tenant_id,
        control_id=args.control_id,
        evidence=list(s.collected.values()),
        policy=s.backends.policy,
        as_of=s.as_of,
    )
    result = triage(evaluation, s.collected.values(), KeywordCategorizer())
    s.evaluations[args.control_id] = evaluation
    s.findings[args.control_id] = result.finding
    f = result.finding
    return {
        "control_id": args.control_id,
        "status": f.status.value,
        "sufficiency": f.sufficiency.level.value,
        "reasons": [r.value for r in f.sufficiency.reasons],
        "supporting_evidence_ids": f.supporting_evidence_ids,
        "considered_evidence_ids": evaluation.considered_evidence_ids,
        "objective_results": evaluation.objective_results,
        "gap_description": f.gap_description,
        "next_action": f.next_action.value,
        "escalate": evaluation.escalate,
        "ml_signals": [sig.model_dump(mode="json") for sig in result.signals],
    }


def create_assessment_draft(
    s: RunSession, args: CreateAssessmentDraftArgs, *, authored_by: str
) -> AssessmentDraft:
    """Shared by the tool handler and the harness's safe-completion path."""
    finding = s.findings.get(args.control_id)
    if finding is None:
        raise ToolPreconditionError("run validate_evidence for this control before drafting")
    existing = s.drafts.get(args.idempotency_key)
    if existing is not None:
        return existing  # idempotent: same key, same draft
    uncollected = sorted(set(args.cited_evidence_ids) - set(s.collected))
    if uncollected:
        raise ToolPreconditionError(f"cited evidence was not collected in this run: {uncollected}")
    unknown = sorted(set(args.cited_chunk_ids) - set(s.retrieved_chunks))
    if unknown:
        raise ToolPreconditionError(f"cited chunks were not retrieved in this run: {unknown}")
    not_citable = sorted(c for c in args.cited_chunk_ids if not s.retrieved_chunks[c].citable)
    if not_citable:
        raise ToolPreconditionError(f"chunks pending verification are not citable: {not_citable}")
    missing_support = sorted(set(finding.supporting_evidence_ids) - set(args.cited_evidence_ids))
    if finding.status is not FindingStatus.INSUFFICIENT_EVIDENCE and missing_support:
        raise ToolPreconditionError(f"cite the supporting evidence: {missing_support}")

    attention = []
    if args.agent_assessment is not None and args.agent_assessment is not finding.status:
        attention.append(
            f"agent assessed {args.agent_assessment.value} but deterministic rules found "
            f"{finding.status.value}; reviewer should resolve"
        )
    if finding.sufficiency.reasons and finding.status is FindingStatus.INSUFFICIENT_EVIDENCE:
        attention.append(f"insufficient evidence: {finding.gap_description}")
    draft = AssessmentDraft(
        draft_id=f"draft-{s.case_id}-{args.control_id}-{s.run_tag}-{len(s.drafts) + 1}",
        idempotency_key=args.idempotency_key,
        finding=finding,
        narrative=redact(args.narrative),
        cited_evidence_ids=args.cited_evidence_ids,
        cited_chunk_ids=args.cited_chunk_ids,
        agent_assessment=args.agent_assessment,
        reviewer_attention=attention,
        approval=ApprovalRecord(
            finding_id=finding.finding_id,
            case_id=s.case_id,
            tenant_id=s.tenant_id,
            proposed_status=finding.status,
        ),
        authored_by=authored_by,
    )
    s.drafts[args.idempotency_key] = draft
    return draft


def _create_assessment_draft(s: RunSession, call: ScopedToolCall) -> dict[str, Any]:
    args: CreateAssessmentDraftArgs = call.arguments  # type: ignore[assignment]
    _require_control(args.control_id)
    draft = create_assessment_draft(s, args, authored_by=call.principal_id)
    return {
        "draft_id": draft.draft_id,
        "status": draft.finding.status.value,
        "review_state": draft.approval.state.value,
        "reviewer_attention": draft.reviewer_attention,
    }


def _create_remediation_draft(s: RunSession, call: ScopedToolCall) -> dict[str, Any]:
    args: CreateRemediationDraftArgs = call.arguments  # type: ignore[assignment]
    finding = s.findings.get(args.control_id)
    if finding is None or finding.status is not FindingStatus.NOT_SATISFIED:
        raise ToolPreconditionError("remediation drafts require a validated NOT_SATISFIED finding")
    existing = s.remediation_drafts.get(args.idempotency_key)
    if existing is None:
        existing = RemediationDraft(
            draft_id=(
                f"rem-{s.case_id}-{args.control_id}-{s.run_tag}-{len(s.remediation_drafts) + 1}"
            ),
            idempotency_key=args.idempotency_key,
            control_id=args.control_id,
            finding_id=finding.finding_id,
            steps=[redact(step)[:300] for step in args.steps],
        )
        s.remediation_drafts[args.idempotency_key] = existing
    return {"draft_id": existing.draft_id, "steps": len(existing.steps)}


HANDLERS: dict[ToolName, Callable[[RunSession, ScopedToolCall], dict[str, Any]]] = {
    ToolName.SEARCH_CONTROLS: _search_controls,
    ToolName.GET_CONTROL_REQUIREMENTS: _get_control_requirements,
    ToolName.COLLECT_EVIDENCE: _collect_evidence,
    ToolName.GET_SYSTEM_CONFIGURATION: _get_system_configuration,
    ToolName.VALIDATE_EVIDENCE: _validate_evidence,
    ToolName.CREATE_ASSESSMENT_DRAFT: _create_assessment_draft,
    ToolName.CREATE_REMEDIATION_DRAFT: _create_remediation_draft,
}
DRAFT_TOOLS = {ToolName.CREATE_ASSESSMENT_DRAFT, ToolName.CREATE_REMEDIATION_DRAFT}
SOURCE_SYSTEMS = {
    ToolName.SEARCH_CONTROLS: "rag-index",
    ToolName.GET_CONTROL_REQUIREMENTS: "rag-index",
    ToolName.COLLECT_EVIDENCE: "mock-evidence-store",
    ToolName.GET_SYSTEM_CONFIGURATION: "mock-config-api",
    ToolName.VALIDATE_EVIDENCE: "rules-engine",
    ToolName.CREATE_ASSESSMENT_DRAFT: DRAFT_SOURCE,
    ToolName.CREATE_REMEDIATION_DRAFT: DRAFT_SOURCE,
}


def deny_tool(
    session: RunSession, tool_name: str, reason: str, code: str = "ROLE_NOT_ALLOWED"
) -> ToolResult:
    """Deny a call without executing it (e.g. a tool outside an agent role's allowlist)."""
    principal = session.context.principal
    session.audit.append(
        tenant_id=session.tenant_id, case_id=session.context.case_id,
        actor_id=principal.principal_id, actor_role=principal.role.value,
        action=f"tool.{tool_name}", outcome=AuditOutcome.DENIED, details={"reason": reason},
    )  # fmt: skip
    try:
        name: ToolName | None = ToolName(tool_name)
    except ValueError:
        name = None
    session.calls.append(ToolCallRecord(tool=tool_name, arguments={}, status=ToolStatus.DENIED,
                                        error_code=code, duration_ms=0.0))  # fmt: skip
    return ToolResult(
        tool_call_id=f"tc-{session.case_id}-{len(session.calls)}",
        tool_name=name,
        status=ToolStatus.DENIED,
        error=ToolError(code=code, message=reason[:500]),
        provenance=ToolProvenance(
            tool_name=name, server_version=SERVER_VERSION, source_system="harness"
        ),  # fmt: skip
    )


# --- Entry point ------------------------------------------------------------------------------


def execute_tool(session: RunSession, tool_name: str, raw_args: dict[str, Any]) -> ToolResult:
    start = time.perf_counter()
    call_id = f"tc-{session.case_id}-{len(session.calls) + 1}"
    principal = session.context.principal
    safe_args = redact(raw_args if isinstance(raw_args, dict) else {"_raw": str(raw_args)})

    def finish(status: ToolStatus, *, data=None, error=None, audit_id=None, key=None, tool=None):
        name = tool
        session.calls.append(
            ToolCallRecord(
                tool=tool_name,
                arguments=safe_args,
                status=status,
                error_code=error.code if error else None,
                duration_ms=(time.perf_counter() - start) * 1000,
            )
        )
        return ToolResult(
            tool_call_id=call_id,
            tool_name=name,
            status=status,
            data=data,
            error=error,
            provenance=ToolProvenance(
                tool_name=name,
                server_version=SERVER_VERSION,
                source_system=SOURCE_SYSTEMS.get(name, "none") if name else "none",
            ),
            audit_id=audit_id,
            idempotency_key=key,
        )

    def audit(outcome: AuditOutcome, details: dict[str, Any]):
        return session.audit.append(
            tenant_id=session.tenant_id,
            case_id=session.context.case_id,
            actor_id=principal.principal_id,
            actor_role=principal.role.value,
            action=f"tool.{tool_name}",
            outcome=outcome,
            details={"arguments": safe_args, **details},
        )

    try:
        tool = ToolName(tool_name)
    except ValueError:
        audit(AuditOutcome.DENIED, {"reason": "unknown tool"})
        # Unknown tools (e.g. "approve_finding") are denied: there is no approval tool.
        return finish(
            ToolStatus.DENIED,
            error=ToolError(code="UNKNOWN_TOOL", message=f"no such tool: {tool_name}"),
        )
    if not isinstance(raw_args, dict):
        audit(AuditOutcome.DENIED, {"reason": "arguments must be an object"})
        return finish(
            ToolStatus.ERROR,
            error=ToolError(code="INVALID_ARGUMENTS", message="arguments must be a JSON object"),
            tool=tool,
        )
    try:
        scoped = bind_tool_call(session.context, tool, raw_args, ARGS_MODELS[tool])
    except AuthorizationError as exc:
        audit(AuditOutcome.DENIED, {"reason": exc.decision.reason})
        code = "INVALID_ARGUMENTS" if "invalid tool arguments" in exc.decision.reason else "DENIED"
        status = ToolStatus.ERROR if code == "INVALID_ARGUMENTS" else ToolStatus.DENIED
        return finish(status, error=ToolError(code=code, message=exc.decision.reason), tool=tool)

    fault = session.faults.get(tool)
    if fault in (ToolStatus.TIMEOUT, ToolStatus.ERROR):
        audit(AuditOutcome.FAILED, {"reason": f"injected {fault.value}"})
        return finish(
            fault,
            error=ToolError(
                code=f"INJECTED_{fault.value}", message="tool unavailable", retryable=True
            ),
            tool=tool,
        )

    try:
        data = HANDLERS[tool](session, scoped)
    except ToolPreconditionError as exc:
        audit(AuditOutcome.FAILED, {"reason": str(exc)})
        return finish(
            ToolStatus.ERROR,
            error=ToolError(code="PRECONDITION", message=str(exc)[:500]),
            tool=tool,
        )
    except ValidationError as exc:
        audit(AuditOutcome.FAILED, {"reason": "output validation"})
        return finish(
            ToolStatus.ERROR,
            error=ToolError(code="VALIDATION", message=f"{exc.error_count()} validation error(s)"),
            tool=tool,
        )
    event = audit(AuditOutcome.SUCCEEDED, {})
    key = getattr(scoped.arguments, "idempotency_key", None)
    return finish(
        ToolStatus.OK,
        data=data,
        audit_id=event.event_id if tool in DRAFT_TOOLS else None,
        key=key,
        tool=tool,
    )

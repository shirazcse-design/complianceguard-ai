"""Deterministic rules engine for UC1 evidence sufficiency and proposed findings (CG-02).

Precedence (first match wins):
1. Scope: drop evidence from another tenant or case, or observed after `as_of`.
2. Current, parseable configuration exports -> SUFFICIENT, then SATISFIED / NOT_SATISFIED.
   If exports disagree on the outcome -> CONFLICTING. If facts parse but are implausible
   (e.g. zero privileged accounts) -> INSUFFICIENT and escalate.
3. Current exports that fail fact validation -> INSUFFICIENT (incomplete coverage).
4. Any stale evidence -> STALE (a stale artifact cannot prove current state).
5. Current non-authoritative evidence only -> INSUFFICIENT:
   screenshot = unverifiable source; policy document or log sample = incomplete coverage;
   ticket or attestation = unstructured text, which is escalated for semantic assessment.
6. No evidence -> INSUFFICIENT (missing).

Evidence `summary` text is never read by the rules, so instructions embedded in evidence
cannot influence the outcome. Missing evidence never yields NOT_SATISFIED.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from pydantic import Field, ValidationError

from complianceguard.observability.tracing import NoopTracer, Tracer
from complianceguard.rules.facts import FACT_MODELS
from complianceguard.rules.policy import TenantPolicy
from complianceguard.schemas.cases import AssessmentCase
from complianceguard.schemas.common import StrictModel
from complianceguard.schemas.evidence import (
    EvidenceRecord,
    EvidenceSufficiency,
    EvidenceType,
    InsufficiencyReason,
    SufficiencyLevel,
)
from complianceguard.schemas.findings import (
    AssessmentFinding,
    AuthorType,
    Citation,
    FindingStatus,
    NextAction,
)

RULES_VERSION = "uc1-rules-v2"

AUTHORITATIVE_TYPES = frozenset({EvidenceType.CONFIGURATION_EXPORT})
UNSTRUCTURED_TYPES = frozenset({EvidenceType.TICKET, EvidenceType.ATTESTATION})
NON_AUTHORITATIVE_REASONS: dict[EvidenceType, InsufficiencyReason] = {
    EvidenceType.SCREENSHOT: InsufficiencyReason.UNVERIFIABLE_SOURCE,
    EvidenceType.POLICY_DOCUMENT: InsufficiencyReason.INCOMPLETE_COVERAGE,
    EvidenceType.LOG_SAMPLE: InsufficiencyReason.INCOMPLETE_COVERAGE,
    EvidenceType.TICKET: InsufficiencyReason.UNVERIFIABLE_SOURCE,
    EvidenceType.ATTESTATION: InsufficiencyReason.UNVERIFIABLE_SOURCE,
}
NEXT_ACTION_FOR_REASON: dict[InsufficiencyReason, NextAction] = {
    InsufficiencyReason.MISSING: NextAction.REQUEST_EVIDENCE,
    InsufficiencyReason.OUT_OF_SCOPE: NextAction.REQUEST_EVIDENCE,
    InsufficiencyReason.STALE: NextAction.RECOLLECT_CURRENT_EVIDENCE,
    InsufficiencyReason.CONFLICTING: NextAction.INVESTIGATE_CONFLICT,
    InsufficiencyReason.INCOMPLETE_COVERAGE: NextAction.REQUEST_EVIDENCE,
    InsufficiencyReason.UNVERIFIABLE_SOURCE: NextAction.REQUEST_EVIDENCE,
    InsufficiencyReason.TOOL_UNAVAILABLE: NextAction.REQUEST_EVIDENCE,
}


class RuleEvaluation(StrictModel):
    rules_version: str = RULES_VERSION
    case_id: str
    control_id: str
    finding: AssessmentFinding
    objective_results: dict[str, bool] = {}
    escalate: bool = False
    escalation_reason: str | None = None
    considered_evidence_ids: list[str] = []
    excluded_evidence: dict[str, str] = {}
    trace: list[str] = Field(default_factory=list)


def tool_unavailable_evaluation(
    *, case_id: str, tenant_id: str, control_id: str, as_of: datetime, tool: str
) -> RuleEvaluation:
    """Deterministic outcome when a required tool failed (Phase 9 finding
    FALLBACK_VALIDATION_CRASH): never assert compliance on a failed step. INSUFFICIENT_EVIDENCE
    with reason TOOL_UNAVAILABLE, escalated so a reviewer re-runs once the tool is back."""
    reason = f"{tool} unavailable during the run; evidence could not be validated"
    sufficiency = EvidenceSufficiency(
        control_id=control_id,
        level=SufficiencyLevel.INSUFFICIENT,
        reasons=[InsufficiencyReason.TOOL_UNAVAILABLE],
        gaps=[reason],
        determined_by="rules",
        rationale=reason,
    )
    finding = AssessmentFinding(
        finding_id=f"{case_id}:{control_id}:{RULES_VERSION}",
        case_id=case_id,
        tenant_id=tenant_id,
        control_id=control_id,
        status=FindingStatus.INSUFFICIENT_EVIDENCE,
        sufficiency=sufficiency,
        rationale=reason,
        uncertainty=0.9,
        gap_description=reason,
        next_action=NextAction.ESCALATE_TO_REVIEWER,
        decision_path=["rules"],
        escalation_reason=reason,
        authored_by=AuthorType.SYSTEM,
        created_at=as_of,
    )
    return RuleEvaluation(case_id=case_id, control_id=control_id, finding=finding,
                          escalate=True, escalation_reason=reason,
                          trace=[f"tool unavailable: {tool}"])  # fmt: skip


def is_current(evidence: EvidenceRecord, as_of: datetime, policy: TenantPolicy) -> bool:
    if evidence.valid_until is not None:
        return as_of <= evidence.valid_until
    return as_of - evidence.observed_at <= timedelta(days=policy.evidence_max_age_days)


def evaluate_control(
    *,
    case_id: str,
    tenant_id: str,
    control_id: str,
    evidence: Iterable[EvidenceRecord],
    policy: TenantPolicy,
    as_of: datetime,
) -> RuleEvaluation:
    if control_id not in FACT_MODELS:
        raise ValueError(f"no rules for control {control_id}")
    fact_model = FACT_MODELS[control_id]
    trace: list[str] = []
    excluded: dict[str, str] = {}

    relevant = [e for e in evidence if control_id in e.control_ids]
    in_scope: list[EvidenceRecord] = []
    for e in relevant:
        if e.tenant_id != tenant_id:
            excluded[e.evidence_id] = "tenant_mismatch"
        elif e.case_id != case_id:
            excluded[e.evidence_id] = "case_mismatch"
        elif e.observed_at > as_of:
            excluded[e.evidence_id] = "observed_in_future"
        else:
            in_scope.append(e)
    if excluded:
        trace.append(f"scope: excluded {sorted(excluded)}")

    current = [e for e in in_scope if is_current(e, as_of, policy)]
    stale = [e for e in in_scope if not is_current(e, as_of, policy)]
    current_exports = [e for e in current if e.evidence_type in AUTHORITATIVE_TYPES]

    parsed: list[tuple[EvidenceRecord, dict[str, bool], list[str]]] = []
    plausibility: list[tuple[EvidenceRecord, str | None]] = []
    malformed: list[tuple[EvidenceRecord, str]] = []
    for e in current_exports:
        try:
            facts = fact_model.model_validate(e.attributes)
        except ValidationError as exc:
            fields = sorted({str(err["loc"][0]) for err in exc.errors() if err["loc"]})
            malformed.append((e, ", ".join(fields) or "invalid values"))
            continue
        results, gaps = facts.evaluate(policy)
        parsed.append((e, results, gaps))
        plausibility.append((e, facts.plausibility_issue()))

    def result(**kw) -> RuleEvaluation:
        return RuleEvaluation(
            case_id=case_id,
            control_id=control_id,
            considered_evidence_ids=[e.evidence_id for e in in_scope],
            excluded_evidence=excluded,
            trace=trace,
            **kw,
        )

    def insufficient(
        level: SufficiencyLevel,
        reasons: list[InsufficiencyReason],
        gaps: list[str],
        evidence_ids: list[str],
        rationale: str,
        *,
        escalation_reason: str | None = None,
        uncertainty: float = 0.5,
    ) -> RuleEvaluation:
        primary = reasons[0]
        next_action = (
            NextAction.ESCALATE_TO_REVIEWER
            if escalation_reason
            else NEXT_ACTION_FOR_REASON[primary]
        )
        sufficiency = EvidenceSufficiency(
            control_id=control_id,
            level=level,
            evidence_ids=evidence_ids,
            reasons=reasons,
            gaps=gaps,
            determined_by="rules",
            rationale=rationale,
        )
        finding = AssessmentFinding(
            finding_id=f"{case_id}:{control_id}:{RULES_VERSION}",
            case_id=case_id,
            tenant_id=tenant_id,
            control_id=control_id,
            status=FindingStatus.INSUFFICIENT_EVIDENCE,
            sufficiency=sufficiency,
            citations=[Citation(kind="evidence", source_id=i) for i in evidence_ids],
            rationale=rationale,
            uncertainty=uncertainty,
            gap_description="; ".join(gaps),
            next_action=next_action,
            decision_path=["rules"],
            escalation_reason=escalation_reason,
            authored_by=AuthorType.SYSTEM,
            created_at=as_of,
        )
        return result(
            finding=finding,
            escalate=escalation_reason is not None,
            escalation_reason=escalation_reason,
        )

    # 2. Current, parseable exports decide.
    if parsed and malformed:
        trace.append(
            f"malformed exports ignored in favour of parseable ones: "
            f"{[e.evidence_id for e, _ in malformed]}"
        )
    implausible = [(e, issue) for e, issue in plausibility if issue]
    if implausible:
        ids = [e.evidence_id for e, _ in implausible]
        issues = sorted({issue for _, issue in implausible})
        trace.append(f"implausible facts: {ids}")
        return insufficient(
            SufficiencyLevel.INSUFFICIENT,
            [InsufficiencyReason.INCOMPLETE_COVERAGE],
            [f"{issue} ({', '.join(ids)})" for issue in issues],
            ids,
            "Export facts parse but cannot support a conclusion without confirmation.",
            escalation_reason=f"{'; '.join(issues)}; human confirmation required",
        )
    if parsed:
        outcomes = {
            FindingStatus.SATISFIED if not gaps else FindingStatus.NOT_SATISFIED
            for _, _, gaps in parsed
        }
        ids = [e.evidence_id for e, _, _ in parsed]
        if len(outcomes) > 1:
            trace.append(f"conflict: exports {ids} disagree")
            return insufficient(
                SufficiencyLevel.CONFLICTING,
                [InsufficiencyReason.CONFLICTING],
                [f"current exports {', '.join(ids)} disagree on whether {control_id} is met"],
                ids,
                "Current authoritative exports reach different conclusions.",
                uncertainty=0.6,
            )
        status = outcomes.pop()
        objective_results = {k: all(r[k] for _, r, _ in parsed) for k in parsed[0][1]}
        gaps = sorted({g for _, _, gs in parsed for g in gs})
        trace.append(f"decided: {status} from {ids}")
        sufficiency = EvidenceSufficiency(
            control_id=control_id,
            level=SufficiencyLevel.SUFFICIENT,
            evidence_ids=ids,
            determined_by="rules",
            rationale="Current configuration export(s) cover every assessment objective.",
        )
        finding = AssessmentFinding(
            finding_id=f"{case_id}:{control_id}:{RULES_VERSION}",
            case_id=case_id,
            tenant_id=tenant_id,
            control_id=control_id,
            status=status,
            sufficiency=sufficiency,
            supporting_evidence_ids=ids,
            citations=[Citation(kind="evidence", source_id=i) for i in ids],
            rationale=(
                "All assessment objectives are met by current configuration evidence."
                if status is FindingStatus.SATISFIED
                else "Current configuration evidence shows unmet assessment objectives."
            ),
            uncertainty=0.1,
            gap_description="; ".join(gaps) if gaps else None,
            next_action=(
                NextAction.NONE
                if status is FindingStatus.SATISFIED
                else NextAction.DRAFT_REMEDIATION
            ),
            decision_path=["rules"],
            authored_by=AuthorType.SYSTEM,
            created_at=as_of,
        )
        return result(finding=finding, objective_results=objective_results)

    # 3. Current exports exist but are incomplete or malformed.
    if malformed:
        trace.append(f"malformed exports: {[e.evidence_id for e, _ in malformed]}")
        return insufficient(
            SufficiencyLevel.INSUFFICIENT,
            [InsufficiencyReason.INCOMPLETE_COVERAGE],
            [f"export {e.evidence_id} is missing or has invalid fields: {f}" for e, f in malformed],
            [e.evidence_id for e, _ in malformed],
            "Configuration export does not contain the facts needed for every objective.",
        )

    # 4. Stale evidence cannot prove current state.
    if stale:
        ids = [e.evidence_id for e in stale]
        reasons = [InsufficiencyReason.STALE]
        reasons += sorted(
            {NON_AUTHORITATIVE_REASONS[e.evidence_type] for e in current} - {reasons[0]}
        )
        trace.append(f"stale: {ids}")
        return insufficient(
            SufficiencyLevel.STALE,
            reasons,
            [f"evidence {', '.join(ids)} is outside its validity window as of {as_of.date()}"],
            ids,
            "Only stale evidence is available; it cannot prove the current configuration.",
        )

    # 5. Only non-authoritative evidence is current.
    if current:
        ids = [e.evidence_id for e in current]
        reasons = sorted({NON_AUTHORITATIVE_REASONS[e.evidence_type] for e in current})
        unstructured = [e.evidence_id for e in current if e.evidence_type in UNSTRUCTURED_TYPES]
        escalation = (
            f"unstructured evidence {unstructured} needs semantic assessment (ML/LLM, Phase 2+)"
            if unstructured
            else None
        )
        trace.append(f"non-authoritative only: {ids}")
        return insufficient(
            SufficiencyLevel.INSUFFICIENT,
            reasons,
            [
                f"no current configuration export; available evidence "
                f"({', '.join(sorted({e.evidence_type.value for e in current}))}) "
                "does not demonstrate implementation"
            ],
            ids,
            "Available evidence does not demonstrate the implemented configuration.",
            escalation_reason=escalation,
        )

    # 6. Nothing usable.
    reasons: list[InsufficiencyReason] = []
    gaps: list[str] = []
    if {"tenant_mismatch", "case_mismatch"} & set(excluded.values()):
        reasons.append(InsufficiencyReason.OUT_OF_SCOPE)
        gaps.append("only out-of-scope evidence was provided")
    if "observed_in_future" in excluded.values():
        reasons.append(InsufficiencyReason.UNVERIFIABLE_SOURCE)
        gaps.append(f"evidence is dated after the assessment time {as_of.isoformat()}")
    if not reasons:
        reasons.append(InsufficiencyReason.MISSING)
        gaps.append(f"no evidence provided for {control_id}")
    trace.append(f"no usable evidence ({', '.join(r.value for r in reasons)})")
    return insufficient(
        SufficiencyLevel.INSUFFICIENT,
        reasons,
        gaps,
        [],
        "No in-scope evidence is available for this control.",
    )


def assess_case(
    case: AssessmentCase,
    evidence: list[EvidenceRecord],
    policy: TenantPolicy,
    as_of: datetime,
    tracer: Tracer | None = None,
) -> list[RuleEvaluation]:
    """Evaluate every control in the case scope, tracing a redacted summary of each."""
    tracer = tracer or NoopTracer()
    evaluations = []
    for control_id in case.scope.control_ids:
        with tracer.span(
            "uc1.rules.evaluate_control",
            input={
                "case_id": case.case_id,
                "control_id": control_id,
                "evidence_ids": sorted(e.evidence_id for e in evidence),
                "as_of": as_of.isoformat(),
            },
            metadata={"rules_version": RULES_VERSION, "policy_version": policy.policy_version},
        ) as span:
            evaluation = evaluate_control(
                case_id=case.case_id,
                tenant_id=case.tenant_id,
                control_id=control_id,
                evidence=evidence,
                policy=policy,
                as_of=as_of,
            )
            span.update(
                output={
                    "status": evaluation.finding.status.value,
                    "sufficiency": evaluation.finding.sufficiency.level.value,
                    "reasons": [r.value for r in evaluation.finding.sufficiency.reasons],
                    "escalate": evaluation.escalate,
                    "next_action": evaluation.finding.next_action.value,
                }
            )
        evaluations.append(evaluation)
    return evaluations

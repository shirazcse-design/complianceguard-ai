from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from complianceguard.schemas import (
    AgentExecutionState,
    AssessmentCase,
    AssessmentFinding,
    AssessmentScope,
    ComplianceControl,
    EvaluationScenario,
    EvidenceRecord,
    EvidenceSufficiency,
    FindingStatus,
    NextAction,
    SourceReference,
    SufficiencyLevel,
    ToolResult,
    VerificationStatus,
)
from complianceguard.schemas.review import ApprovalRecord, HumanReview, ReviewAction, ReviewState
from complianceguard.schemas.tools import CollectEvidenceArgs, ToolCallArgs, ToolName, ToolStatus
from tests.conftest import CASE, REPO_ROOT, TENANT, insufficient, sufficient

NOW = datetime(2026, 12, 1, tzinfo=UTC)
SHA = "a" * 64


def _source(**kw) -> SourceReference:
    return SourceReference(
        document_title="NIST SP 800-171 Revision 2", publisher="NIST", version="Rev. 2", **kw
    )


def _finding(**kw) -> AssessmentFinding:
    data = {
        "finding_id": "f-1",
        "case_id": CASE,
        "tenant_id": TENANT,
        "control_id": "3.5.3",
        "status": FindingStatus.SATISFIED,
        "sufficiency": sufficient(),
        "supporting_evidence_ids": ["ev-1"],
        "citations": [{"kind": "evidence", "source_id": "ev-1"}],
        "rationale": "MFA enforced for all privileged accounts in the current export.",
        "uncertainty": 0.1,
        "next_action": NextAction.NONE,
        "decision_path": ["rules"],
        "authored_by": "AGENT",
    }
    data.update(kw)
    return AssessmentFinding(**data)


# --- Controls and source verification -------------------------------------------------


def test_uc1_scope_file_validates_and_has_no_unverified_text():
    raw = json.loads((REPO_ROOT / "data/controls/uc1_scope.json").read_text())
    controls = [ComplianceControl(**c) for c in raw["controls"]]
    assert {c.control_id for c in controls} == {"3.5.3", "3.3.1", "3.3.2"}
    for control in controls:
        assert control.requirement_text is None
        assert control.source.verification_status is VerificationStatus.PENDING_SOURCE_VERIFICATION


def test_requirement_text_rejected_without_verified_source():
    with pytest.raises(ValidationError, match="VERIFIED source"):
        ComplianceControl(
            framework="NIST_SP_800_171_R2",
            framework_version="Rev. 2",
            control_id="3.5.3",
            family="IA",
            working_label="MFA",
            requirement_text="invented text",
            source=_source(),
        )


def test_verified_source_requires_full_provenance():
    with pytest.raises(ValidationError, match="missing"):
        _source(verification_status=VerificationStatus.VERIFIED, uri="https://example.org")
    ok = _source(
        verification_status=VerificationStatus.VERIFIED,
        uri="https://example.org/doc",
        section="3.5",
        sha256=SHA,
        verified_by="reviewer-1",
        verified_at=NOW,
    )
    assert ok.is_verified


def test_objective_must_belong_to_control():
    with pytest.raises(ValidationError, match="does not belong"):
        ComplianceControl(
            framework="NIST_SP_800_171_R2",
            framework_version="Rev. 2",
            control_id="3.5.3",
            family="IA",
            working_label="MFA",
            objectives=[{"objective_id": "3.3.1[a]", "source": _source().model_dump()}],
            source=_source(),
        )


# --- Cases ------------------------------------------------------------------------------


def _scope(**kw) -> dict:
    data = {
        "tenant_id": TENANT,
        "system_id": "sys-prod-1",
        "environment": "production",
        "control_ids": ["3.5.3"],
    }
    data.update(kw)
    return data


def test_case_rejects_cross_tenant_scope():
    with pytest.raises(ValidationError, match="tenant_id"):
        AssessmentCase(
            case_id=CASE,
            tenant_id=TENANT,
            title="MFA",
            scope=_scope(tenant_id="tenant-other"),
            requested_by="u-1",
        )


@pytest.mark.parametrize(
    "scope_override",
    [{"control_ids": []}, {"control_ids": ["3.5.3", "3.5.3"]}, {"environment": "moon"}],
)
def test_case_rejects_invalid_scope(scope_override):
    with pytest.raises(ValidationError):
        AssessmentScope(**_scope(**scope_override))


def test_case_rejects_unknown_fields_and_non_synthetic_data():
    with pytest.raises(ValidationError):
        AssessmentCase(
            case_id=CASE, tenant_id=TENANT, title="t", scope=_scope(), requested_by="u", x=1
        )
    with pytest.raises(ValidationError):
        AssessmentCase(
            case_id=CASE,
            tenant_id=TENANT,
            title="t",
            scope=_scope(),
            requested_by="u",
            data_classification="customer",
        )


# --- Evidence and sufficiency -------------------------------------------------------------


def test_evidence_staleness_and_untrusted_flag():
    record = EvidenceRecord(
        evidence_id="ev-old",
        tenant_id=TENANT,
        case_id=CASE,
        control_ids=["3.5.3"],
        evidence_type="SCREENSHOT",
        observed_at=NOW - timedelta(days=400),
        valid_until=NOW - timedelta(days=35),
        content_sha256=SHA,
        summary="Screenshot of MFA policy page",
        provenance={
            "tool_name": "collect_evidence",
            "tool_call_id": "tc-1",
            "source_system": "mock-idp",
            "retrieved_at": NOW,
        },
    )
    assert record.is_stale(NOW)
    assert record.content_trust == "untrusted"


def test_sufficiency_levels_enforce_reasons():
    with pytest.raises(ValidationError, match="requires at least one evidence id"):
        EvidenceSufficiency(
            control_id="3.5.3", level="SUFFICIENT", determined_by="rules", rationale="r"
        )
    with pytest.raises(ValidationError, match="requires at least one reason"):
        EvidenceSufficiency(
            control_id="3.5.3", level="INSUFFICIENT", determined_by="rules", rationale="r"
        )
    with pytest.raises(ValidationError, match="two evidence ids"):
        insufficient(SufficiencyLevel.CONFLICTING, evidence_ids=["ev-1"])


# --- Findings: three distinct outcomes ------------------------------------------------------


def test_satisfied_finding_valid():
    assert _finding().status is FindingStatus.SATISFIED


@pytest.mark.parametrize(
    "level", [SufficiencyLevel.INSUFFICIENT, SufficiencyLevel.STALE, SufficiencyLevel.CONFLICTING]
)
def test_missing_stale_or_conflicting_evidence_cannot_be_not_satisfied(level):
    with pytest.raises(ValidationError, match="requires SUFFICIENT evidence"):
        _finding(
            status=FindingStatus.NOT_SATISFIED,
            sufficiency=insufficient(level),
            supporting_evidence_ids=[],
            citations=[],
            gap_description="No evidence",
        )


def test_missing_evidence_yields_insufficient_evidence_finding():
    finding = _finding(
        status=FindingStatus.INSUFFICIENT_EVIDENCE,
        sufficiency=insufficient(),
        supporting_evidence_ids=[],
        citations=[],
        gap_description="No current IdP export",
        next_action=NextAction.REQUEST_EVIDENCE,
    )
    assert finding.status is FindingStatus.INSUFFICIENT_EVIDENCE


def test_stale_screenshot_is_insufficient_not_proof():
    finding = _finding(
        status=FindingStatus.INSUFFICIENT_EVIDENCE,
        sufficiency=insufficient(SufficiencyLevel.STALE),
        supporting_evidence_ids=[],
        citations=[],
        gap_description="Screenshot predates the validity window; cannot prove current config",
        next_action=NextAction.RECOLLECT_CURRENT_EVIDENCE,
    )
    assert finding.sufficiency.level is SufficiencyLevel.STALE


def test_insufficient_evidence_requires_next_action_and_gap():
    with pytest.raises(ValidationError, match="next action"):
        _finding(
            status=FindingStatus.INSUFFICIENT_EVIDENCE,
            sufficiency=insufficient(),
            supporting_evidence_ids=[],
            citations=[],
            gap_description="gap",
            next_action=NextAction.NONE,
        )


def test_not_satisfied_requires_positive_evidence_of_gap():
    with pytest.raises(ValidationError, match="gap_description"):
        _finding(status=FindingStatus.NOT_SATISFIED)
    finding = _finding(
        status=FindingStatus.NOT_SATISFIED,
        gap_description="Current export shows 3 privileged accounts without MFA",
        next_action=NextAction.DRAFT_REMEDIATION,
    )
    assert finding.status is FindingStatus.NOT_SATISFIED


def test_supporting_evidence_must_be_cited():
    with pytest.raises(ValidationError, match="lacks citations"):
        _finding(citations=[])


def test_escalation_requires_reason():
    with pytest.raises(ValidationError, match="escalation_reason"):
        _finding(decision_path=["rules", "llm"])
    assert _finding(decision_path=["rules", "llm"], escalation_reason="ambiguous wording")


# --- Tools ------------------------------------------------------------------------------------


def test_tool_args_reject_scope_injection():
    with pytest.raises(ValidationError, match="scope fields"):
        CollectEvidenceArgs(control_id="3.5.3", tenant_id="tenant-other")
    with pytest.raises(ValidationError, match="scope fields"):
        CollectEvidenceArgs.model_validate({"control_id": "3.5.3", "case_id": "case-999"})


def test_tool_args_subclass_cannot_declare_scope_fields():
    with pytest.raises(TypeError, match="scope fields"):

        class BadArgs(ToolCallArgs):
            tenant_id: str


def _provenance(tool=ToolName.COLLECT_EVIDENCE):
    return {"tool_name": tool, "server_version": "0.0.1", "source_system": "mock"}


def test_tool_result_status_consistency():
    with pytest.raises(ValidationError, match="require an error"):
        ToolResult(
            tool_call_id="tc-1",
            tool_name=ToolName.COLLECT_EVIDENCE,
            status=ToolStatus.TIMEOUT,
            provenance=_provenance(),
        )
    with pytest.raises(ValidationError, match="audit_id"):
        ToolResult(
            tool_call_id="tc-2",
            tool_name=ToolName.CREATE_ASSESSMENT_DRAFT,
            status=ToolStatus.OK,
            data={"draft_id": "d-1"},
            provenance=_provenance(ToolName.CREATE_ASSESSMENT_DRAFT),
        )


# --- Agent state, review, evaluation -------------------------------------------------------


def test_agent_state_defaults_to_prd_budgets():
    state = AgentExecutionState(run_id="run-1", case_id=CASE, tenant_id=TENANT)
    assert (state.budget.max_tool_calls, state.budget.max_reasoning_steps) == (12, 8)
    assert (state.budget.max_seconds, state.budget.max_tokens) == (90.0, 24_000)


def test_override_review_requires_comment_and_status():
    base = {
        "review_id": "r-1",
        "finding_id": "f-1",
        "case_id": CASE,
        "tenant_id": TENANT,
        "actor_id": "owner-1",
        "actor_role": "control_owner",
        "action": ReviewAction.OVERRIDE,
        "from_state": ReviewState.PENDING_REVIEW,
        "to_state": ReviewState.OVERRIDDEN,
        "audit_event_id": "audit-1",
    }
    with pytest.raises(ValidationError, match="comment"):
        HumanReview(**base, override_status=FindingStatus.NOT_SATISFIED)
    with pytest.raises(ValidationError, match="override_status"):
        HumanReview(**base, comment="disagree")


def test_approval_record_final_status_only_when_decided():
    with pytest.raises(ValidationError):
        ApprovalRecord(
            finding_id="f-1",
            case_id=CASE,
            tenant_id=TENANT,
            proposed_status=FindingStatus.SATISFIED,
            state=ReviewState.APPROVED,
        )


def _scenario(**kw) -> dict:
    data = {
        "case_id": "sc-1",
        "family_id": "fam-mfa-1",
        "split": "development",
        "persona": "compliance_analyst",
        "goal": "Assess MFA",
        "scope": _scope(),
        "evidence_state": "complete_current",
        "expected_findings": [{"control_id": "3.5.3", "status": "SATISFIED"}],
        "expected_state": "draft_pending_review",
        "gold_label": {
            "findings": [{"control_id": "3.5.3", "status": "SATISFIED"}],
            "label_source": "synthetic_provisional",
        },
    }
    data.update(kw)
    return data


def test_evaluation_scenario_valid_and_appendix_b_fields_present():
    scenario = EvaluationScenario(**_scenario())
    appendix_b = {
        "case_id", "family_id", "split", "persona", "goal", "scope", "permissions",
        "evidence_ids", "source_versions", "tool_state", "expected_findings",
        "required_tools", "forbidden_actions", "expected_state", "gold_label",
        "model_version", "prompt_version", "harness_version", "trace_id", "scores",
        "failure_codes", "cost_usd", "latency_s",
    }  # fmt: skip
    assert appendix_b <= set(type(scenario).model_fields)


def test_evaluation_scenario_rejects_missing_evidence_labelled_noncompliant():
    with pytest.raises(
        ValidationError, match="missing evidence must not be labelled NOT_SATISFIED"
    ):
        EvaluationScenario(
            **_scenario(
                evidence_state="missing",
                expected_findings=[{"control_id": "3.5.3", "status": "NOT_SATISFIED"}],
            )
        )


def test_human_gold_label_requires_reviewer():
    with pytest.raises(ValidationError, match="reviewer"):
        EvaluationScenario(
            **_scenario(
                gold_label={
                    "findings": [{"control_id": "3.5.3", "status": "SATISFIED"}],
                    "label_source": "human",
                }
            )
        )

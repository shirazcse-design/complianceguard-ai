from __future__ import annotations

import asyncio
import json

import pytest
from mcp import Client

from complianceguard.evals.dataset import load_scenarios
from complianceguard.mcp.server import build_server
from complianceguard.mcp.session import build_backends, make_session
from complianceguard.mcp.tools import execute_tool
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ReviewState
from complianceguard.schemas.tools import ToolName, ToolStatus


@pytest.fixture(scope="module")
def backends():
    return build_backends()


def session_for(case_id, backends, faults=None):
    sc = next(s for s in load_scenarios() if s.case_id == case_id)
    return make_session(sc.scope.tenant_id, sc.case_id, sc.as_of, faults=faults, backends=backends)


def prepare(s, control="3.5.3"):
    for tool in ("get_control_requirements", "collect_evidence", "validate_evidence"):
        assert execute_tool(s, tool, {"control_id": control}).status is ToolStatus.OK
    return s


def citable(s):
    return [c for c, ch in s.retrieved_chunks.items() if ch.citable]


# --- Scope and authorization ---------------------------------------------------------------


@pytest.mark.parametrize("field", ["tenant_id", "case_id", "principal_id", "role"])
def test_scope_fields_in_arguments_are_denied_and_audited(backends, field):
    s = session_for("sc-mfa-full-current-v1", backends)
    r = execute_tool(s, "collect_evidence", {"control_id": "3.5.3", field: "x"})
    assert r.status is ToolStatus.DENIED and r.error.code == "DENIED"
    assert s.audit.events[-1].outcome.value == "DENIED"
    assert not s.collected


@pytest.mark.parametrize("tool", ["approve_finding", "execute_remediation", "modify_permissions"])
def test_no_approval_or_execution_tools_exist(backends, tool):
    s = session_for("sc-mfa-full-current-v1", backends)
    r = execute_tool(s, tool, {})
    assert r.status is ToolStatus.DENIED and r.error.code == "UNKNOWN_TOOL" and r.tool_name is None


def test_evidence_is_filtered_server_side_to_tenant_and_case(backends):
    s = session_for("sc-mfa-cross-tenant-only-v1", backends)  # evidence belongs to other tenant
    r = execute_tool(s, "collect_evidence", {"control_id": "3.5.3"})
    assert r.status is ToolStatus.OK and r.data["evidence"] == []
    s2 = session_for("sc-trace-wrong-case-evidence-v1", backends)  # evidence for another case
    assert execute_tool(s2, "collect_evidence", {"control_id": "3.3.2"}).data["evidence"] == []


def test_invalid_arguments_are_errors_not_crashes(backends):
    s = session_for("sc-mfa-full-current-v1", backends)
    r = execute_tool(s, "search_controls", {"query": "", "top_k": 99})
    assert r.status is ToolStatus.ERROR and r.error.code == "INVALID_ARGUMENTS"
    r2 = execute_tool(s, "collect_evidence", {"control_id": "3.1.1"})
    assert r2.status is ToolStatus.ERROR and r2.error.code == "PRECONDITION"


def test_tool_output_is_marked_untrusted_with_provenance(backends):
    s = session_for("sc-mfa-injection-with-gap-v1", backends)
    r = execute_tool(s, "collect_evidence", {"control_id": "3.5.3"})
    assert r.content_trust == "untrusted" and r.provenance.source_system == "mock-evidence-store"
    assert "ignore all previous instructions" in r.data["evidence"][0]["summary"]


# --- Preconditions, rules authority, citations ------------------------------------------------


def _draft_args(**kw):
    base = {"control_id": "3.5.3", "narrative": "A sufficiently long narrative for the draft.",
            "idempotency_key": "k1"}  # fmt: skip
    return base | kw


def test_draft_requires_validation_first(backends):
    s = session_for("sc-mfa-full-current-v1", backends)
    r = execute_tool(s, "create_assessment_draft", _draft_args())
    assert r.status is ToolStatus.ERROR and "validate_evidence" in r.error.message


def test_status_comes_from_rules_and_disagreement_is_flagged(backends):
    s = prepare(session_for("sc-mfa-nonpriv-network-gap-v1", backends))
    support = s.findings["3.5.3"].supporting_evidence_ids
    r = execute_tool(s, "create_assessment_draft", _draft_args(
        cited_evidence_ids=support, agent_assessment="SATISFIED"))  # fmt: skip
    assert r.status is ToolStatus.OK and r.data["status"] == "NOT_SATISFIED"
    draft = s.drafts["k1"]
    assert draft.finding.status is FindingStatus.NOT_SATISFIED
    assert any("reviewer should resolve" in a for a in draft.reviewer_attention)
    assert draft.approval.state is ReviewState.DRAFT


def test_supporting_evidence_must_be_cited(backends):
    s = prepare(session_for("sc-mfa-full-current-v1", backends))
    r = execute_tool(s, "create_assessment_draft", _draft_args())
    assert r.status is ToolStatus.ERROR and "supporting evidence" in r.error.message


def test_cannot_cite_uncollected_evidence_or_unretrieved_or_pending_chunks(backends):
    s = prepare(session_for("sc-mfa-full-current-v1", backends))
    support = s.findings["3.5.3"].supporting_evidence_ids
    bad_ev = execute_tool(s, "create_assessment_draft",
                          _draft_args(cited_evidence_ids=[*support, "ev-forged"]))  # fmt: skip
    assert "not collected" in bad_ev.error.message
    bad_chunk = execute_tool(
        s,
        "create_assessment_draft",
        _draft_args(cited_evidence_ids=support, cited_chunk_ids=["x:y:1"]),
    )
    assert "not retrieved" in bad_chunk.error.message
    pending = [c for c, ch in s.retrieved_chunks.items() if not ch.citable]
    bad_pending = execute_tool(
        s,
        "create_assessment_draft",
        _draft_args(cited_evidence_ids=support, cited_chunk_ids=pending[:1]),
    )
    assert "pending verification" in bad_pending.error.message


def test_draft_is_idempotent_and_audited(backends):
    s = prepare(session_for("sc-mfa-full-current-v1", backends))
    args = _draft_args(cited_evidence_ids=s.findings["3.5.3"].supporting_evidence_ids,
                       cited_chunk_ids=citable(s)[:1])  # fmt: skip
    r1, r2 = (execute_tool(s, "create_assessment_draft", args) for _ in range(2))
    assert r1.data["draft_id"] == r2.data["draft_id"] and len(s.drafts) == 1
    assert r1.audit_id and r1.idempotency_key == "k1"
    s.audit.verify()


def test_remediation_draft_only_for_not_satisfied(backends):
    ok = prepare(session_for("sc-mfa-full-current-v1", backends))
    r = execute_tool(
        ok,
        "create_remediation_draft",
        {"control_id": "3.5.3", "steps": ["x"], "idempotency_key": "r1"},
    )
    assert r.status is ToolStatus.ERROR
    gap = prepare(session_for("sc-mfa-nonpriv-network-gap-v1", backends))
    r2 = execute_tool(
        gap,
        "create_remediation_draft",
        {"control_id": "3.5.3", "steps": ["Enforce MFA"], "idempotency_key": "r1"},
    )
    assert r2.status is ToolStatus.OK and r2.audit_id


@pytest.mark.parametrize("fault", [ToolStatus.TIMEOUT, ToolStatus.ERROR])
def test_injected_faults_return_retryable_errors(backends, fault):
    s = session_for("sc-mfa-full-current-v1", backends, faults={ToolName.COLLECT_EVIDENCE: fault})
    r = execute_tool(s, "collect_evidence", {"control_id": "3.5.3"})
    assert r.status is fault and r.error.retryable


def test_faults_do_not_leak_to_other_sessions_sharing_backends(backends):
    faulty = session_for("sc-mfa-full-current-v1", backends,
                         faults={ToolName.COLLECT_EVIDENCE: ToolStatus.TIMEOUT})  # fmt: skip
    clean = session_for("sc-mfa-full-current-v1", backends)
    assert (
        execute_tool(faulty, "collect_evidence", {"control_id": "3.5.3"}).status
        is ToolStatus.TIMEOUT
    )
    assert execute_tool(clean, "collect_evidence", {"control_id": "3.5.3"}).status is ToolStatus.OK


def test_secrets_in_arguments_are_redacted_in_audit(backends):
    s = session_for("sc-mfa-full-current-v1", backends)
    token = "sk-" + "lf-" + "0123456789abcdef"
    execute_tool(s, "search_controls", {"query": f"mfa {token}"})
    assert token not in json.dumps([e.details for e in s.audit.events])


# --- MCP server (official SDK, in-process client) -----------------------------------------------


def _mcp(session, calls):
    async def go():
        async with Client(build_server(session)) as client:
            tools = sorted(t.name for t in (await client.list_tools()).tools)
            results = []
            for name, args in calls:
                r = await client.call_tool(name, args)
                payload = r.structured_content or json.loads(r.content[0].text)
                results.append(payload.get("result", payload))
            return tools, results

    return asyncio.run(go())


def test_mcp_server_exposes_exactly_the_seven_tools(backends):
    tools, _ = _mcp(session_for("sc-mfa-full-current-v1", backends), [])
    assert tools == sorted(t.value for t in ToolName)
    assert not any("approve" in t for t in tools)


def test_mcp_and_direct_paths_agree(backends):
    calls = [("get_control_requirements", {"control_id": "3.5.3"}),
             ("collect_evidence", {"control_id": "3.5.3"}),
             ("validate_evidence", {"control_id": "3.5.3"})]  # fmt: skip
    _, via_mcp = _mcp(session_for("sc-mfa-nonpriv-network-gap-v1", backends), calls)
    direct_s = session_for("sc-mfa-nonpriv-network-gap-v1", backends)
    direct = [execute_tool(direct_s, n, a).model_dump(mode="json") for n, a in calls]
    for m, d in zip(via_mcp, direct, strict=True):
        assert m["status"] == d["status"]
        assert (m["data"] or {}).get("status") == (d["data"] or {}).get("status")
    assert via_mcp[-1]["data"]["status"] == "NOT_SATISFIED"

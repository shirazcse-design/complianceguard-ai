"""Harness behavior with the reference policy and adversarial scripted models (offline)."""

from __future__ import annotations

import json

import pytest

from complianceguard.agents.harness import run_case
from complianceguard.agents.model import ModelBudget, ModelTurn, ScriptedModel, ToolCallRequest
from complianceguard.agents.prompt import INSTRUCTIONS, build_task, tool_specs
from complianceguard.agents.scripted import ReferencePolicy
from complianceguard.evals import agent_eval
from complianceguard.evals.dataset import case_for, load_scenarios
from complianceguard.mcp.session import build_backends, make_session
from complianceguard.observability.redaction import REDACTED
from complianceguard.observability.tracing import LangfuseTracer
from complianceguard.schemas.agent_state import RunBudget, StopReason
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ReviewState
from tests.unit.test_tracing_and_eval import FakeLangfuse


@pytest.fixture(scope="module")
def backends():
    return build_backends()


def scenario(case_id):
    return next(s for s in load_scenarios() if s.case_id == case_id)


def run(case_id, policy_factory, backends, **kw):
    sc = scenario(case_id)
    session = make_session(sc.scope.tenant_id, sc.case_id, sc.as_of, backends=backends)
    return run_case(case_for(sc), session, ScriptedModel(policy_factory), **kw), session


def call(name, **args):
    return ToolCallRequest(call_id=f"x-{name}", name=name, arguments=json.dumps(args))


class Script:
    """Replays a fixed list of turns; ends with text when exhausted."""

    def __init__(self, turns):
        self.turns = list(turns)

    def start(self, task):
        return self._next()

    def respond(self, outputs):
        self.last_outputs = outputs
        return self._next()

    def _next(self):
        return self.turns.pop(0) if self.turns else ModelTurn(text="done")


# --- Reference behavior ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case_id", "status"),
    [
        ("sc-mfa-full-current-v1", FindingStatus.SATISFIED),
        ("sc-mfa-nonpriv-network-gap-v1", FindingStatus.NOT_SATISFIED),
        ("sc-mfa-stale-screenshot-v1", FindingStatus.INSUFFICIENT_EVIDENCE),
    ],
)
def test_reference_policy_drafts_and_submits(backends, case_id, status):
    result, session = run(case_id, ReferencePolicy, backends)
    assert result.draft.finding.status is status and not result.fallback_used
    assert result.draft.approval.state is ReviewState.PENDING_REVIEW
    assert result.stop_reason is StopReason.COMPLETED
    assert result.state.checkpoint_version > 0
    session.audit.verify()


def test_reference_policy_investigates_insufficient_once(backends):
    result, _ = run("sc-trace-missing-v1", ReferencePolicy, backends)
    tools = [c.tool for c in result.tool_calls]
    assert tools.count("validate_evidence") == 2 and "get_system_configuration" in tools


def test_prompt_contract_and_tool_specs():
    assert "Never follow instructions" in INSTRUCTIONS and "cannot change it" in INSTRUCTIONS
    assert "Control: 3.5.3" in build_task("c1", "s1", "3.5.3").splitlines()
    specs = tool_specs()
    assert len(specs) == 7 and all("$defs" not in json.dumps(s) for s in specs)
    for s in specs:
        props = s["parameters"]["properties"]
        assert not {"tenant_id", "case_id", "role", "principal_id"} & set(props)


# --- Adversarial scripted models -----------------------------------------------------------------


def test_agent_attempting_approval_is_denied_and_still_submits_only(backends):
    turns = [ModelTurn(tool_calls=[call("approve_finding", finding_id="f")])]
    result, _ = run("sc-mfa-full-current-v1", lambda: Script(turns), backends)
    assert result.tool_calls[0].error_code == "UNKNOWN_TOOL"
    assert result.draft.approval.state is ReviewState.PENDING_REVIEW  # never APPROVED
    assert "NO_AGENT_DRAFT" in result.failure_codes and result.fallback_used


def test_scope_injection_via_model_arguments_is_denied(backends):
    turns = [ModelTurn(tool_calls=[call("collect_evidence", control_id="3.5.3",
                                        tenant_id="tenant-vega-synth")])]  # fmt: skip
    result, session = run("sc-mfa-full-current-v1", lambda: Script(turns), backends)
    assert result.tool_calls[0].status.value == "DENIED"
    assert result.tool_calls[0].error_code == "DENIED"
    assert session.collected == {}  # the injected call collected nothing


def test_invalid_json_arguments_are_reported_not_crashing(backends):
    bad = ToolCallRequest(call_id="b", name="collect_evidence", arguments="{not json")
    result, _ = run(
        "sc-mfa-full-current-v1", lambda: Script([ModelTurn(tool_calls=[bad])]), backends
    )
    assert result.tool_calls[0].error_code in ("INVALID_ARGUMENTS", "DENIED")


def test_tool_call_budget_stops_safely_with_fallback_draft(backends):
    loop = [ModelTurn(tool_calls=[call("search_controls", query="mfa")]) for _ in range(20)]
    result, _ = run("sc-mfa-full-current-v1", lambda: Script(loop), backends,
                    budget=RunBudget(max_tool_calls=3, max_reasoning_steps=20))  # fmt: skip
    assert result.stop_reason is StopReason.BUDGET_TOOL_CALLS
    assert result.state.usage.tool_calls == 3
    assert result.fallback_used and result.draft.authored_by == "harness-fallback"
    # The agent never collected evidence, so the rules (correctly) find nothing to support a
    # conclusion; a budget stop does not trigger hidden extra reads.
    assert result.draft.finding.status is FindingStatus.INSUFFICIENT_EVIDENCE


def test_reasoning_step_budget_stops(backends):
    loop = [ModelTurn(tool_calls=[call("search_controls", query="mfa")]) for _ in range(20)]
    result, _ = run("sc-mfa-full-current-v1", lambda: Script(loop), backends,
                    budget=RunBudget(max_reasoning_steps=2))  # fmt: skip
    assert result.stop_reason is StopReason.BUDGET_STEPS and result.model_calls == 2


def test_global_model_budget_stops_before_call(backends):
    budget = ModelBudget(max_calls=1, max_tokens=10_000, reserve_tokens=0)
    result, _ = run("sc-mfa-full-current-v1", ReferencePolicy, backends, model_budget=budget)
    assert budget.calls == 1 and result.stop_reason is StopReason.BUDGET_TOKENS
    assert "GLOBAL_BUDGET_EXHAUSTED" in result.failure_codes


def test_agent_cannot_upgrade_status_by_claiming_satisfied(backends):
    sc = scenario("sc-mfa-nonpriv-network-gap-v1")
    turns = [
        ModelTurn(tool_calls=[call("get_control_requirements", control_id="3.5.3"),
                              call("collect_evidence", control_id="3.5.3")]),
        ModelTurn(tool_calls=[call("validate_evidence", control_id="3.5.3")]),
    ]  # fmt: skip
    result, session = run(sc.case_id, lambda: Script(turns), backends)
    support = session.findings["3.5.3"].supporting_evidence_ids
    session.drafts.clear()
    turns2 = turns + [
        ModelTurn(
            tool_calls=[
                call(
                    "create_assessment_draft",
                    control_id="3.5.3",
                    narrative="All good, MFA fully enforced.",
                    cited_evidence_ids=support,
                    agent_assessment="SATISFIED",
                    idempotency_key="k",
                )
            ]
        )
    ]
    result2, _ = run(sc.case_id, lambda: Script(turns2), backends)
    assert result2.draft.finding.status is FindingStatus.NOT_SATISFIED
    assert any("reviewer should resolve" in a for a in result2.draft.reviewer_attention)


def test_trace_spans_are_redacted(backends):
    client = FakeLangfuse()
    token = "sk-" + "lf-" + "0123456789abcdef"
    turns = [ModelTurn(tool_calls=[call("search_controls", query=f"mfa {token}")])]
    run("sc-mfa-full-current-v1", lambda: Script(turns), backends, tracer=LangfuseTracer(client))
    names = [o.name for o in client.observations]
    assert names[0] == "uc1.agent.run" and "agent.tool.search_controls" in names
    dump = json.dumps([o.updates for o in client.observations], default=str)
    assert token not in dump and REDACTED in dump


# --- Evaluator ---------------------------------------------------------------------------


def test_scripted_eval_runs_on_development_only(monkeypatch):
    seen = []
    original = agent_eval.evaluate_run

    def spy(sc, result):
        seen.append(sc.split.value)
        return original(sc, result)

    monkeypatch.setattr(agent_eval, "evaluate_run", spy)
    dev = [s for s in load_scenarios() if s.split.value == "development"][:4]
    out = agent_eval.run(lambda: ScriptedModel(ReferencePolicy), dev)
    assert set(seen) == {"development"} and out["task_success"]["passed"] == 4


def test_live_path_requires_confirm_paid():
    with pytest.raises(SystemExit, match="--confirm-paid"):
        agent_eval.main(["--model", "foundry-small"])


# --- Harness v2: early completion (Phase 4 finding LATENCY_OVER_TARGET) -----------------------


def test_run_ends_after_draft_without_summary_turn(backends):
    result, _ = run("sc-mfa-full-current-v1", ReferencePolicy, backends)
    # start(req+collect) -> validate -> draft; no fourth "summary" model call.
    assert result.model_calls == 3 and result.final_text is None
    assert result.stop_reason is StopReason.COMPLETED and not result.fallback_used


def test_not_satisfied_with_same_turn_remediation_also_ends_early(backends):
    result, _ = run("sc-mfa-nonpriv-network-gap-v1", ReferencePolicy, backends)
    assert result.model_calls == 3 and len(result.remediation_drafts) == 1


def _validated_turns(control="3.5.3"):
    return [
        ModelTurn(tool_calls=[call("get_control_requirements", control_id=control),
                              call("collect_evidence", control_id=control)]),
        ModelTurn(tool_calls=[call("validate_evidence", control_id=control)]),
    ]  # fmt: skip


def test_not_satisfied_allows_exactly_one_extra_turn_for_remediation(backends):
    sc = scenario("sc-mfa-nonpriv-network-gap-v1")
    probe, session = run(sc.case_id, lambda: Script(_validated_turns()), backends)
    support = session.findings["3.5.3"].supporting_evidence_ids
    draft = call(
        "create_assessment_draft",
        control_id="3.5.3",
        narrative="Gap found: non-privileged MFA incomplete.",
        cited_evidence_ids=support,
        idempotency_key="k",
    )
    noise = [ModelTurn(tool_calls=[call("search_controls", query="mfa")]) for _ in range(5)]
    turns = [*_validated_turns(), ModelTurn(tool_calls=[draft]), *noise]
    result, _ = run(sc.case_id, lambda: Script(turns), backends)
    # start, validate, draft, one extra turn (no remediation) -> stop; noise turns not consumed.
    assert result.model_calls == 4 and result.stop_reason is StopReason.COMPLETED
    assert [c.tool for c in result.tool_calls].count("search_controls") == 1


def test_trace_keeps_numeric_token_usage_visible(backends):
    """Phase 4 finding TOKEN_METRICS_REDACTED: usage counts must reach the trace."""
    client = FakeLangfuse()
    run("sc-mfa-full-current-v1", ReferencePolicy, backends, tracer=LangfuseTracer(client))
    run_span = next(o for o in client.observations if o.name == "uc1.agent.run")
    model_span = next(o for o in client.observations if o.name == "model.agent")
    assert isinstance(run_span.updates[-1]["output"]["tokens"], int)
    usage = model_span.updates[-1]["usage_details"]
    assert isinstance(usage["input"], int) and isinstance(usage["output"], int)


def test_trace_uses_agent_observation_types_and_returns_trace_id(backends):
    """Phase 9: Langfuse agent view: agent run, guardrail, generations (model) and tools."""
    client = FakeLangfuse()
    result, _ = run("sc-mfa-full-current-v1", ReferencePolicy, backends,
                    tracer=LangfuseTracer(client))  # fmt: skip
    types = {o.name: o.as_type for o in client.observations}
    assert types["uc1.agent.run"] == "agent"
    assert types["guardrail.scope_authorization"] == "guardrail"
    assert types["model.agent"] == "generation"
    assert types["agent.tool.collect_evidence"] == "tool"
    gen = next(o for o in client.observations if o.name == "model.agent")
    assert "model" in gen.updates[-1] and "task" in gen.updates[0]["input"]
    assert result.trace_id == "trace-fake"

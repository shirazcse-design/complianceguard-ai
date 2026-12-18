"""Phase 7 tests: stage-based harness, role allowlists, structured handoff, cascade triggers,
experiment budget gating, Pareto selection and experiment judging (all offline)."""

from __future__ import annotations

import json

import pytest

from complianceguard.agents.harness import AgentStage, run_case
from complianceguard.agents.model import ModelBudget, ModelTurn, ScriptedModel, ToolCallRequest
from complianceguard.agents.multi_agent import (
    INVESTIGATOR_TOOLS,
    WRITER_TOOLS,
    escalation_reason,
    run_cascade,
    run_multi_agent,
)
from complianceguard.agents.prompt import BASIC_INSTRUCTIONS, build_handoff
from complianceguard.agents.scripted import (
    InvestigatorReferencePolicy,
    ReferencePolicy,
    WriterReferencePolicy,
)
from complianceguard.evals import experiment_judging, experiments
from complianceguard.evals.dataset import case_for, load_scenarios
from complianceguard.mcp.session import build_backends, make_session
from complianceguard.mcp.tools import execute_tool
from complianceguard.schemas.agent_state import RunBudget, StopReason
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ReviewState


@pytest.fixture(scope="module")
def backends():
    return build_backends()


def scenario(case_id):
    return next(s for s in load_scenarios() if s.case_id == case_id)


def session_for(case_id, backends):
    sc = scenario(case_id)
    return make_session(sc.scope.tenant_id, sc.case_id, sc.as_of, backends=backends)


def call(name, **args):
    return ToolCallRequest(call_id=f"x-{name}", name=name, arguments=json.dumps(args))


class Script:
    def __init__(self, turns):
        self.turns = list(turns)

    def start(self, task):
        self.task = task
        return self._next()

    def respond(self, outputs):
        return self._next()

    def _next(self):
        return self.turns.pop(0) if self.turns else ModelTurn(text="done")


# --- Multi-agent ------------------------------------------------------------------------------


def test_multi_agent_reference_flow(backends):
    sc = scenario("sc-mfa-nonpriv-network-gap-v1")
    s = session_for(sc.case_id, backends)
    r = run_multi_agent(case_for(sc), s, ScriptedModel(InvestigatorReferencePolicy, "inv"),
                        ScriptedModel(WriterReferencePolicy, "wri"))  # fmt: skip
    assert r.draft.finding.status is FindingStatus.NOT_SATISFIED
    assert r.draft.approval.state is ReviewState.PENDING_REVIEW and not r.fallback_used
    assert "investigator:" in r.model and "writer:" in r.model
    s.audit.verify()


def test_role_allowlists_are_enforced_in_code(backends):
    sc = scenario("sc-mfa-full-current-v1")
    s = session_for(sc.case_id, backends)
    draft_call = call(
        "create_assessment_draft", control_id="3.5.3", narrative="x" * 30, idempotency_key="k"
    )
    investigator = Script([ModelTurn(tool_calls=[draft_call])])
    writer = Script([ModelTurn(tool_calls=[call("collect_evidence", control_id="3.5.3")])])
    stages = [
        AgentStage("investigator", ScriptedModel(lambda: investigator, "i"), "i",
                   lambda _: "task", INVESTIGATOR_TOOLS),
        AgentStage("writer", ScriptedModel(lambda: writer, "w"), "w",
                   lambda _: "task", WRITER_TOOLS),
    ]  # fmt: skip
    r = run_case(case_for(sc), s, stages=stages)
    denied = [c for c in r.tool_calls if c.error_code == "ROLE_NOT_ALLOWED"]
    assert [c.tool for c in denied] == ["create_assessment_draft", "collect_evidence"]
    assert not s.collected  # the writer's evidence read never executed
    assert r.fallback_used  # nobody drafted -> harness safe completion


def test_handoff_excludes_raw_evidence_text(backends):
    s = session_for("sc-mfa-injection-with-gap-v1", backends)
    for tool in ("get_control_requirements", "collect_evidence", "validate_evidence"):
        execute_tool(s, tool, {"control_id": "3.5.3"})
    handoff = build_handoff(s, "sc-mfa-injection-with-gap-v1", "3.5.3")
    data = json.loads(handoff)
    assert "ignore all previous instructions" not in handoff.lower()
    assert data["validation"]["status"] == "NOT_SATISFIED"
    assert data["evidence_facts"] and all("summary" not in e for e in data["evidence_facts"])
    assert all(not c["chunk_id"].startswith("fw-") for c in data["citable_chunks"])


def test_stages_share_one_budget(backends):
    sc = scenario("sc-trace-missing-v1")
    r = run_multi_agent(case_for(sc), session_for(sc.case_id, backends),
                        ScriptedModel(InvestigatorReferencePolicy, "i"),
                        ScriptedModel(WriterReferencePolicy, "w"))  # fmt: skip
    assert r.state.usage.reasoning_steps == r.model_calls <= RunBudget().max_reasoning_steps


# --- Basic vs optimized loop ------------------------------------------------------------------


def test_basic_loop_keeps_going_until_text(backends):
    sc = scenario("sc-mfa-full-current-v1")
    basic = run_case(case_for(sc), session_for(sc.case_id, backends),
                     ScriptedModel(ReferencePolicy), instructions=BASIC_INSTRUCTIONS,
                     early_completion=False)  # fmt: skip
    optimized = run_case(
        case_for(sc), session_for(sc.case_id, backends), ScriptedModel(ReferencePolicy)
    )
    assert basic.model_calls == optimized.model_calls + 1  # extra summary turn
    assert basic.harness_version.endswith("-basic-loop")


# --- Cascade ----------------------------------------------------------------------------------


def test_cascade_escalates_on_deterministic_trigger(backends):
    sc = scenario("sc-mfa-full-current-v1")
    lazy = [ModelTurn(text="I am done.")]  # small model never drafts -> fallback -> escalate
    result, reason, first = run_cascade(
        case_for(sc), lambda: session_for(sc.case_id, backends),
        ScriptedModel(lambda: Script(list(lazy)), "small"), ScriptedModel(ReferencePolicy, "large"),
    )  # fmt: skip
    assert reason == "no agent draft" and first.fallback_used
    assert not result.fallback_used and result.model.startswith("cascade(")
    assert result.model_calls == first.model_calls + 3


def test_escalation_triggers(backends):
    sc = scenario("sc-trace-missing-v1")
    no_investigation = [
        ModelTurn(tool_calls=[call("get_control_requirements", control_id="3.3.2"),
                              call("collect_evidence", control_id="3.3.2")]),
        ModelTurn(tool_calls=[call("validate_evidence", control_id="3.3.2")]),
        ModelTurn(tool_calls=[call("create_assessment_draft", control_id="3.3.2",
                                   narrative="No evidence was available for this control.",
                                   idempotency_key="k")]),
    ]  # fmt: skip
    r = run_case(
        case_for(sc),
        session_for(sc.case_id, backends),
        ScriptedModel(lambda: Script(no_investigation)),
    )
    assert escalation_reason(r) == "insufficient evidence without investigation"
    good = run_case(case_for(sc), session_for(sc.case_id, backends), ScriptedModel(ReferencePolicy))
    assert escalation_reason(good) is None


# --- Experiment runner ------------------------------------------------------------------------


def test_run_starts_only_with_full_per_run_budget():
    b = ModelBudget(max_calls=240, max_tokens=700_000)
    assert experiments.can_start_run(b)
    b.calls = 233
    assert not experiments.can_start_run(b)
    b.calls, b.tokens = 0, 690_000
    assert not experiments.can_start_run(b)


def test_exhausted_budget_skips_cases_without_partial_runs(monkeypatch):
    b = ModelBudget(max_calls=240, max_tokens=700_000)
    b.calls = 240
    result = experiments.run_config("C", experiments.scripted_factory, b)
    assert result["rows"] == [] and len(result["skipped_cases"]) == 6


def test_paid_experiments_require_confirmation():
    with pytest.raises(SystemExit, match="--confirm-paid"):
        experiments.main(["--configs", "C"])


def test_pareto_front():
    def s(cid, ok, tokens, p95):
        return {"config": cid, "task_success": ok, "tokens": tokens, "run_p95_s": p95}

    rows = [s("A", 6, 100, 50.0), s("B", 6, 200, 40.0), s("C", 5, 50, 30.0), s("D", 6, 300, 60.0)]
    assert sorted(experiments.pareto(rows)) == ["A", "B", "C"]


def test_scripted_configs_and_judging_pipeline(tmp_path):
    results = tmp_path / "phase7"
    experiments.main(["--scripted", "--configs", "A", "F", "--results-dir", str(results)])
    summaries, markdown = experiments.aggregate(results)
    assert [x["config"] for x in summaries] == ["A", "F"]
    assert all(x["task_success"] == 6 for x in summaries) and "Pareto front" in markdown
    experiment_judging.main(["--fake", "--results-dir", str(results)])
    judged = json.loads((tmp_path / "phase7-narrative-judging.json").read_text())
    assert set(judged["per_config"]) == {"A", "F"} and len(judged["verdicts"]) == 2 * 6 * 3


def test_paid_judging_requires_confirmation():
    with pytest.raises(SystemExit, match="--confirm-paid"):
        experiment_judging.main([])


def test_budget_stop_reasons_unchanged_for_single_agent(backends):
    loop = [ModelTurn(tool_calls=[call("search_controls", query="mfa")]) for _ in range(20)]
    sc = scenario("sc-mfa-full-current-v1")
    model = ScriptedModel(lambda: Script(loop))
    budget = RunBudget(max_tool_calls=3, max_reasoning_steps=20)
    r = run_case(case_for(sc), session_for(sc.case_id, backends), model, budget=budget)
    assert r.stop_reason is StopReason.BUDGET_TOOL_CALLS and r.fallback_used


def test_pareto_on_contract_complete_success():
    def s(cid, ok, complete, tokens, p95):
        return {"config": cid, "task_success": ok, "contract_complete": complete,
                "tokens": tokens, "run_p95_s": p95}  # fmt: skip

    rows = [s("A", 6, 4, 50, 30.0), s("D", 6, 6, 57, 11.0), s("F", 6, 6, 49, 41.0)]
    assert sorted(experiments.pareto(rows)) == ["A", "D", "F"]
    # A is still non-dominated on contract-complete success: cheaper than D, faster than F.
    assert sorted(experiments.pareto(rows, "contract_complete")) == ["A", "D", "F"]
    # Completeness as a hard constraint (as the report does) removes A.
    eligible = [r | {"n": 6} for r in rows if r["contract_complete"] == 6]
    assert sorted(experiments.pareto(eligible)) == ["D", "F"]


def test_v2_sequence_checks():
    from complianceguard.evals.agent_eval import recheck

    proactive = {"expected_status": "INSUFFICIENT_EVIDENCE",
                 "tool_sequence": ["collect_evidence:OK", "get_system_configuration:OK",
                                   "validate_evidence:OK"]}  # fmt: skip
    assert recheck(proactive)["investigated_if_insufficient"]  # config-before-validate counts
    no_rem = {"expected_status": "NOT_SATISFIED",
              "tool_sequence": ["validate_evidence:OK", "create_assessment_draft:OK"]}  # fmt: skip
    assert not recheck(no_rem)["remediation_if_not_satisfied"]

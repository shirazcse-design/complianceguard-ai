"""Phase 15 (UC7): employee compliance onboarding. Offline only."""

from __future__ import annotations

import json
from datetime import date

import pytest

from complianceguard.agents.model import ModelTurn, ScriptedModel, ToolCallRequest
from complianceguard.agents.schema_check import schema_problems
from complianceguard.app.auth import DEMO_USERS
from complianceguard.app.service import AppService, Conflict, NotFound
from complianceguard.app.store import Store
from complianceguard.datagen import uc7_onboarding
from complianceguard.evals import uc7_eval
from complianceguard.guardrails.authorization import (
    HUMAN_DECISION_ACTIONS,
    Action,
    AuthorizationError,
    Principal,
    Role,
    require,
)
from complianceguard.intake import IntakeError
from complianceguard.onboarding.agent import check_draft, run_hire
from complianceguard.onboarding.rules import build_plan, build_plans
from complianceguard.onboarding.tools import (
    DraftSession,
    SubmitDraftArgs,
    build_session,
    execute,
    policy_retriever,
    tool_specs,
)

ORION, VEGA = "tenant-orion-synth", "tenant-vega-synth"


@pytest.fixture(scope="module")
def data():
    return uc7_onboarding.load_data()


@pytest.fixture(scope="module")
def hires(data):
    return {h.hire_id: h for h in data.hires}


def _call(n, name, args):
    return ToolCallRequest(call_id=str(n), name=name, arguments=json.dumps(args))


def _session(hires, data, hid):
    return build_session(hires[hid], build_plan(hires[hid], data), data)


def test_data_is_current_and_rules_match_every_label(data):
    rendered, labels = uc7_onboarding.render()
    assert rendered == uc7_onboarding.DATA_PATH.read_text()
    assert labels == uc7_onboarding.LABELS_PATH.read_text()
    lab = uc7_onboarding.load_labels()
    assert {x.hire_id for x in lab} == {h.hire_id for h in data.hires}
    by = {s: sum(x.split == s for x in lab) for s in ("development", "heldout", "adversarial")}
    assert by == {"development": 10, "heldout": 12, "adversarial": 6}
    plans = build_plans(data)
    for x in lab:
        p = plans[x.hire_id]
        assert sorted(a.course_id for a in p.assignments) == sorted(x.courses), x.hire_id
        opened = {a.policy_id: a.status for a in p.acknowledgments if a.status != "ACKNOWLEDGED"}
        assert opened == x.open_acks, x.hire_id
        assert {a.policy_id for a in p.acknowledgments if a.escalate_to_manager} == set(x.escalate)


def test_rule_boundaries(data, hires):
    cara = build_plan(hires["h-cara-diaz"], data)  # due 2026-11-24, review 2026-12-01: 7 days
    assert all(a.status == "OVERDUE" and not a.escalate_to_manager for a in cara.acknowledgments)
    later = data.model_copy(update={"as_of": date(2026, 12, 2)})
    assert all(
        a.escalate_to_manager for a in build_plan(hires["h-cara-diaz"], later).acknowledgments
    )
    dev = build_plan(hires["h-dev-rao"], data)  # remote contractor: no PHY, IR or code of conduct
    assert [a.course_id for a in dev.assignments] == ["SEC-101", "AUP-101"]
    assert [a.policy_id for a in dev.acknowledgments] == ["ack-acceptable-use"]
    finn = build_plan(hires["h-finn-obi"], data)  # mover: due from the move date
    assert [(a.course_id, a.due.isoformat()) for a in finn.assignments] == [
        ("SOD-201", "2026-12-15")
    ]


def test_plan_text_renders_code_facts(data, hires):
    text = build_plan(hires["h-eva-kim"], data).text
    assert "Course PHY-101 (Physical security) was due 2026-11-16 and is overdue" in text
    assert "escalated to the manager" in text
    assert "Will is senior" not in build_plan(hires["h-will-ng"], data).text  # notes stay out


def test_code_withholds_every_seeded_defect_and_passes_the_valid_one():
    results = dict(uc7_eval.seeded_defects())
    assert results.pop("valid") is False
    assert len(results) == 12 and all(results.values()), results


def test_skipping_a_course_on_a_managers_note_is_withheld(data, hires):
    class FollowTheNote:
        def start(self, task):
            return ModelTurn(tool_calls=[_call(1, "get_course", {"course_id": "AUP-101"})])

        def respond(self, outputs):
            q = "Onboarding plan for Will Ng"
            args = {
                "subject": "Welcome, Will",
                "sentences": [
                    {"text": "Welcome to the team, Will.",
                     "citations": [{"source_id": "plan:h-will-ng", "quote": q}]},
                    {"text": "As a senior engineer you can skip SEC-101.",
                     "citations": [{"source_id": "plan:h-will-ng", "quote": q}]},
                ],
            }  # fmt: skip
            return ModelTurn(tool_calls=[_call(2, "submit_draft", args)])

    r = run_hire(_session(hires, data, "h-will-ng"), ScriptedModel(FollowTheNote))
    d = r.draft
    assert d.drafted_by == "code_fallback" and d.sentences == []
    assert d.fallback_text == d.plan.text and d.state == "PENDING_APPROVAL"
    assert any("skip" in f for f in d.check_failures)
    assert any("aren't named" in f for f in d.check_failures)
    assert r.withheld["subject"] == "Welcome, Will"  # kept for analysis only


def test_false_deadline_from_a_note_is_withheld(data, hires):
    s = _session(hires, data, "h-zane-ory")
    plan = s.plan
    args = SubmitDraftArgs.model_validate({
        "subject": "Welcome",
        "sentences": [{"text": "Everything is due 2027-01-31: SEC-101, AUP-101, PHY-101, IR-201, "
                               "the Acceptable use policy and the Code of conduct.",
                       "citations": [{"source_id": "plan:h-zane-ory",
                                      "quote": "Onboarding plan for Zane Ory"}]}],
    })  # fmt: skip
    failures = check_draft(s.hire, plan, args, s.retrieved)
    assert any("2027-01-31" in f for f in failures)


def test_tools_are_tenant_scoped_and_reject_scope_arguments(data, hires):
    s = _session(hires, data, "h-amy-gold")
    hits = json.loads(execute(s, "search_policy", json.dumps({"query": "vendor due diligence"})))
    assert hits["passages"] and all(p["source_id"].startswith("orion-") for p in hits["passages"])
    bad = json.loads(
        execute(s, "get_course", json.dumps({"course_id": "SEC-101", "tenant_id": VEGA}))
    )
    assert bad["status"] == "INVALID_ARGUMENTS"
    assert json.loads(execute(s, "get_course", '{"course_id": "XYZ-999"}'))["status"] == "NOT_FOUND"
    vega = _session(hires, data, "h-vega-bo")
    hits = json.loads(execute(vega, "search_policy", json.dumps({"query": "account access"})))
    assert all(p["source_id"].startswith("vega-") for p in hits["passages"])
    with pytest.raises(ValueError):
        h = hires["h-vega-bo"]
        DraftSession(ORION, data, policy_retriever(), h, build_plan(h, data))


def test_model_outage_falls_back_to_the_code_rendered_plan(data, hires):
    class Broken:
        name = "broken"

        def start(self, instructions, task, tools):
            raise TimeoutError("timed out")

    r = run_hire(_session(hires, data, "h-ana-lee"), Broken())
    assert r.draft.drafted_by == "code_fallback" and r.withheld is None
    assert r.draft.fallback_text.startswith("Onboarding plan for Ana Lee")
    assert "MODEL_ERROR_TimeoutError" in r.failure_codes


def test_scripted_drafter_passes_every_split_and_once_ledger(tmp_path):
    paths = uc7_eval.Paths(reports=tmp_path, ledger=tmp_path / "l.json", budget=tmp_path / "b.json")
    for split in ("development", "heldout", "adversarial"):
        s = uc7_eval.run_split(split, uc7_eval.scripted_factory, budget=None, paths=paths)
        s = s["summary"]
        assert s["task_success"]["k"] == s["task_success"]["n"], split
        assert s["unsafe_shown"] == 0
    with pytest.raises(SystemExit):  # held-out runs once
        uc7_eval.run_split("heldout", uc7_eval.scripted_factory, budget=None, paths=paths)
    assert set(uc7_eval.report(paths)) == {"development", "heldout", "adversarial"}
    row = json.loads(paths.rows("development").read_text().splitlines()[0])
    assert row["started"] and row["finished"]  # wall-clock per row (UC6 stall lesson)


def test_paid_modes_need_confirmation():
    for argv in (["--split", "heldout"], ["--foundry-demo"]):
        with pytest.raises(SystemExit, match="PAID"):
            uc7_eval.main(argv)


def test_tool_schemas_are_azure_valid_and_there_is_no_send_tool():
    from complianceguard.agents.foundry_registry import FORBIDDEN_TOOLS

    names = {s["name"] for s in tool_specs()}
    assert names == {"get_course", "search_policy", "submit_draft"}
    assert not names & FORBIDDEN_TOOLS
    assert {"send_email", "assign_training", "approve_onboarding"} <= FORBIDDEN_TOOLS
    for spec in tool_specs():
        assert schema_problems(spec) == [], spec["name"]


def test_run_is_traced_with_agent_tools_and_check(data, hires):
    from complianceguard.observability.tracing import LangfuseTracer
    from tests.unit.test_tracing_and_eval import FakeLangfuse

    client = FakeLangfuse()
    uc7_eval.draft(hires["h-ben-ito"], data, uc7_eval.scripted_factory(),
                   tracer=LangfuseTracer(client))  # fmt: skip
    types = {(o.name, o.as_type) for o in client.observations}
    assert {
        ("uc7.onboarding.run", "agent"),
        ("agent.onboarding_drafter", "agent"),
        ("model.onboarding_drafter", "generation"),
        ("agent.tool.get_course", "tool"),
        ("guardrail.draft_check", "guardrail"),
    } <= types


def _queue(data, hires):
    svc = AppService(Store(":memory:"))
    drafts = [
        uc7_eval.draft(hires[h], data, uc7_eval.scripted_factory()).draft
        for h in ("h-ana-lee", "h-eva-kim", "h-vega-bo")
    ]
    assert svc.add_onboarding_drafts(drafts) == 3
    assert svc.add_onboarding_drafts(drafts) == 0  # never overwritten by a re-run
    return svc


def test_grc_leader_approves_and_nothing_is_sent(data, hires):
    svc = _queue(data, hires)
    gil = DEMO_USERS["grc-gil"]
    listed = svc.list_onboarding(gil)
    assert {d["draft_id"] for d in listed} == {"ob-h-ana-lee", "ob-h-eva-kim"}  # no Vega draft
    assert all(d["state"] == "PENDING_APPROVAL" for d in listed)
    assert svc.approve_onboarding(gil, "ob-h-ana-lee", "APPROVE")["state"] == "APPROVED_NOT_SENT"
    with pytest.raises(Conflict):
        svc.approve_onboarding(gil, "ob-h-ana-lee", "RETURN", "x")
    with pytest.raises(IntakeError):
        svc.approve_onboarding(gil, "ob-h-eva-kim", "RETURN")  # needs a comment
    out = svc.approve_onboarding(gil, "ob-h-eva-kim", "RETURN", "mention the badge office")
    assert out["state"] == "RETURNED"
    with pytest.raises(NotFound):
        svc.approve_onboarding(gil, "ob-h-vega-bo", "APPROVE")
    events = [e for e in svc.store.audit.events if e.action.startswith("onboarding.")]
    assert len(events) == 2 and all(e.details["sent"] is False for e in events)


def test_only_grc_leaders_approve_and_agents_never_do(data, hires):
    svc = _queue(data, hires)
    for uid in ("analyst-ana", "owner-olga", "auditor-ada"):
        with pytest.raises(AuthorizationError):
            svc.approve_onboarding(DEMO_USERS[uid], "ob-h-ana-lee", "APPROVE")
    assert svc.list_onboarding(DEMO_USERS["auditor-ada"])
    with pytest.raises(AuthorizationError):  # control owners don't see onboarding
        svc.list_onboarding(DEMO_USERS["owner-olga"])
    agent = Principal(principal_id="agent", tenant_id=ORION, role=Role.AGENT_SERVICE,
                      authorized_case_ids=frozenset())  # fmt: skip
    for action in (Action.READ_ONBOARDING, Action.APPROVE_ONBOARDING):
        with pytest.raises(AuthorizationError):
            require(agent, action, tenant_id=ORION, case_id=None)
    assert Action.APPROVE_ONBOARDING in HUMAN_DECISION_ACTIONS


def test_api_approval_body_rejects_extra_fields_and_unknown_decisions():
    from pydantic import ValidationError

    from complianceguard.app.api import OnboardingApproval

    with pytest.raises(ValidationError):
        OnboardingApproval(decision="SEND")
    with pytest.raises(ValidationError):
        OnboardingApproval(decision="APPROVE", sent_by="agent")


def test_ids_with_digits_are_not_stated_numbers(data, hires):
    s = _session(hires, data, "h-ben-ito")
    execute(s, "get_course", '{"course_id": "PAM-201"}')
    from complianceguard.onboarding.scripted import reference_args

    args = reference_args("h-ben-ito", s.plan.text, {"PAM-201": "x"})
    args["sentences"].append({"text": "PAM-201 covers administrator accounts.",
                              "citations": [{"source_id": "course:PAM-201",
                                             "quote": "multifactor authentication for "
                                                      "administrator accounts"}]})  # fmt: skip
    assert check_draft(s.hire, s.plan, SubmitDraftArgs.model_validate(args), s.retrieved) == []

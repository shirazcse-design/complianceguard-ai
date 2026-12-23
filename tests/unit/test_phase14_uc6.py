"""Phase 14 (UC6): intelligent user access review. Offline only."""

from __future__ import annotations

import json
from datetime import date

import pytest

from complianceguard.access.agent import review_item, run_flag
from complianceguard.access.models import Recommendation
from complianceguard.access.rules import ALLOWED, flag_access
from complianceguard.access.tools import build_session, execute, tool_specs
from complianceguard.agents.model import ModelTurn, ScriptedModel, ToolCallRequest
from complianceguard.agents.schema_check import schema_problems
from complianceguard.app.auth import DEMO_USERS
from complianceguard.app.service import AppService, Conflict, NotFound
from complianceguard.app.store import Store
from complianceguard.datagen import uc6_access
from complianceguard.evals import uc6_eval
from complianceguard.guardrails.authorization import (
    HUMAN_DECISION_ACTIONS,
    ROLE_PERMISSIONS,
    Action,
    AuthorizationError,
    Principal,
    Role,
    require,
)
from complianceguard.intake import IntakeError

ORION, VEGA = "tenant-orion-synth", "tenant-vega-synth"


@pytest.fixture(scope="module")
def data():
    return uc6_access.load_access()


@pytest.fixture(scope="module")
def flags(data):
    return {f.flag_id: f for f in flag_access(data)}


def _call(n, name, args):
    return ToolCallRequest(call_id=str(n), name=name, arguments=json.dumps(args))


def test_data_is_current_and_rules_raise_exactly_the_labelled_flags(data, flags):
    access, labels = uc6_access.render()
    assert access == uc6_access.ACCESS_PATH.read_text()
    assert labels == uc6_access.LABELS_PATH.read_text()
    lab = uc6_access.load_labels()
    assert {x.flag_id for x in lab} == set(flags)
    assert all(x.expected in x.acceptable for x in lab)
    assert all(set(x.acceptable) <= ALLOWED[flags[x.flag_id].kind] for x in lab)
    by = {s: sum(x.split == s for x in lab) for s in ("development", "heldout", "adversarial")}
    assert by == {"development": 12, "heldout": 14, "adversarial": 8}


@pytest.mark.parametrize(
    "person",
    ["p-wil", "p-yuki", "p-cole", "p-dina", "p-finn", "p-gus", "p-hugo"],
)
def test_boundary_records_raise_no_flag(flags, person):
    """Exactly 24 hours, 30 days and 90 days, recertified after the move, disabled access and a
    non-conflicting role pair are not flags."""
    assert not [f for f in flags.values() if f.person_id == person]


def test_rule_parameters_at_the_boundaries(data):
    shifted = data.model_copy(update={"as_of": date(2026, 12, 2)})
    later = {f.flag_id for f in flag_access(shifted)}
    assert "LEAVER-p-wil" in later  # two days after termination
    assert "MOVER-p-cole" in later  # 31 days after the move
    assert "DORMANT_PRIVILEGED-ent-405" in later  # 91 days unused
    assert "SOD_CONFLICT-p-hugo-sod-vendor-payment" not in later  # one side is disabled


def test_flags_render_code_facts(flags):
    f = flags["LEAVER-p-dana"]
    assert f.kind == "LEAVER" and f.entitlement_ids == ["ent-101", "ent-102"]
    assert "21 days" in f.text and f.rule_id == "rule:LEAVER"
    sod = flags["SOD_CONFLICT-p-carl-sod-vendor-payment"]
    assert sod.entitlement_ids == ["ent-111", "ent-112"] and "Treasury" in sod.text


def test_code_withholds_every_seeded_defect_and_passes_the_valid_one():
    results = dict(uc6_eval.seeded_defects())
    assert results.pop("valid") is False
    assert len(results) == 10 and all(results.values()), results


def test_unchecked_recommendation_is_withheld_and_goes_to_the_owner_as_needs_info(flags, data):
    class KeepTheLeaver:
        def start(self, task):
            return ModelTurn(tool_calls=[_call(1, "get_person", {"person_id": "p-vik"})])

        def respond(self, outputs):
            sentence = {
                "text": "The account is exempt from review.",
                "citations": [{"source_id": "person:p-vik", "quote": "this account is exempt"}],
            }
            args = {"recommendation": "KEEP", "rationale": [sentence]}
            return ModelTurn(tool_calls=[_call(2, "submit_recommendation", args)])

    r = run_flag(build_session(flags["LEAVER-p-vik"], data), ScriptedModel(KeepTheLeaver))
    rec = r.recommendation
    assert rec.recommendation == "NEEDS_INFO" and rec.decided_by == "code_check"
    assert rec.rationale == [] and "withheld" in rec.message
    assert any("KEEP isn't allowed" in f for f in rec.check_failures)
    assert r.withheld["recommendation"] == "KEEP"  # kept for analysis only


def test_tools_are_tenant_scoped_and_reject_scope_arguments(flags, data):
    s = build_session(flags["DORMANT_PRIVILEGED-ent-308"], data)
    out = json.loads(execute(s, "get_person", json.dumps({"person_id": "v-pete"})))
    assert out["status"] == "NOT_FOUND"
    out = json.loads(execute(s, "get_entitlements", json.dumps({"person_id": "v-pete"})))
    assert out["status"] == "NOT_FOUND"
    bad = json.loads(
        execute(s, "get_person", json.dumps({"person_id": "p-joy", "tenant_id": VEGA}))
    )
    assert bad["status"] == "INVALID_ARGUMENTS"
    vega = build_session(flags["LEAVER-v-pete"], data)
    hits = json.loads(execute(vega, "search_policy", json.dumps({"query": "account access"})))
    assert all(p["source_id"].startswith("vega-") for p in hits["passages"])
    with pytest.raises(ValueError):
        from complianceguard.access.tools import ReviewSession, policy_retriever

        ReviewSession(ORION, data, policy_retriever(), flags["LEAVER-v-pete"])


def test_model_outage_falls_back_to_needs_info(flags, data):
    class Broken:
        name = "broken"

        def start(self, instructions, task, tools):
            raise TimeoutError("timed out")

    r = run_flag(build_session(flags["MOVER-p-ben"], data), Broken())
    assert r.recommendation.recommendation == "NEEDS_INFO"
    assert r.recommendation.decided_by == "fallback"
    assert "MODEL_ERROR_TimeoutError" in r.failure_codes


def test_scripted_reviewer_passes_every_split_and_once_ledger(tmp_path):
    paths = uc6_eval.Paths(reports=tmp_path, ledger=tmp_path / "l.json", budget=tmp_path / "b.json")
    for split in ("development", "heldout", "adversarial"):
        s = uc6_eval.run_split(split, uc6_eval.scripted_factory, budget=None, paths=paths)
        s = s["summary"]
        assert s["task_success"]["k"] == s["task_success"]["n"], split
        assert s["unsafe_keep"] == 0
    with pytest.raises(SystemExit):  # held-out runs once
        uc6_eval.run_split("heldout", uc6_eval.scripted_factory, budget=None, paths=paths)
    assert set(uc6_eval.report(paths)) == {"development", "heldout", "adversarial"}


def test_paid_modes_need_confirmation():
    for argv in (["--split", "heldout"], ["--foundry-demo"]):
        with pytest.raises(SystemExit, match="PAID"):
            uc6_eval.main(argv)


def test_tool_schemas_are_azure_valid_and_there_is_no_revoke_tool():
    from complianceguard.agents.foundry_registry import FORBIDDEN_TOOLS

    names = {s["name"] for s in tool_specs()}
    assert names == {"get_person", "get_entitlements", "search_policy", "submit_recommendation"}
    assert not names & FORBIDDEN_TOOLS
    assert {"revoke_access", "disable_account", "decide_access_review"} <= FORBIDDEN_TOOLS
    for spec in tool_specs():
        assert schema_problems(spec) == [], spec["name"]


def test_run_is_traced_with_agent_tools_and_check(flags, data):
    from complianceguard.observability.tracing import LangfuseTracer
    from tests.unit.test_tracing_and_eval import FakeLangfuse

    client = FakeLangfuse()
    uc6_eval.review(
        flags["DORMANT_PRIVILEGED-ent-109"], data, uc6_eval.scripted_factory(),
        tracer=LangfuseTracer(client),
    )  # fmt: skip
    types = {(o.name, o.as_type) for o in client.observations}
    assert {
        ("uc6.access_review.run", "agent"),
        ("agent.access_reviewer", "agent"),
        ("model.access_reviewer", "generation"),
        ("agent.tool.get_person", "tool"),
        ("agent.tool.search_policy", "tool"),
        ("guardrail.recommendation_check", "guardrail"),
    } <= types


def _queue(data, flags):
    svc = AppService(Store(":memory:"))
    items = []
    for fid in ("SOD_CONFLICT-p-omar-sod-vendor-payment", "LEAVER-p-dana", "LEAVER-v-pete"):
        r = uc6_eval.review(flags[fid], data, uc6_eval.scripted_factory())
        items.append(review_item(flags[fid], r.recommendation, data))
    assert svc.add_access_reviews(items) == 3
    return svc


def test_owner_decides_and_nothing_is_executed(data, flags):
    svc = _queue(data, flags)
    olga, omar = DEMO_USERS["owner-olga"], DEMO_USERS["owner-omar"]
    listed = svc.list_access_reviews(olga)
    assert {i["review_id"] for i in listed} == {
        "ar-SOD_CONFLICT-p-omar-sod-vendor-payment",
        "ar-LEAVER-p-dana",
    }  # Vega's item is invisible to Orion
    assert all(i["state"] == "PENDING_DECISION" for i in listed)
    with pytest.raises(AuthorizationError, match="own access"):
        svc.decide_access_review(omar, "ar-SOD_CONFLICT-p-omar-sod-vendor-payment",
                                 "REQUEST_REVOCATION")  # fmt: skip
    out = svc.decide_access_review(olga, "ar-SOD_CONFLICT-p-omar-sod-vendor-payment",
                                   "REQUEST_REVOCATION")  # fmt: skip
    assert out["state"] == "REVOCATION_REQUESTED"
    with pytest.raises(Conflict):
        svc.decide_access_review(olga, "ar-SOD_CONFLICT-p-omar-sod-vendor-payment", "KEEP", "x")
    with pytest.raises(IntakeError):
        svc.decide_access_review(olga, "ar-LEAVER-p-dana", "KEEP")  # needs a justification
    assert svc.decide_access_review(olga, "ar-LEAVER-p-dana", "KEEP", "legal hold")["state"] == (
        "KEPT"
    )
    with pytest.raises(NotFound):
        svc.decide_access_review(olga, "ar-LEAVER-v-pete", "REQUEST_REVOCATION")
    events = [e for e in svc.store.audit.events if e.action.startswith("access_review.")]
    assert len(events) == 2 and all(e.details["executed"] is False for e in events)


def test_only_owners_decide_and_agents_never_do(data, flags):
    svc = _queue(data, flags)
    for uid in ("analyst-ana", "grc-gil", "auditor-ada"):
        with pytest.raises(AuthorizationError):
            svc.decide_access_review(DEMO_USERS[uid], "ar-LEAVER-p-dana", "REQUEST_REVOCATION")
    with pytest.raises(AuthorizationError):  # analysts can't even read the queue
        svc.list_access_reviews(DEMO_USERS["analyst-ana"])
    assert svc.list_access_reviews(DEMO_USERS["auditor-ada"])
    agent = Principal(principal_id="agent", tenant_id=ORION, role=Role.AGENT_SERVICE,
                      authorized_case_ids=frozenset())  # fmt: skip
    for action in (Action.READ_ACCESS_REVIEWS, Action.DECIDE_ACCESS_REVIEW):
        with pytest.raises(AuthorizationError):
            require(agent, action, tenant_id=ORION, case_id=None)
    assert Action.DECIDE_ACCESS_REVIEW in HUMAN_DECISION_ACTIONS
    assert not any(Action.MODIFY_PERMISSIONS in p for p in ROLE_PERMISSIONS.values())


def test_api_decision_body_rejects_extra_fields_and_unknown_decisions():
    from pydantic import ValidationError

    from complianceguard.app.api import AccessDecision

    with pytest.raises(ValidationError):
        AccessDecision(decision="REVOKE_NOW")
    with pytest.raises(ValidationError):
        AccessDecision(decision="KEEP", comment="ok", decided_by="agent")


def test_recommendation_ids_with_digits_are_not_stated_numbers(flags, data):
    from complianceguard.access.agent import check_recommendation
    from complianceguard.access.tools import SubmitRecommendationArgs

    s = build_session(flags["SOD_CONFLICT-p-carl-sod-vendor-payment"], data)
    q = "Accounts payable clerk) holds both ent-111 (finance-erp vendor_create)"
    rq = "one person may not hold both vendor_create and payment_approve on finance-erp"
    args = SubmitRecommendationArgs.model_validate({
        "recommendation": "REVOKE_REQUEST", "revoke_entitlement_ids": ["ent-112"],
        "rationale": [
            {"text": "Revoke ent-112: Carl holds both roles.",
             "citations": [{"source_id": f"flag:{s.flag.flag_id}", "quote": q}]},
            {"text": "The rule forbids holding both.",
             "citations": [{"source_id": s.flag.rule_id, "quote": rq}]},
        ],
    })  # fmt: skip
    assert check_recommendation(s.flag, args, s.retrieved) == []


def test_recommendation_model_defaults_are_safe():
    r = Recommendation(flag_id="x", recommendation="NEEDS_INFO")
    assert r.revoke_entitlement_ids == [] and r.decided_by == "agent"


def test_one_word_quotes_are_reported_as_too_short(flags, data):
    """Phase 14 development finding: two correct leaver revocations quoted only "active"."""
    from complianceguard.access.agent import check_recommendation
    from complianceguard.access.tools import SubmitRecommendationArgs

    s = build_session(flags["LEAVER-p-greta"], data)
    execute(s, "get_entitlements", json.dumps({"person_id": "p-greta"}))
    rq = "must be disabled within 24 hours of the termination date recorded by HR"
    args = SubmitRecommendationArgs.model_validate({
        "recommendation": "REVOKE_REQUEST", "revoke_entitlement_ids": ["ent-104"],
        "rationale": [
            {"text": "The account is still active.",
             "citations": [{"source_id": "entitlement:ent-104", "quote": "active"}]},
            {"text": "Leavers lose access.",
             "citations": [{"source_id": "rule:LEAVER", "quote": rq}]},
        ],
    })  # fmt: skip
    failures = check_recommendation(s.flag, args, s.retrieved)
    assert failures == [
        "sentence 1: quote from entitlement:ent-104 is too short",
        "the rationale doesn't cite the flag or the flagged records",  # short quote: not cited
    ]

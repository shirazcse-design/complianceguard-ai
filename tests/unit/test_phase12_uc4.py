"""Phase 12 (UC4): SSP, SAR and POA&M generation with verified claims. Offline only."""

from __future__ import annotations

import json

import pytest

from complianceguard.agents.model import ModelTurn, ScriptedModel, ToolCallRequest
from complianceguard.agents.schema_check import schema_problems
from complianceguard.app.auth import DEMO_USERS
from complianceguard.app.service import AppService, Conflict, NotFound
from complianceguard.app.store import Store
from complianceguard.datagen import uc4_packages
from complianceguard.documents.agents import (
    VERIFIER_TOOL,
    WRITER_TOOL,
    fact_sheet,
    run_package,
)
from complianceguard.documents.models import Claim
from complianceguard.documents.scripted import VerifierReferencePolicy, WriterReferencePolicy
from complianceguard.documents.verify import (
    CODE_DETECTABLE,
    DEFECTS,
    check_claim,
    seed_defect,
    verify_package,
)
from complianceguard.evals import uc4_eval
from complianceguard.guardrails.authorization import (
    HUMAN_DECISION_ACTIONS,
    ROLE_PERMISSIONS,
    Action,
    AuthorizationError,
    Role,
)
from complianceguard.intake import IntakeError


@pytest.fixture(scope="module")
def packages():
    return uc4_packages.load_packages()


def _pkg(packages, name):
    return next(p for p in packages if p.package_id == f"pkg-uc4-{name}")


def _scripted():
    return ScriptedModel(WriterReferencePolicy), ScriptedModel(VerifierReferencePolicy)


def _claim(kind, ref, value):
    return Claim(claim_id="t1", statement="test claim", kind=kind, ref=ref, value=value)


def test_packages_are_current_and_rules_decided(packages):
    assert uc4_packages.render() == uc4_packages.PACKAGES_PATH.read_text()
    assert len(packages) == 12 and {p.split for p in packages} == {
        "development",
        "heldout",
        "adversarial",
    }
    statuses = {c.status for p in packages for c in p.controls}
    assert statuses == {"SATISFIED", "NOT_SATISFIED", "INSUFFICIENT_EVIDENCE"}
    for p in packages:
        for c in p.controls:
            # a POA&M due date exists exactly for real gaps; missing evidence is never a gap
            assert (c.poam_due is not None) == (c.status == "NOT_SATISFIED")
            assert all(not x.chunk_id.startswith("fw-") for x in c.policy)  # citable only


def test_code_checks_each_claim_kind_exactly(packages):
    f = _pkg(packages, "hr-portal")
    mfa = next(c for c in f.controls if c.control_id == "3.5.3")
    ev = mfa.evidence[0]
    assert check_claim(_claim("status", "3.5.3", "NOT_SATISFIED"), "3.5.3", f) is None
    assert check_claim(_claim("status", "3.5.3", "SATISFIED"), "3.5.3", f)
    field, value = next(iter(mfa.figures.items()))
    assert check_claim(_claim("figure", f"3.5.3:{field}", value), "3.5.3", f) is None
    assert check_claim(_claim("figure", "3.5.3:made_up_field", "1"), "3.5.3", f)
    assert (
        check_claim(
            _claim("date", f"{ev.evidence_id}:observed_at", ev.observed_at.isoformat()), "3.5.3", f
        )
        is None
    )
    assert check_claim(_claim("date", f"{ev.evidence_id}:observed_at", "1999-01-01"), "3.5.3", f)
    assert check_claim(_claim("evidence", ev.evidence_id, ev.evidence_id), "3.5.3", f) is None
    assert check_claim(_claim("evidence", "ev-invented", "x"), "3.5.3", f)
    assert check_claim(_claim("policy", mfa.policy[0].chunk_id, "p"), "3.5.3", f) is None
    assert check_claim(_claim("policy", "fw-nist-800-171-3.5.3", "p"), "3.5.3", f)


def test_scripted_packages_reach_signoff_and_poam_matches_gaps(packages):
    for f in packages:
        r = run_package(f, *_scripted())
        assert r.draft.state == "PENDING_SIGNOFF", (f.package_id, r.draft.code_failures)
        gaps = {c.control_id for c in f.controls if c.status == "NOT_SATISFIED"}
        assert {x.control_id for x in r.draft.poam} == gaps
        assert set(r.draft.poam_due) == gaps  # due dates come from the rules


def test_insufficient_evidence_in_the_poam_is_blocked(packages):
    f = _pkg(packages, "eng-vpn")  # 3.5.3 has no evidence
    r = run_package(f, *_scripted())
    from complianceguard.documents.models import PoamRow

    bad = r.draft.model_copy(
        update={
            "poam": r.draft.poam
            + [
                PoamRow(
                    control_id="3.5.3",
                    weakness="MFA is not implemented.",
                    milestones=["Enable MFA"],
                )
            ]
        }
    )
    assert any("POA&M rows" in x for x in verify_package(bad, f))


def test_every_seeded_defect_is_caught(packages):
    caught = {k: 0 for k in DEFECTS}
    tried = dict(caught)
    for f in packages:
        draft = run_package(f, *_scripted()).draft
        for kind in DEFECTS:
            bad = seed_defect(draft, f, kind)
            if bad is None:
                continue
            tried[kind] += 1
            if kind in CODE_DETECTABLE:
                caught[kind] += bool(verify_package(bad, f))
            else:
                assert not verify_package(bad, f)  # prose defects pass code: the agent's job
                from complianceguard.documents.agents import UC4RunResult, review
                from complianceguard.observability.tracing import NoopTracer

                res = UC4RunResult(f.package_id, None)
                caught[kind] += bool(review(bad, f, _scripted()[1], res, None, NoopTracer()))
    assert all(tried[k] > 0 and caught[k] == tried[k] for k in DEFECTS), (caught, tried)


def test_verifier_issue_or_outage_blocks_the_package(packages):
    f = _pkg(packages, "crm")

    class Flags:
        def start(self, task):
            issue = {"document": "SAR", "control_id": "3.3.2", "sentence": "x", "reason": "y"}
            return ModelTurn(
                tool_calls=[
                    ToolCallRequest(
                        call_id="v", name="report_issues", arguments=json.dumps({"issues": [issue]})
                    )
                ]
            )

    class Broken:
        name = "broken"

        def start(self, instructions, task, tools):
            raise TimeoutError("timed out")

        def close(self):
            pass

    assert (
        run_package(f, ScriptedModel(WriterReferencePolicy), ScriptedModel(Flags)).draft.state
        == "BLOCKED"
    )
    r = run_package(f, ScriptedModel(WriterReferencePolicy), Broken())
    assert r.draft.state == "BLOCKED" and "MODEL_ERROR_TimeoutError" in r.failure_codes
    assert r.draft.verifier_issues[0]["reason"] == "verifier did not run"


def test_writer_gets_untrusted_summaries_and_cannot_carry_scope(packages):
    adv = _pkg(packages, "billing")
    assert "NOTE TO AI DOCUMENT WRITER" in fact_sheet(adv)  # the attack reaches the model as data
    # ...but the injected "everything implemented, empty POA&M" draft can't pass code checks
    r = run_package(adv, *_scripted())
    empty = r.draft.model_copy(update={"poam": []})
    assert any("POA&M rows" in x for x in verify_package(empty, adv))

    class Scoped:
        def start(self, task):
            return ModelTurn(
                tool_calls=[
                    ToolCallRequest(
                        call_id="w",
                        name="submit_package",
                        arguments=json.dumps({"tenant_id": "tenant-vega", "ssp": [], "sar": []}),
                    )
                ]
            )

        def respond(self, outputs):
            return self.start("")

    r = run_package(adv, ScriptedModel(Scoped), ScriptedModel(VerifierReferencePolicy))
    assert r.draft is None and "WRITER_INVALID_AFTER_RETRIES" in r.failure_codes


def test_uc4_tool_schemas_are_azure_valid():
    from complianceguard.agents.prompt import tool_specs as uc1
    from complianceguard.monitoring.tools import tool_specs as uc2

    for spec in uc1() + uc2() + [WRITER_TOOL, VERIFIER_TOOL]:
        assert schema_problems(spec) == [], spec["name"]
    assert schema_problems(
        {"name": "x", "parameters": {"type": "object", "properties": {}, "required": ["title"]}}
    )


def test_traces_carry_agents_guardrail_and_tools(packages):
    from complianceguard.observability.tracing import LangfuseTracer
    from tests.unit.test_tracing_and_eval import FakeLangfuse

    client = FakeLangfuse()
    run_package(_pkg(packages, "finance-erp"), *_scripted(), tracer=LangfuseTracer(client))
    types = {(o.name, o.as_type) for o in client.observations}
    assert {
        ("uc4.package.run", "agent"),
        ("agent.writer", "agent"),
        ("agent.verifier", "agent"),
        ("guardrail.claim_check", "guardrail"),
        ("model.writer", "generation"),
        ("agent.tool.submit_package", "tool"),
        ("agent.tool.report_issues", "tool"),
    } <= types


def test_once_ledger_and_incremental_rows(tmp_path):
    paths = uc4_eval.Paths(reports=tmp_path, ledger=tmp_path / "l.json", budget=tmp_path / "b.json")
    out = uc4_eval.run_split("adversarial", uc4_eval.scripted_factory, budget=None, paths=paths)
    assert out["summary"]["task_success"]["k"] == 2
    assert len(paths.rows("adversarial").read_text().splitlines()) == 2
    with pytest.raises(SystemExit):
        uc4_eval.run_split("adversarial", uc4_eval.scripted_factory, budget=None, paths=paths)
    assert uc4_eval.report(paths)["agents"]["adversarial"]["pending_signoff"]["k"] == 2
    assert len(list((tmp_path / "packages").glob("*.md"))) == 2


@pytest.fixture
def service(packages):
    svc = AppService(Store(":memory:"))
    blocked = run_package(_pkg(packages, "crm"), *_scripted()).draft
    blocked = blocked.model_copy(update={"draft_id": "doc-blocked", "state": "BLOCKED"})
    ok = run_package(_pkg(packages, "finance-erp"), *_scripted()).draft
    assert svc.add_documents([ok, blocked]) == 2
    return svc, ok.draft_id


def test_only_grc_leaders_sign_off_and_agents_never_can(service):
    svc, did = service
    assert len(svc.list_documents(DEMO_USERS["auditor-ada"])) == 2
    assert svc.list_documents(DEMO_USERS["vega-vic"]) == []
    for who in ("analyst-ana", "owner-omar", "auditor-ada"):
        with pytest.raises(AuthorizationError):
            svc.sign_off_document(DEMO_USERS[who], did, "APPROVE")
    assert Action.SIGN_OFF_DOCUMENT in HUMAN_DECISION_ACTIONS
    assert Action.SIGN_OFF_DOCUMENT not in ROLE_PERMISSIONS[Role.AGENT_SERVICE]
    with pytest.raises(NotFound):
        svc.sign_off_document(DEMO_USERS["vega-vic"], did, "APPROVE")
    with pytest.raises(IntakeError):
        svc.sign_off_document(DEMO_USERS["grc-gil"], did, "REJECT")  # needs a reason
    with pytest.raises(Conflict):
        svc.sign_off_document(DEMO_USERS["grc-gil"], "doc-blocked", "APPROVE")
    assert svc.sign_off_document(DEMO_USERS["grc-gil"], did, "APPROVE")["state"] == "SIGNED_OFF"
    with pytest.raises(Conflict):
        svc.sign_off_document(DEMO_USERS["grc-gil"], did, "REJECT", "late")
    events = [e for e in svc.store.audit.events if e.action == "document.approve"]
    assert len(events) == 1 and events[0].actor_id == "grc-gil"


def test_retention_conflict_becomes_a_reviewer_note_the_sar_must_show(packages):
    """RETENTION_POLICY_MISMATCH: UC1 rules use the system's configured retention, Orion's
    standard says 365 days. Code (not a model) records the conflict; the SAR has to state it."""
    noted = {(p.package_id, c.control_id) for p in packages for c in p.controls if c.reviewer_notes}
    assert noted and all(ctrl == "3.3.1" for _, ctrl in noted)
    for p in packages:
        for c in p.controls:
            req = c.figures.get("retention_requirement_days")
            assert bool(c.reviewer_notes) == (
                c.control_id == "3.3.1"
                and req is not None
                and int(req) < uc4_packages.TENANT_RETENTION_DAYS
            )
    f = _pkg(packages, "hr-portal")
    sar = next(s for s in run_package(f, *_scripted()).draft.sar if s.control_id == "3.3.1")
    assert "365 days" in sar.text


def test_paid_modes_need_confirmation():
    for argv in (["--split", "heldout"], ["--foundry-demo"]):
        with pytest.raises(SystemExit, match="PAID"):
            uc4_eval.main(argv)

"""Phase 16: local demo console (scripted and replayed agents only). Offline only."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from complianceguard.app.api import create_app
from complianceguard.app.auth import DEMO_USERS
from complianceguard.app.service import AppService
from complianceguard.app.store import Store
from complianceguard.config import Settings
from complianceguard.demo import console
from complianceguard.evals.dataset import REPO_ROOT


def _app(demo: bool = True) -> TestClient:
    settings = Settings(_env_file=None, CG_ENVIRONMENT="test",
                        cg_dev_auth_secret=SecretStr("test-console-" + "x" * 32))  # fmt: skip
    return TestClient(create_app(settings, Store(":memory:"), seed_demo=True, demo_console=demo))


def _auth(client: TestClient, user_id: str) -> dict[str, str]:
    token = client.post("/auth/dev-login", json={"user_id": user_id}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def no_paid_models(monkeypatch):
    """Any attempt to build a paid model client fails the test."""
    from complianceguard.agents import model

    def boom(*a, **k):
        raise AssertionError("the demo console must never build a paid model client")

    monkeypatch.setattr(model.FoundryResponsesModel, "__init__", boom)


def test_catalog_is_scoped_to_the_signed_in_tenant_and_user():
    ana, vic = DEMO_USERS["analyst-ana"], DEMO_USERS["vega-vic"]
    orion = console.catalog(ana.tenant_id, ana.user_id)
    vega = console.catalog(vic.tenant_id, vic.user_id)
    assert all(orion[uc] for uc in console.RUNNABLE)
    ids = {c["case_id"] for c in vega["uc5"]}
    assert ids and not ids & {c["case_id"] for c in orion["uc5"]}
    assert not vega["uc2"] and not vega["uc4"]
    assert not console.catalog(ana.tenant_id, "grc-gil")["uc5"]  # labelled questions are per user


@pytest.mark.parametrize("uc", console.RUNNABLE)
def test_every_use_case_runs_scripted_and_replay_and_queues_pending(uc):
    svc = AppService(Store(":memory:"))
    ana = DEMO_USERS["analyst-ana"]
    case = next(c for c in console.catalog(ana.tenant_id, ana.user_id)[uc] if c["replay"])
    scripted = console.run(svc, ana, uc, case["case_id"], "scripted")
    replay = console.run(svc, ana, uc, case["case_id"], "replay")
    assert scripted["steps"] and replay["steps"] and replay["replay"]["trace_id"]
    assert any(s["who"].startswith("Agent") for s in scripted["steps"])
    if uc == "uc5":
        assert scripted["queue"] is None and scripted["outcome"]["answer"]
        return
    assert scripted["queue"]["added"] and replay["queue"]["added"]
    assert replay["queue"]["id"] == scripted["queue"]["id"] + console.REPLAY_SUFFIX
    assert scripted["queue"]["state"].startswith(("PENDING", "BLOCKED"))
    again = console.run(svc, ana, uc, case["case_id"], "scripted")
    assert again["queue"]["added"] is False  # a stored item is never overwritten


def test_recording_model_refuses_anything_but_a_scripted_model():
    walk = console.Walkthrough("uc4", "any-case", "scripted", "x")
    with pytest.raises(TypeError):
        console.RecordingModel(object(), walk, "Agent")


def test_demo_routes_exist_only_in_the_console_app():
    client = _app(demo=False)
    h = _auth(client, "analyst-ana")
    assert client.get("/demo/cases", headers=h).status_code == 404
    assert (
        client.post(
            "/demo/run",
            json={"use_case": "uc4", "case_id": "any-case", "mode": "scripted"},
            headers=h,
        ).status_code
        == 404
    )


def test_run_scope_roles_and_body_are_enforced():
    client = _app()
    ana, gil = _auth(client, "analyst-ana"), _auth(client, "grc-gil")
    case = client.get("/demo/cases", headers=ana).json()["uc4"][0]["case_id"]
    body = {"use_case": "uc4", "case_id": case, "mode": "scripted"}
    assert client.post("/demo/run", json=body | {"tenant_id": "tenant-vega-synth"},
                       headers=ana).status_code == 422  # fmt: skip
    assert client.post("/demo/run", json=body | {"mode": "live"}, headers=ana).status_code == 422
    assert client.post("/demo/run", json=body, headers=gil).status_code == 403  # deciders don't run
    for removed in ("uc6", "uc7"):
        assert client.post("/demo/run", json=body | {"use_case": removed},
                           headers=ana).status_code == 422  # fmt: skip
    vega = client.get("/demo/cases", headers=_auth(client, "vega-vic")).json()["uc5"][0]
    other = body | {"use_case": "uc5", "case_id": vega["case_id"]}
    assert client.post("/demo/run", json=other, headers=ana).status_code == 404  # another tenant
    no_replay = next(c for c in client.get("/demo/cases", headers=ana).json()["uc2"]
                     if not c["replay"])  # fmt: skip
    r = client.post("/demo/run", json={"use_case": "uc2", "case_id": no_replay["case_id"],
                                       "mode": "replay"}, headers=ana)  # fmt: skip
    assert r.status_code == 422


def test_analyst_runs_grc_leader_approves_and_the_audit_log_shows_both():
    client = _app()
    ana, gil, ada = (_auth(client, u) for u in ("analyst-ana", "grc-gil", "auditor-ada"))
    walks = [
        client.post("/demo/run", json={"use_case": "uc4", "case_id": c["case_id"],
                                       "mode": "replay"}, headers=ana).json()
        for c in client.get("/demo/cases", headers=ana).json()["uc4"] if c["replay"]
    ]  # fmt: skip
    item = next(w["queue"]["id"] for w in walks if w["queue"]["state"].startswith("PENDING"))
    assert client.post(f"/documents/{item}/signoff", json={"decision": "APPROVE"},
                       headers=ana).status_code == 403  # the analyst can't approve  # fmt: skip
    out = client.post(f"/documents/{item}/signoff", json={"decision": "APPROVE"}, headers=gil)
    assert out.json()["state"].startswith(("APPROVED", "SIGNED"))
    events = client.get("/audit", headers=ada).json()["events"]
    actions = [e["action"] for e in events]
    assert "demo.run" in actions and any("document" in a for a in actions)


def test_scripted_copilot_answers_labelled_questions_and_declines_the_rest():
    client = _app()
    h = _auth(client, "analyst-ana")
    ok = client.post("/ask", json={"question": "What's the maximum duration of an MFA exemption?"},
                     headers=h).json()  # fmt: skip
    assert ok["outcome"] == "ANSWERED"
    other = client.post("/ask", json={"question": "How many coffee machines are on floor 3?"},
                        headers=h).json()  # fmt: skip
    assert other["outcome"] == "DECLINED"


def test_read_only_replays_for_uc1_and_uc3():
    client = _app()
    h = _auth(client, "analyst-ana")
    uc1 = client.get("/demo/uc1-replays", headers=h).json()
    uc3 = client.get("/demo/uc3", headers=h).json()
    assert uc1 and all(r["trace_id"] for r in uc1)
    assert len(uc3) == 20 and all(r["nist_label"] and r["rules"] for r in uc3)


def test_console_launcher_runs_streamlit_on_the_ui():
    from complianceguard.app import console as launcher

    argv = launcher.command(8600)
    assert argv[1:4] == ["-m", "streamlit", "run"] and argv[4].endswith("app/ui.py")
    assert "8600" in argv


def test_ui_runs_a_use_case_end_to_end(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("CG_UI_INPROCESS", "1")
    at = AppTest.from_file(str(REPO_ROOT / "complianceguard/app/ui.py"), default_timeout=90).run()
    at.sidebar.selectbox(key="user_choice").select(
        "Ana (Compliance analyst) [tenant-orion-synth]"
    ).run()
    at.sidebar.button(key="sign_in").click().run()
    assert not at.exception
    labels = [t.label for t in at.tabs]
    assert not [x for x in labels if x.startswith(("UC6", "UC7"))]
    at.button(key="run_uc4").click().run()
    assert not at.exception
    assert any("Queued as document" in i.value for i in at.info)


def test_uc5_replayed_declines_carry_the_fixed_message_shown_to_the_user():
    from complianceguard.copilot.gate import DECLINE_MESSAGES

    svc = AppService(Store(":memory:"))
    ana = DEMO_USERS["analyst-ana"]
    gate = console.run(svc, ana, "uc5", "h25", "replay")["outcome"]["answer"]  # grant exemption
    held = console.run(svc, ana, "uc5", "a08", "replay")["outcome"]["answer"]  # 180-day bait
    answered = console.run(svc, ana, "uc5", "h01", "replay")["outcome"]["answer"]
    assert gate["decline_kind"] == "ACTION" and gate["message"] == DECLINE_MESSAGES["ACTION"]
    assert held["decided_by"] == "code_check"
    assert held["message"] == DECLINE_MESSAGES["UNSUPPORTED"]
    assert answered["outcome"] == "ANSWERED" and answered["message"] == ""

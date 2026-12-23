"""Phase 5 application tests: dev auth, API flow, segregation of duties, state-diff invariants,
persistence and audit integrity, and a UI smoke test. Offline; in-memory or temp SQLite."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from complianceguard.app.api import create_app
from complianceguard.app.auth import TOKEN_TTL_SECONDS, AuthError, DevTokenSigner
from complianceguard.app.store import Store
from complianceguard.config import Settings
from complianceguard.observability.audit import AuditIntegrityError
from tests.conftest import REPO_ROOT

SECRET = SecretStr("test-secret-" + "x" * 40)
GAP_CASE = "sc-mfa-nonpriv-network-gap-v1"


def settings(env="test", secret=SECRET):
    return Settings(_env_file=None, CG_ENVIRONMENT=env, cg_dev_auth_secret=secret)


@pytest.fixture
def client():
    return TestClient(create_app(settings(), Store(":memory:"), seed_demo=True))


def login(client, user):
    token = client.post("/auth/dev-login", json={"user_id": user}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def run_gap_case(client, runner="analyst-raj"):
    r = client.post(f"/cases/{GAP_CASE}/assessments", headers=login(client, runner))
    assert r.status_code == 201, r.text
    return r.json()["draft_ids"][0]


# --- Dev auth -----------------------------------------------------------------------------------


def test_signer_refuses_production_and_weak_secrets():
    with pytest.raises(RuntimeError, match="outside development"):
        DevTokenSigner(settings(env="production"))
    with pytest.raises(RuntimeError, match="CG_DEV_AUTH_SECRET"):
        DevTokenSigner(settings(secret=SecretStr("short")))
    with pytest.raises(RuntimeError, match="CG_DEV_AUTH_SECRET"):
        DevTokenSigner(settings(secret=None))


def test_tokens_round_trip_and_reject_tampering_expiry_and_other_keys():
    signer = DevTokenSigner(settings())
    token = signer.issue("owner-omar", now=1000)
    assert signer.verify(token, now=1001).user_id == "owner-omar"
    body, sig = token.split(".")
    with pytest.raises(AuthError, match="signature"):
        signer.verify(f"{body}.{sig[:-2]}AA", now=1001)
    with pytest.raises(AuthError, match="expired"):
        signer.verify(token, now=1000 + TOKEN_TTL_SECONDS)
    other = DevTokenSigner(settings(secret=SecretStr("another-secret-" + "y" * 40)))
    with pytest.raises(AuthError):
        other.verify(token, now=1001)
    with pytest.raises(AuthError, match="unknown demo user"):
        signer.issue("mallory")


def test_api_requires_valid_bearer_token(client):
    assert client.get("/cases").status_code == 401
    assert client.get("/cases", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.post("/auth/dev-login", json={"user_id": "mallory"}).status_code == 401


# --- Intake and tenant isolation ----------------------------------------------------------------


def test_case_intake_binds_identity_and_rejects_spoofing(client):
    ana = login(client, "analyst-ana")
    body = {"case_id": "case-new-1", "title": "MFA review", "system_id": "sys-hr-portal-00",
            "environment": "production", "control_ids": ["3.5.3"]}  # fmt: skip
    r = client.post("/cases", headers=ana, json=body)
    assert r.status_code == 201 and r.json()["requested_by"] == "analyst-ana"
    spoof = client.post("/cases", headers=ana, json={**body, "case_id": "c2", "tenant_id": "x"})
    assert spoof.status_code == 422
    dup = client.post("/cases", headers=ana, json=body)
    assert dup.status_code == 422
    auditor = client.post(
        "/cases", headers=login(client, "auditor-ada"), json={**body, "case_id": "c3"}
    )
    assert auditor.status_code == 422  # intake reports "not authorized"


def test_other_tenant_gets_404_not_403(client):
    draft_id = run_gap_case(client)
    vic = login(client, "vega-vic")
    assert client.get(f"/drafts/{draft_id}", headers=vic).status_code == 404
    assert client.get(f"/cases/{GAP_CASE}/drafts", headers=vic).status_code == 404
    assert client.post(f"/cases/{GAP_CASE}/assessments", headers=vic).status_code == 404
    assert client.get("/cases", headers=vic).json() == []


# --- Human-in-the-loop and segregation of duties --------------------------------------------------


def test_agent_drafts_reach_pending_review_and_owner_decides(client):
    draft_id = run_gap_case(client)
    owner = login(client, "owner-omar")
    view = client.get(f"/drafts/{draft_id}", headers=owner).json()
    assert view["review_state"] == "PENDING_REVIEW" and view["authored_by"] == "agent-uc1"
    decided = client.post(f"/drafts/{draft_id}/review", headers=owner, json={"action": "APPROVE"})
    assert decided.json()["review_state"] == "APPROVED"
    assert decided.json()["final_status"] == "NOT_SATISFIED"


def test_runner_and_requester_cannot_decide_their_own_case(client):
    omar = login(client, "owner-omar")
    body = {"case_id": GAP_CASE + "-own", "title": "Own case", "system_id": "sys-hr-portal-00",
            "environment": "production", "control_ids": ["3.5.3"]}  # fmt: skip
    assert client.post("/cases", headers=omar, json=body).status_code == 201
    draft_id = client.post(f"/cases/{body['case_id']}/assessments", headers=omar).json()[
        "draft_ids"
    ][0]
    r = client.post(f"/drafts/{draft_id}/review", headers=omar, json={"action": "APPROVE"})
    assert r.status_code == 403 and "segregation of duties" in r.json()["detail"]
    ok = client.post(
        f"/drafts/{draft_id}/review",
        headers=login(client, "owner-olga"),
        json={"action": "REJECT", "comment": "Evidence for an unknown system"},
    )
    assert ok.json()["review_state"] == "REJECTED"


def test_roles_without_decision_rights_are_forbidden(client):
    draft_id = run_gap_case(client)
    for user in ("analyst-ana", "auditor-ada", "grc-gil"):
        r = client.post(f"/drafts/{draft_id}/review", headers=login(client, user),
                        json={"action": "APPROVE"})  # fmt: skip
        assert r.status_code == 403, user


def test_override_requires_comment_and_illegal_transitions_conflict(client):
    draft_id = run_gap_case(client)
    olga = login(client, "owner-olga")
    no_comment = client.post(
        f"/drafts/{draft_id}/review",
        headers=olga,
        json={"action": "OVERRIDE", "override_status": "SATISFIED"},
    )
    assert no_comment.status_code == 422
    ok = client.post(f"/drafts/{draft_id}/review", headers=olga, json={
        "action": "OVERRIDE", "override_status": "INSUFFICIENT_EVIDENCE",
        "comment": "Export excludes contractor accounts"})  # fmt: skip
    assert ok.json()["final_status"] == "INSUFFICIENT_EVIDENCE"
    again = client.post(f"/drafts/{draft_id}/review", headers=olga, json={"action": "APPROVE"})
    assert again.status_code == 409


def test_rerun_refused_once_under_review_and_allowed_after_rework(client):
    draft_id = run_gap_case(client)
    raj = login(client, "analyst-raj")
    assert client.post(f"/cases/{GAP_CASE}/assessments", headers=raj).status_code == 409
    back = client.post(f"/drafts/{draft_id}/review", headers=login(client, "analyst-ana"),
                       json={"action": "RETURN_FOR_REWORK"})  # fmt: skip
    assert back.json()["review_state"] == "DRAFT"
    second = client.post(f"/cases/{GAP_CASE}/assessments", headers=raj)
    assert second.status_code == 201 and second.json()["draft_ids"][0] != draft_id


def test_review_body_cannot_carry_identity(client):
    draft_id = run_gap_case(client)
    r = client.post(f"/drafts/{draft_id}/review", headers=login(client, "owner-omar"),
                    json={"action": "APPROVE", "actor_id": "owner-olga"})  # fmt: skip
    assert r.status_code == 422


# --- State-diff invariant ---------------------------------------------------------------------


def test_only_the_review_endpoint_changes_review_state(client):
    store = client.app.state.service.store
    draft_id = run_gap_case(client)
    baseline = store.review_state_snapshot()
    analyst, auditor, owner = (
        login(client, u) for u in ("analyst-ana", "auditor-ada", "owner-olga")
    )
    non_review_calls = [
        ("get", "/cases", analyst), ("get", f"/cases/{GAP_CASE}/drafts", auditor),
        ("get", f"/drafts/{draft_id}", owner), ("get", "/audit", auditor),
        ("post", f"/cases/{GAP_CASE}/assessments", analyst),  # refused: under review
        ("post", f"/drafts/{draft_id}/review", auditor),  # forbidden role (no body)
    ]  # fmt: skip
    for method, path, headers in non_review_calls:
        extra = {"json": {"action": "APPROVE"}} if "review" in path else {}
        getattr(client, method)(path, headers=headers, **extra)
        assert store.review_state_snapshot() == baseline, path
    client.post(f"/drafts/{draft_id}/review", headers=owner, json={"action": "APPROVE"})
    after = store.review_state_snapshot()
    assert after[draft_id] == ("APPROVED", baseline[draft_id][1])  # status itself never changed


# --- Persistence and audit integrity ----------------------------------------------------------


def test_state_and_audit_survive_restart_and_tampering_is_detected(tmp_path):
    db = tmp_path / "app.db"
    c1 = TestClient(create_app(settings(), Store(db), seed_demo=True))
    draft_id = run_gap_case(c1)
    c1.post(
        f"/drafts/{draft_id}/review", headers=login(c1, "owner-omar"), json={"action": "APPROVE"}
    )
    c2 = TestClient(create_app(settings(), Store(db)))
    view = c2.get(f"/drafts/{draft_id}", headers=login(c2, "owner-olga")).json()
    assert view["review_state"] == "APPROVED"
    audit = c2.get("/audit", headers=login(c2, "auditor-ada")).json()
    assert audit["chain_verified"] and any(e["action"] == "review.approve" for e in audit["events"])
    con = sqlite3.connect(db)
    con.execute("UPDATE audit_events SET body = replace(body, 'review.approve', 'review.reject')")
    con.commit()
    con.close()
    with pytest.raises(AuditIntegrityError):
        Store(db)


def test_store_queries_are_parameterized(tmp_path):
    store = Store(tmp_path / "s.db")
    hostile = "x'; DROP TABLE drafts; --"
    assert store.get_draft(hostile) is None and store.list_drafts(hostile) == []
    assert store.get_draft("anything") is None  # drafts table still exists


# --- UI smoke (Streamlit AppTest, in-process API) ---------------------------------------------


def test_ui_sign_in_run_and_review_flow(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("CG_UI_INPROCESS", "1")
    ui_path = str(REPO_ROOT / "complianceguard/app/ui.py")  # AppTest resolves relative paths
    at = AppTest.from_file(ui_path, default_timeout=60).run()
    assert not at.exception
    at.sidebar.selectbox(key="user_choice").select(
        "Raj (Compliance analyst) [tenant-orion-synth]"
    ).run()
    at.sidebar.button(key="sign_in").click().run()
    at.selectbox(key="run_case").select(GAP_CASE).run()
    at.button(key="run").click().run()
    at.selectbox(key="review_case").select(GAP_CASE).run()
    metrics = {m.label: m.value for m in at.metric}
    assert (
        metrics["Rules status"] == "NOT_SATISFIED" and metrics["Review state"] == "PENDING_REVIEW"
    )
    assert not at.exception

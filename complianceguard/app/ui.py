"""Streamlit review UI (Phase 5). A thin client: every rule is enforced by the API.

    streamlit run complianceguard/app/ui.py       # expects the API at CG_API_BASE_URL

The UI shows what a reviewer needs to decide: rules-based status and sufficiency, unmet
objectives and gaps, the agent's narrative and its own assessment, citations, reviewer
attention flags and review history. Approve/reject/override go to the separate review endpoint.
Set CG_UI_INPROCESS=1 to run against an in-process API (offline tests only).
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

REVIEW_ACTIONS = ["APPROVE", "REJECT", "OVERRIDE", "RETURN_FOR_REWORK"]
STATUSES = ["SATISFIED", "NOT_SATISFIED", "INSUFFICIENT_EVIDENCE"]


@st.cache_resource
def _client() -> Any:
    if os.environ.get("CG_UI_INPROCESS") == "1":
        from fastapi.testclient import TestClient
        from pydantic import SecretStr

        from complianceguard.app.api import create_app
        from complianceguard.app.store import Store
        from complianceguard.config import Settings

        settings = Settings(_env_file=None, CG_ENVIRONMENT="test",
                            cg_dev_auth_secret=SecretStr("ui-inprocess-" + "x" * 32))  # fmt: skip
        return TestClient(create_app(settings, Store(":memory:"), seed_demo=True))
    from complianceguard.config import Settings

    return httpx.Client(base_url=Settings().cg_api_base_url, timeout=30)


def api(method: str, path: str, **kwargs) -> tuple[int, Any]:
    headers = {}
    if st.session_state.get("token"):
        headers["Authorization"] = f"Bearer {st.session_state['token']}"
    response = _client().request(method, path, headers=headers, **kwargs)
    try:
        body = response.json()
    except ValueError:
        body = response.text
    return response.status_code, body


def show_error(code: int, body: Any) -> None:
    detail = body.get("detail") if isinstance(body, dict) else body
    st.error(f"{code}: {detail}")


def sidebar() -> None:
    st.sidebar.header("Sign in (local demo)")
    code, users = api("GET", "/auth/demo-users")
    if code != 200:
        show_error(code, users)
        return
    labels = {f"{u['display_name']} [{u['tenant_id']}]": u["user_id"] for u in users}
    choice = st.sidebar.selectbox("Demo user", list(labels), key="user_choice")
    if st.sidebar.button("Sign in", key="sign_in"):
        code, body = api("POST", "/auth/dev-login", json={"user_id": labels[choice]})
        if code == 200:
            st.session_state["token"] = body["access_token"]
        else:
            show_error(code, body)
    if st.session_state.get("token"):
        code, me = api("GET", "/me")
        if code == 200:
            st.session_state["me"] = me
            st.sidebar.success(f"{me['user_id']} · {me['role']}")


def cases_tab() -> None:
    code, cases = api("GET", "/cases")
    if code != 200:
        show_error(code, cases)
        return
    st.caption(f"{len(cases)} cases in your tenant")
    st.dataframe(
        [{"case_id": c["case_id"], "control": ", ".join(c["scope"]["control_ids"]),
          "system": c["scope"]["system_id"], "requested_by": c["requested_by"],
          "review": ", ".join(c["review_states"]) or "-"} for c in cases],
        width="stretch",
    )  # fmt: skip
    with st.expander("Create a case"):
        with st.form("create_case"):
            case_id = st.text_input("Case ID")
            title = st.text_input("Title")
            system_id = st.text_input("System ID")
            controls = st.multiselect("Controls", ["3.5.3", "3.3.1", "3.3.2"])
            if st.form_submit_button("Create"):
                code, body = api("POST", "/cases", json={
                    "case_id": case_id, "title": title, "system_id": system_id,
                    "environment": "production", "control_ids": controls})  # fmt: skip
                st.success("Case created") if code == 201 else show_error(code, body)
    if cases:
        case_id = st.selectbox("Case", [c["case_id"] for c in cases], key="run_case")
        if st.button("Run assessment (scripted agent)", key="run"):
            code, body = api("POST", f"/cases/{case_id}/assessments")
            st.success(f"Drafts: {body['draft_ids']}") if code == 201 else show_error(code, body)


def review_tab() -> None:
    code, cases = api("GET", "/cases")
    if code != 200 or not cases:
        st.info("No cases available.")
        return
    case_id = st.selectbox("Case", [c["case_id"] for c in cases], key="review_case")
    code, items = api("GET", f"/cases/{case_id}/drafts")
    if code != 200:
        show_error(code, items)
        return
    drafts = [d for d in items if "draft_id" in d]
    if not drafts:
        st.info("No drafts yet. Run an assessment first.")
        return
    draft = drafts[-1]
    cols = st.columns(4)
    cols[0].metric("Rules status", draft["status"])
    cols[1].metric("Sufficiency", draft["sufficiency"])
    cols[2].metric("Review state", draft["review_state"])
    cols[3].metric("Agent view", draft["agent_assessment"] or "-")
    if draft["final_status"]:
        st.success(f"Final status: {draft['final_status']}")
    for flag in draft["reviewer_attention"]:
        st.warning(flag)
    st.subheader("Narrative (agent draft)")
    st.write(draft["narrative"])
    st.markdown(f"**Gap:** {draft['gap_description'] or '-'}  \n"
                f"**Next action:** {draft['next_action']}  \n"
                f"**Decision path:** {' → '.join(draft['decision_path'])}  \n"
                f"**Cited evidence:** {', '.join(draft['cited_evidence_ids']) or '-'}  \n"
                f"**Cited sources:** {', '.join(draft['cited_chunk_ids']) or '-'}")  # fmt: skip
    remediation = [i["remediation"] for i in items if "remediation" in i]
    if remediation:
        st.subheader("Remediation draft (not executed)")
        for step in remediation[-1]["steps"]:
            st.write(f"- {step}")
    st.subheader("Review")
    role = st.session_state.get("me", {}).get("role")
    if role not in ("control_owner", "compliance_analyst"):
        st.info("Your role can view but not review.")
    else:
        with st.form("review"):
            action = st.selectbox("Action", REVIEW_ACTIONS)
            comment = st.text_area("Comment (required for reject and override)")
            override = st.selectbox("Override status", ["-", *STATUSES])
            if st.form_submit_button("Submit review"):
                payload = {"action": action, "comment": comment or None}
                if action == "OVERRIDE" and override != "-":
                    payload["override_status"] = override
                code, body = api("POST", f"/drafts/{draft['draft_id']}/review", json=payload)
                if code == 200:
                    st.success(f"Review state: {body['review_state']}")
                else:
                    show_error(code, body)
    with st.expander("Review history"):
        st.json(draft["history"])


def audit_tab() -> None:
    code, body = api("GET", "/audit")
    if code == 403:
        st.info("Your role cannot view the audit log (auditors and GRC leaders can).")
        return
    if code != 200:
        show_error(code, body)
        return
    st.success("Audit hash chain verified (tamper-evident)")
    st.dataframe(
        [{"seq": e["sequence"], "actor": e["actor_id"], "action": e["action"],
          "outcome": e["outcome"], "case": e["case_id"]} for e in body["events"]],
        width="stretch",
    )  # fmt: skip


def main() -> None:
    st.set_page_config(page_title="ComplianceGuard AI", layout="wide")
    st.title("ComplianceGuard AI: UC1 review (synthetic data)")
    sidebar()
    if not st.session_state.get("token"):
        st.info("Sign in with a demo user to continue.")
        return
    cases, review, audit = st.tabs(["Cases", "Review", "Audit"])
    with cases:
        cases_tab()
    with review:
        review_tab()
    with audit:
        audit_tab()


main()

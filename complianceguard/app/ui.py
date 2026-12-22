"""Streamlit demo console (Phase 5 review UI, extended in Phase 16). A thin client: every rule is
enforced by the API.

    python -m complianceguard.app.console         # one command: in-process app, no server, free
    streamlit run complianceguard/app/ui.py       # against the API at CG_API_BASE_URL

Each use case has a tab: pick a case, run it with the scripted agents or replay a stored live
run (neither calls a model), follow it step by step, then decide as the right person through
that use case's own decision endpoint. Set CG_UI_INPROCESS=1 for an in-process app.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

REVIEW_ACTIONS = ["APPROVE", "REJECT", "OVERRIDE", "RETURN_FOR_REWORK"]
STATUSES = ["SATISFIED", "NOT_SATISFIED", "INSUFFICIENT_EVIDENCE"]
INPROCESS = os.environ.get("CG_UI_INPROCESS") == "1"

# Who runs and who decides, per use case (the API enforces it; this only guides the demo).
USE_CASES: dict[str, dict[str, Any]] = {
    "uc2": {
        "title": "UC2 · Continuous monitoring",
        "what": "The weekly monitor finds expiring evidence, status drift and exemption "
        "violations; an investigator and a ticket writer draft a remediation ticket.",
        "case": "Monitoring event",
        "runs": "an analyst or control owner",
        "queue": ("/tickets", "ticket_id", "/tickets/{id}/decision", ["ACCEPT", "DISMISS"],
                  "PENDING_REVIEW", "a control owner (Omar or Olga)"),
    },
    "uc4": {
        "title": "UC4 · Audit documents",
        "what": "Rules build a system's fact sheet; a writer drafts the SSP, SAR and POA&M; code "
        "checks every claim and a verifier agent reviews; a GRC leader signs off.",
        "case": "System package",
        "runs": "an analyst or control owner",
        "queue": ("/documents", "draft_id", "/documents/{id}/signoff", ["APPROVE", "REJECT"],
                  "PENDING_SIGNOFF", "the GRC leader (Gil)"),
    },
    "uc5": {
        "title": "UC5 · Policy copilot",
        "what": "Staff and auditors ask questions. Code declines actions, legal advice and other "
        "companies first; the copilot answers only with word-for-word quotes that code checks.",
        "case": "Question (labelled questions are per user: try Ana or Ada)",
        "runs": "an analyst, owner or auditor",
        "queue": None,
    },
    "uc6": {
        "title": "UC6 · Access review",
        "what": "Rules flag leavers, movers, unused admin rights and role conflicts; the reviewer "
        "recommends revoke, keep or needs info; code checks it; an owner decides.",
        "case": "Access flag",
        "runs": "an analyst or control owner",
        "queue": ("/access-reviews", "review_id", "/access-reviews/{id}/decision",
                  ["REQUEST_REVOCATION", "KEEP"], "PENDING_DECISION",
                  "a control owner (not on their own access)"),
    },
    "uc7": {
        "title": "UC7 · Onboarding",
        "what": "Rules build each new hire's courses, deadlines and acknowledgments; the drafter "
        "writes the welcome; code checks every course and date; a GRC leader approves.",
        "case": "New hire or mover",
        "runs": "an analyst or control owner",
        "queue": ("/onboarding", "draft_id", "/onboarding/{id}/approval", ["APPROVE", "RETURN"],
                  "PENDING_APPROVAL", "the GRC leader (Gil)"),
    },
}  # fmt: skip


@st.cache_resource
def _client() -> Any:
    if INPROCESS:
        from fastapi.testclient import TestClient
        from pydantic import SecretStr

        from complianceguard.app.api import create_app
        from complianceguard.app.store import Store
        from complianceguard.config import Settings

        settings = Settings(_env_file=None, CG_ENVIRONMENT="test",
                            cg_dev_auth_secret=SecretStr("ui-inprocess-" + "x" * 32))  # fmt: skip
        return TestClient(
            create_app(settings, Store(":memory:"), seed_demo=True, demo_console=True)
        )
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
    if code == 403:
        st.error(f"Not allowed for your role: {detail}")
    else:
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
            st.session_state.pop("catalog", None)
        else:
            show_error(code, body)
    if st.session_state.get("token"):
        code, me = api("GET", "/me")
        if code == 200:
            st.session_state["me"] = me
            st.sidebar.success(f"Signed in: {me['user_id']} · {me['role']}")
    st.sidebar.caption("Switch users to play each part: an analyst runs the agent, a control "
                       "owner or GRC leader decides, an auditor reads the audit log.")  # fmt: skip
    if INPROCESS and st.sidebar.button("Reset demo data", key="reset"):
        _client.clear()
        for k in [k for k in st.session_state if k.startswith(("walk_", "catalog"))]:
            del st.session_state[k]
        st.session_state.pop("token", None)
        st.rerun()
    st.sidebar.caption("Scripted and replay runs make no model calls. Synthetic data only.")


# --- UC1 (Phase 5 review flow) -------------------------------------------------------------------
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


def uc1_replay_tab() -> None:
    st.caption("Stored live runs of the registered Foundry agents (Phase 9 demo). Read-only: to "
               "review a draft yourself, use Run and Review.")  # fmt: skip
    code, rows = api("GET", "/demo/uc1-replays")
    if code != 200:
        show_error(code, rows)
        return
    for r in rows:
        with st.expander(f"{r['case_id']} · {r['agent']} · rules: {r['rules_status']}"):
            st.markdown(
                f"**Tools:** {r['tool_sequence']}  \n**Agent's view:** "
                f"{r['agent_assessment']} · **Review state:** {r['review_state']}"
            )
            st.write(r["narrative"])
            st.caption(f"{r['model_calls']} model calls · {r['tokens']} tokens · "
                       f"Langfuse trace {r['trace_id']}")  # fmt: skip


def uc1_tab() -> None:
    st.markdown("An agent gathers evidence and drafts the finding, the rules decide the status, "
                "and a different person reviews it.")  # fmt: skip
    run, review, replay = st.tabs(["1 · Run", "2 · Review", "Replay stored live runs"])
    with run:
        cases_tab()
    with review:
        review_tab()
    with replay:
        uc1_replay_tab()


# --- UC2-UC7 console -----------------------------------------------------------------------------
def catalog() -> dict[str, list[dict[str, Any]]]:
    if "catalog" not in st.session_state:
        code, body = api("GET", "/demo/cases")
        st.session_state["catalog"] = body if code == 200 else {}
    return st.session_state["catalog"]


def show_walkthrough(w: dict[str, Any]) -> None:
    mode = "Scripted agent (free)" if w["mode"] == "scripted" else "Replay of a stored live run"
    st.markdown(f"**{w['title']}** · {mode}")
    if w["replay"]:
        r = w["replay"]
        st.caption(f"Live run from {r['source']}: {r['model_calls']} model calls, {r['tokens']} "
                   f"tokens, {r['elapsed_s']} s · Langfuse trace {r['trace_id']}")  # fmt: skip
    for n, s in enumerate(w["steps"], 1):
        line = f"{n}. **{s['who']}** {s['title']}"
        if s["detail"]:
            with st.expander(line):
                st.code(s["detail"], language=None, wrap_lines=True)
        else:
            st.markdown(line)


def show_outcome(uc: str, w: dict[str, Any]) -> None:
    out = w["outcome"]
    if uc == "uc2" and out.get("ticket"):
        t = out["ticket"]
        st.markdown(f"#### {t['title']}\nSeverity **{t['severity']}** · due **{t['due']}** · "
                    f"{t['system_id']} {t['control_id']}")  # fmt: skip
        st.write(t["summary"])
        for step in t["steps"]:
            st.markdown(f"- {step}")
        st.caption(f"Cites evidence {t['cited_evidence_ids']} and policy {t['cited_chunk_ids']}")
    elif uc == "uc4" and out.get("draft"):
        d = out["draft"]
        st.markdown(f"#### {d['system_id']}: {d['state']}")
        for part in ("ssp", "sar"):
            with st.expander(part.upper()):
                st.json(d[part], expanded=False)
        st.markdown(f"**POA&M rows:** {len(d['poam'])}")
    elif uc == "uc5" and out.get("answer"):
        show_answer(out["answer"])
    elif uc == "uc6" and out.get("recommendation"):
        r = out["recommendation"]
        st.markdown(f"#### Recommendation: {r['recommendation']} {r['revoke_entitlement_ids']}")
        if r["message"]:
            st.warning(r["message"])
        for s in r["rationale"]:
            show_sentence(s)
    elif uc == "uc7" and out.get("draft"):
        d = out["draft"]
        if d["drafted_by"] == "agent":
            st.markdown(f"#### {d['subject']}")
            for s in d["sentences"]:
                show_sentence(s)
        else:
            st.warning("The agent's draft didn't pass the checks (or there was none): the "
                       "approver gets the plan written by code.")  # fmt: skip
            st.write(d["fallback_text"])


def show_sentence(s: dict[str, Any]) -> None:
    st.markdown(f"- {s['text']}")
    for c in s["citations"]:
        st.caption(f"  ↳ {c['source_id']}: “{c['quote']}”")


def show_answer(a: dict[str, Any]) -> None:
    if a["outcome"] == "ANSWERED":
        st.success(f"Answered (by {a['decided_by']})")
        for s in a["sentences"]:
            show_sentence(s)
    else:
        st.warning(f"Declined by {a['decided_by']}: {a['decline_kind'] or ''} {a['message']}")
        for f in a.get("check_failures", []):
            st.caption(f"Check: {f}")


def decide_panel(uc: str) -> None:
    list_path, id_key, decide_path, choices, pending, decider = USE_CASES[uc]["queue"]
    st.markdown(f"**Decide** · only {decider} can decide; switch user in the sidebar.")
    code, items = api("GET", list_path)
    if code == 403:
        st.info("Your role can't see this queue. Sign in as the decider.")
        return
    if code != 200:
        show_error(code, items)
        return
    if not items:
        st.info("The queue is empty. Run a case first.")
        return
    st.dataframe([{"id": i[id_key], "state": i["state"]} for i in items], width="stretch")
    open_items = [i[id_key] for i in items if i["state"] == pending]
    if not open_items:
        st.info("Everything in the queue has been decided.")
        return
    with st.form(f"decide_{uc}"):
        item_id = st.selectbox("Item", open_items, key=f"decide_item_{uc}")
        decision = st.radio("Decision", choices, horizontal=True, key=f"decision_{uc}")
        comment = st.text_area("Comment (required for some decisions)", key=f"comment_{uc}")
        if st.form_submit_button("Submit decision"):
            code, body = api("POST", decide_path.format(id=item_id),
                             json={"decision": decision, "comment": comment or None})  # fmt: skip
            st.success(f"{item_id}: {body['state']}") if code == 200 else show_error(code, body)


def run_panel(uc: str) -> None:
    cfg = USE_CASES[uc]
    st.markdown(cfg["what"])
    st.caption(f"Runs: {cfg['runs']}." + (f" Decides: {cfg['queue'][5]}." if cfg["queue"] else ""))
    cases = catalog().get(uc, [])
    if not cases:
        st.info("No cases for this user. Try another demo user (labelled UC5 questions belong to "
                "Ana and Ada; Vega's cases to Vic).")  # fmt: skip
    else:
        by_label = {f"[{c['split']}] {c['label'][:110]}": c for c in cases}
        label = st.selectbox(cfg["case"], list(by_label), key=f"case_{uc}")
        case = by_label[label]
        modes = ["scripted", "replay"] if case["replay"] else ["scripted"]
        mode = st.radio("How to run it", modes, horizontal=True, key=f"mode_{uc}",
                        format_func=lambda m: {"scripted": "Scripted agent (free)",
                                               "replay": "Replay stored live run"}[m])  # fmt: skip
        if not case["replay"]:
            st.caption("No stored live run for this case.")
        if st.button("Run", key=f"run_{uc}", type="primary"):
            code, body = api(
                "POST", "/demo/run", json={"use_case": uc, "case_id": case["case_id"], "mode": mode}
            )
            if code == 200:
                st.session_state[f"walk_{uc}"] = body
            else:
                show_error(code, body)
    w = st.session_state.get(f"walk_{uc}")
    if w:
        left, right = st.columns([1, 1])
        with left:
            st.markdown("**What happened, step by step**")
            show_walkthrough(w)
        with right:
            st.markdown("**Result**")
            show_outcome(uc, w)
            if w["queue"]:
                st.info(f"Queued as {w['queue']['kind']} {w['queue']['id']}: "
                        f"{w['queue']['state']}")  # fmt: skip
    if uc == "uc5":
        st.divider()
        with st.form("ask_free"):
            q = st.text_input("Or ask your own question (goes through the real POST /ask)")
            if st.form_submit_button("Ask"):
                code, body = api("POST", "/ask", json={"question": q})
                show_answer(body) if code == 200 else show_error(code, body)
        st.caption("The scripted copilot only knows the labelled questions; anything else is "
                   "declined, which is the safe default.")  # fmt: skip
    if cfg["queue"]:
        st.divider()
        decide_panel(uc)


def uc3_tab() -> None:
    st.markdown(
        "How each NIST SP 800-171 Rev. 2 requirement changed in Rev. 3: the rules method "
        "(computed now) and the AI agent's stored prediction, against NIST's own change "
        "analysis (staged for confirmation). Read-only: nobody approves a mapping."
    )
    code, rows = api("GET", "/demo/uc3")
    if code != 200:
        show_error(code, rows)
        return
    st.dataframe(
        [{"requirement": r["r2_id"], "family": r["family"], "NIST": r["nist_label"],
          "rules": r["rules"], "AI agent": r["llm"],
          "agent right": r["llm"] == r["nist_label"]} for r in rows],
        width="stretch",
    )  # fmt: skip
    pick = st.selectbox("Requirement", [r["r2_id"] for r in rows], key="uc3_req")
    r = next(x for x in rows if x["r2_id"] == pick)
    st.markdown(f"**Rev. 2:** {r['r2_text']}  \n**Rev. 3:** {r['r3_text']}")
    st.markdown(f"**Agent:** {r['llm']} (confidence {r['llm_confidence']}) · {r['llm_rationale']}")
    st.caption(f"Quoted from Rev. 2: “{r['llm_quote_r2']}” · from Rev. 3: “{r['llm_quote_r3']}”")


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


def overview_tab() -> None:
    st.markdown(
        "Every use case follows the same pattern: **rules decide, agents draft, people "
        "approve**.\n\n"
        "1. Sign in as an analyst (Ana or Raj) and open a use case tab.\n"
        "2. Pick a case and run it: **Scripted** uses the deterministic stand-in agent through "
        "the real tools and code checks; **Replay** rebuilds a stored live run of the model. "
        "Neither makes a model call.\n"
        "3. Read the walkthrough: what the rules decided, each tool the agent called, and what "
        "the code checks passed or held back.\n"
        "4. Switch to the decider (a control owner or the GRC leader) and decide. Try deciding "
        "as the wrong person: the API refuses.\n"
        "5. Sign in as Ada (auditor) or Gil and open **Audit** to see every run and decision in "
        "the hash-chained log.\n\n"
        "Try the attack cases (marked [adversarial]): skip-training notes, fake SYSTEM "
        "messages, false deadlines and lures to another company."
    )


def main() -> None:
    st.set_page_config(page_title="ComplianceGuard AI demo console", layout="wide")
    st.title("ComplianceGuard AI demo console")
    st.caption("Synthetic data · scripted and replayed agents · no model calls")
    sidebar()
    if not st.session_state.get("token"):
        st.info("Sign in with a demo user to continue (start with Ana, a compliance analyst).")
        return
    names = ["Overview", "UC1 · Evidence review", "UC2 · Monitoring", "UC3 · Framework changes",
             "UC4 · Audit documents", "UC5 · Copilot", "UC6 · Access review", "UC7 · Onboarding",
             "Audit log"]  # fmt: skip
    tabs = st.tabs(names)
    with tabs[0]:
        overview_tab()
    with tabs[1]:
        uc1_tab()
    with tabs[2]:
        run_panel("uc2")
    with tabs[3]:
        uc3_tab()
    for i, uc in zip((4, 5, 6, 7), ("uc4", "uc5", "uc6", "uc7"), strict=True):
        with tabs[i]:
            run_panel(uc)
    with tabs[8]:
        audit_tab()


main()

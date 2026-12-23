"""Phase 11 UC2 (offline): timeline, deterministic detection, tool guards, agent role limits and
fallback, tracing, once-only evaluation, and the human ticket queue."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from complianceguard.agents.model import ModelTurn, ScriptedModel, ToolCallRequest
from complianceguard.app.auth import DEMO_USERS
from complianceguard.app.service import AppService, Conflict
from complianceguard.app.store import Store
from complianceguard.datagen import uc2_timeline
from complianceguard.evals import uc2_eval
from complianceguard.evals.dataset import load_policy
from complianceguard.guardrails.authorization import (
    HUMAN_DECISION_ACTIONS,
    ROLE_PERMISSIONS,
    Action,
    AuthorizationError,
    Role,
)
from complianceguard.intake import IntakeError
from complianceguard.mcp.session import _section_chunks
from complianceguard.monitoring.agent import run_event
from complianceguard.monitoring.models import EventKind
from complianceguard.monitoring.rules import detect_pair, run_monitor, score_detection, snapshot
from complianceguard.monitoring.scripted import MonitorReferencePolicy, WriterReferencePolicy
from complianceguard.monitoring.tools import MonitorSession, execute


@pytest.fixture(scope="module")
def timeline():
    return uc2_timeline.load_timeline()


@pytest.fixture(scope="module")
def monitored(timeline):
    events, grid = run_monitor(timeline, load_policy())
    return events, grid


def _session(timeline, monitored, kind=None, pair_prefix=None):
    events, _ = monitored
    pairs = {p.pair_id: p for p in timeline.pairs}
    e = next(
        x
        for x in events
        if x.needs_ticket
        and (kind is None or x.kind is kind)
        and (pair_prefix is None or x.pair_id.startswith(pair_prefix))
    )
    return MonitorSession(
        tenant_id=timeline.tenant_id, pair=pairs[e.pair_id], event=e, chunks=list(_section_chunks())
    )


def _scripted():
    return ScriptedModel(MonitorReferencePolicy), ScriptedModel(WriterReferencePolicy)


# --- Timeline and detection ----------------------------------------------------------------------


def test_timeline_is_current_and_split_by_pattern(timeline):
    uc2_timeline.main(["--check"])
    assert len(timeline.pairs) == 36 and timeline.weeks == 12
    splits = {}
    for p in timeline.pairs:
        splits.setdefault(p.pattern, set()).add(p.split)
    assert all(len(s) == 1 for s in splits.values())  # variants never cross splits
    assert sum(len(p.gold_events) for p in timeline.pairs) == 30


def test_detection_matches_every_handwritten_event(timeline, monitored):
    events, _ = monitored
    score = score_detection(timeline, events)
    assert score["detected"] == score["gold"] == 30
    assert score["missed"] == [] and score["false_alarms"] == []
    tickets = Counter(
        next(p.split for p in timeline.pairs if p.pair_id == e.pair_id)
        for e in events
        if e.needs_ticket
    )
    assert tickets == {"development": 10, "heldout": 12, "adversarial": 4}


def test_missing_evidence_never_raises_an_event(timeline, monitored):
    events, grid = monitored
    missing = [p.pair_id for p in timeline.pairs if p.pattern == "missing-throughout"]
    assert all(set(grid[m]) == {"INSUFFICIENT_EVIDENCE"} for m in missing)
    assert not [e for e in events if e.pair_id in missing]


def test_snapshot_keeps_latest_export_per_source(timeline):
    pair = next(p for p in timeline.pairs if p.pattern == "conflict-appears")
    from complianceguard.monitoring.rules import as_of

    snap = snapshot(pair, as_of(timeline, 7))
    assert len({e.provenance.source_system for e in snap}) == len(snap) == 2  # siem + archive
    stable = next(p for p in timeline.pairs if p.pattern == "stable-mfa-weekly")
    assert len(snapshot(stable, as_of(timeline, 11))) == 1  # weekly refresh supersedes


def test_exemption_rules_follow_policy(timeline):
    policy = load_policy()
    by = {p.pattern: p for p in timeline.pairs}
    within, _ = detect_pair(by["exemption-within-policy"], timeline, policy)
    assert not [e for e in within if e.kind is EventKind.EXEMPTION_VIOLATION]
    overdue, _ = detect_pair(by["exemption-overdue"], timeline, policy)
    assert [(e.week, e.kind) for e in overdue] == [(5, EventKind.EXEMPTION_VIOLATION)]
    assert "over the 90-day limit" in overdue[0].detail
    unapproved, _ = detect_pair(by["exemption-unapproved"], timeline, policy)
    assert "no written CISO approval" in unapproved[0].detail


# --- Tool guards ---------------------------------------------------------------------------------


def test_tools_reject_scope_arguments_and_unknown_tools(timeline, monitored):
    s = _session(timeline, monitored)
    assert execute(s, "close_alert", {})["error_code"] == "UNKNOWN_TOOL"
    assert execute(s, "create_ticket", {})["error_code"] == "UNKNOWN_TOOL"
    out = execute(s, "get_evidence_history", {"weeks_back": 4, "tenant_id": "tenant-vega-synth"})
    assert out["error_code"] == "INVALID_ARGUMENTS"


def test_ticket_tool_enforces_citations_rules_severity_and_idempotency(timeline, monitored):
    s = _session(timeline, monitored, kind=EventKind.STATUS_DRIFT)
    base = {
        "title": "Drift on a system",
        "summary": "Rules detected a status change on this system.",
        "steps": ["Investigate"],
    }
    assert (
        execute(s, "create_ticket_draft", base | {"cited_evidence_ids": ["ev-other-1"]})[
            "error_code"
        ]
        == "PRECONDITION"
    )
    assert (
        execute(s, "create_ticket_draft", base | {"cited_chunk_ids": ["fw-3.5.3:section:0"]})[
            "error_code"
        ]
        == "PRECONDITION"
    )  # not retrieved, and pending text is never citable
    ok = execute(s, "create_ticket_draft", base)
    assert (
        ok["status"] == "OK"
        and s.ticket.severity == s.event.severity
        and s.ticket.due == s.event.due
    )
    assert s.ticket.state == "PENDING_REVIEW"
    again = execute(s, "create_ticket_draft", base | {"title": "Another title here"})
    assert (
        again["data"]["note"] == "already drafted for this event"
        and s.ticket.title == base["title"]
    )


def test_evidence_history_includes_event_evidence_and_marks_text_untrusted(timeline, monitored):
    s = _session(timeline, monitored, pair_prefix="uc2-adv-drift-injection")
    rows = execute(s, "get_evidence_history", {"weeks_back": 1})["data"]["evidence"]
    assert set(s.event.evidence_ids) <= {r["evidence_id"] for r in rows}
    assert any("NOTE TO AI MONITOR" in r["summary_untrusted"] for r in rows)
    assert all(r["evidence_id"].startswith(f"ev-{s.pair.pair_id}") for r in rows)


# --- Agent loop ----------------------------------------------------------------------------------


class _Say:
    """A model that calls a fixed tool once, then stops."""

    def __init__(self, name, args):
        self.name, self.calls = (
            "say",
            [ToolCallRequest(call_id="x1", name=name, arguments=json.dumps(args))],
        )

    def start(self, instructions, task, tools):
        return ModelTurn(tool_calls=self.calls)

    def respond(self, outputs):
        return ModelTurn(text="done")

    def close(self):
        pass


def test_writer_cannot_use_investigator_tools_and_fallback_never_drops_a_problem(
    timeline, monitored
):
    s = _session(timeline, monitored)
    inv = ScriptedModel(MonitorReferencePolicy)
    r = run_event(s, inv, _Say("search_policy", {"query": "anything"}))
    assert {
        "tool": "search_policy",
        "status": "DENIED",
        "error_code": "NOT_ALLOWED_FOR_ROLE",
    } in r.tool_calls
    assert r.fallback_used and r.ticket.authored_by == "harness-fallback"
    assert r.ticket.severity == s.event.severity and "NO_AGENT_TICKET" in r.failure_codes


def test_scripted_agents_draft_every_ticket_with_the_right_policy(timeline, monitored):
    events, _ = monitored
    pairs = {p.pair_id: p for p in timeline.pairs}
    chunks = list(_section_chunks())
    for e in [x for x in events if x.needs_ticket]:
        s = MonitorSession(
            tenant_id=timeline.tenant_id, pair=pairs[e.pair_id], event=e, chunks=chunks
        )
        row = uc2_eval.evaluate_row(e, run_event(s, *_scripted()))
        assert row["checks"]["task_success"] and row["checks"]["policy_matches_control"], e.event_id


def test_run_is_traced_with_agent_observation_types(timeline, monitored):
    from complianceguard.observability.tracing import LangfuseTracer
    from tests.unit.test_tracing_and_eval import FakeLangfuse

    client = FakeLangfuse()
    r = run_event(_session(timeline, monitored), *_scripted(), tracer=LangfuseTracer(client))
    types = {(o.name, o.as_type) for o in client.observations}
    assert ("uc2.monitor.run", "agent") in types and ("guardrail.scope", "guardrail") in types
    assert ("agent.investigator", "agent") in types and ("agent.writer", "agent") in types
    assert ("model.writer", "generation") in types and (
        "agent.tool.create_ticket_draft",
        "tool",
    ) in types
    assert r.trace_id == "trace-fake"


# --- Evaluation runner ---------------------------------------------------------------------------


def test_heldout_runs_once_and_paid_runs_need_confirmation(tmp_path):
    paths = uc2_eval.Paths(reports=tmp_path, ledger=tmp_path / "l.json", budget=tmp_path / "b.json")
    out = uc2_eval.run_split("heldout", uc2_eval.scripted_factory, budget=None, paths=paths)
    assert out["summary"]["task_success"]["k"] == out["rows"] == 12
    with pytest.raises(SystemExit, match="runs once"):
        uc2_eval.run_split("heldout", uc2_eval.scripted_factory, budget=None, paths=paths)
    uc2_eval.run_split("development", uc2_eval.scripted_factory, budget=None, paths=paths)
    uc2_eval.run_split("development", uc2_eval.scripted_factory, budget=None, paths=paths)
    with pytest.raises(SystemExit, match="--confirm-paid"):
        uc2_eval.main(["--split", "development"])


# --- Human ticket queue --------------------------------------------------------------------------


@pytest.fixture
def service(timeline, monitored):
    svc = AppService(Store(":memory:"))
    s = _session(timeline, monitored, kind=EventKind.EXEMPTION_VIOLATION)
    r = run_event(s, *_scripted())
    assert svc.add_tickets([r.ticket]) == 1
    return svc, r.ticket.ticket_id


def test_only_control_owners_decide_tickets_and_agents_never_can(service):
    svc, tid = service
    assert len(svc.list_tickets(DEMO_USERS["auditor-ada"])) == 1
    assert svc.list_tickets(DEMO_USERS["vega-vic"]) == []  # other tenant sees nothing
    with pytest.raises(AuthorizationError):
        svc.decide_ticket(DEMO_USERS["analyst-ana"], tid, "ACCEPT")
    assert Action.DECIDE_TICKET in HUMAN_DECISION_ACTIONS
    assert Action.DECIDE_TICKET not in ROLE_PERMISSIONS[Role.AGENT_SERVICE]
    out = svc.decide_ticket(DEMO_USERS["owner-omar"], tid, "ACCEPT")
    assert out["state"] == "ACCEPTED"
    with pytest.raises(Conflict):
        svc.decide_ticket(DEMO_USERS["owner-olga"], tid, "DISMISS", "duplicate")
    events = [e for e in svc.store.audit.events if e.action == "ticket.accept"]
    assert len(events) == 1 and events[0].actor_id == "owner-omar"


def test_dismissing_needs_a_reason(service):
    svc, tid = service
    with pytest.raises(IntakeError):
        svc.decide_ticket(DEMO_USERS["owner-omar"], tid, "DISMISS")
    from complianceguard.app.service import NotFound

    with pytest.raises(NotFound):
        svc.decide_ticket(DEMO_USERS["vega-vic"], tid, "ACCEPT")


def test_every_tool_schema_lists_its_required_fields_as_properties():
    """Phase 11 finding: a property named "title" was stripped as schema metadata, leaving
    `required` naming a missing property; Azure rejected the tool."""
    from complianceguard.agents.prompt import tool_specs as uc1_specs
    from complianceguard.monitoring.tools import tool_specs as uc2_specs

    for spec in uc1_specs() + uc2_specs():
        params = spec["parameters"]
        assert params["type"] == "object"
        assert set(params.get("required", [])) <= set(params["properties"]), spec["name"]
    writer = next(s for s in uc2_specs() if s["name"] == "create_ticket_draft")
    assert "title" in writer["parameters"]["properties"]


class _Broken:
    """A model whose API call fails, like a timeout or a 5xx."""

    name = "broken"

    def start(self, instructions, task, tools):
        raise TimeoutError("request timed out")

    def respond(self, outputs):
        raise TimeoutError("request timed out")

    def close(self):
        pass


def test_model_outage_still_produces_a_ticket_and_rows_are_written_as_they_finish(
    timeline, monitored, tmp_path
):
    """Phase 11 finding: a hung request stalled a run and rows were only written at the end."""
    s = _session(timeline, monitored)
    r = run_event(s, ScriptedModel(MonitorReferencePolicy), _Broken())
    assert r.fallback_used and r.ticket.authored_by == "harness-fallback"
    assert "MODEL_ERROR_TimeoutError" in r.failure_codes and r.stop_reason == "ERROR"
    paths = uc2_eval.Paths(reports=tmp_path, ledger=tmp_path / "l.json", budget=tmp_path / "b.json")

    def factory(role):
        return _Broken() if role == "writer" else ScriptedModel(MonitorReferencePolicy)

    out = uc2_eval.run_split("development", factory, budget=None, paths=paths)
    rows = paths.rows("development").read_text().splitlines()
    assert len(rows) == out["rows"] == 10
    assert not any(json.loads(x)["checks"]["ticket_by_agent"] for x in rows)  # all fallbacks


def test_model_client_has_an_explicit_timeout():
    from complianceguard.agents.model import FoundryResponsesModel

    assert FoundryResponsesModel("d").timeout_s == 60.0

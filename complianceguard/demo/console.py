"""Demo console runs (Phase 16, ADR-0025). Two modes, neither of which calls a model:

- **scripted:** the use case's deterministic reference agent runs through the real tools, code
  checks and queue, and every tool call and result is recorded as a step.
- **replay:** a live run stored by an evaluation (real model output, already scored) is rebuilt
  into the same queue item, with its recorded tool sequence, checks, tokens and trace id.

Scope comes from the signed-in user: a case from another tenant is "not found". The run only
creates drafts; every decision still goes through the use case's own decision endpoint.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from complianceguard.agents.model import ScriptedModel
from complianceguard.evals.dataset import REPO_ROOT

REPORTS = REPO_ROOT / "docs/reports"
MODES = ("scripted", "replay")
RUNNABLE = ("uc2", "uc4", "uc5", "uc6", "uc7")
MAX_TEXT = 1200
REPLAY_SUFFIX = "-replay"


class DemoNotFound(LookupError):
    pass


class DemoUnavailable(ValueError):
    pass


def _clip(text: Any, n: int = MAX_TEXT) -> str:
    s = text if isinstance(text, str) else json.dumps(text, default=str)
    return s if len(s) <= n else s[: n - 1] + "…"


def _rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def _json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


@dataclass
class Walkthrough:
    use_case: str
    case_id: str
    mode: str
    title: str
    steps: list[dict[str, str]] = field(default_factory=list)
    outcome: dict[str, Any] = field(default_factory=dict)
    queue: dict[str, Any] | None = None  # {"kind", "id", "state", "added"}
    replay: dict[str, Any] | None = None  # model calls, tokens, latency, trace id of the live run

    def step(self, who: str, title: str, detail: Any = "") -> None:
        self.steps.append({"who": who, "title": title, "detail": _clip(detail) if detail else ""})

    def as_dict(self) -> dict[str, Any]:
        return {
            "use_case": self.use_case,
            "case_id": self.case_id,
            "mode": self.mode,
            "title": self.title,
            "steps": self.steps,
            "outcome": self.outcome,
            "queue": self.queue,
            "replay": self.replay,
        }


class RecordingModel:
    """Wraps a scripted model and records each tool call and tool result as a step."""

    def __init__(self, inner: ScriptedModel, walk: Walkthrough, who: str) -> None:
        if not isinstance(inner, ScriptedModel):
            raise TypeError("the demo console runs scripted models only")
        self.inner, self.walk, self.who = inner, walk, who
        self.name = inner.name

    def _record(self, turn):
        for c in turn.tool_calls:
            try:
                args = json.loads(c.arguments or "{}")
            except ValueError:
                args = c.arguments
            self.walk.step(self.who, f"calls {c.name}", args)
        return turn

    def start(self, instructions: str, task: str, tools: list[dict[str, Any]]):
        self.walk.step(self.who, "receives its task", task)
        return self._record(self.inner.start(instructions, task, tools))

    def respond(self, outputs: list[tuple[str, str]]):
        for _, out in outputs:
            self.walk.step("Tool", "returns", out)
        return self._record(self.inner.respond(outputs))

    def close(self) -> None:
        self.inner.close()


def _replay_meta(row: dict, source: str) -> dict[str, Any]:
    return {
        "source": source,
        "model_calls": row.get("model_calls"),
        "tokens": row.get("tokens"),
        "elapsed_s": row.get("elapsed_s"),
        "trace_id": row.get("trace_id"),
        "failure_codes": row.get("failure_codes", []),
    }


def _find_row(phase: str, prefix: str, key: str, value: str) -> tuple[dict, str] | None:
    for split in ("heldout", "adversarial", "development"):
        name = f"{prefix}-{split}-rows.jsonl"
        for r in _rows(REPORTS / phase / name):
            if r.get(key) == value:
                return r, f"docs/reports/{phase}/{name}"
    return None


# --- catalog ------------------------------------------------------------------------------------
@cache
def _uc2_events() -> tuple[Any, dict[str, Any]]:
    from complianceguard.evals.uc2_eval import ticket_events

    timeline, out = None, {}
    for split in ("development", "heldout", "adversarial"):
        timeline, events = ticket_events(split)
        out |= {e.event_id: (split, e) for e in events}
    return timeline, out


@cache
def _uc2_replay_tickets() -> dict[str, dict]:
    out = {}
    for split in ("development", "heldout"):
        for t in _json(REPORTS / f"phase11/uc2-{split}-tickets.json", []):
            out[t["event_id"]] = t
    return out


@cache
def _uc4_replay_drafts() -> dict[str, dict]:
    out = {}
    for split in ("development", "heldout", "adversarial"):
        for d in _json(REPORTS / f"phase12/uc4-{split}-drafts.json", []):
            out[d["package_id"]] = d
    return out


def catalog(tenant_id: str, user_id: str) -> dict[str, list[dict[str, Any]]]:
    """Cases per use case that this user may run, with whether a stored live run exists."""
    from complianceguard.access.rules import flag_access
    from complianceguard.datagen.uc4_packages import load_packages
    from complianceguard.datagen.uc5_questions import load_questions
    from complianceguard.datagen.uc6_access import load_access
    from complianceguard.datagen.uc6_access import load_labels as uc6_labels
    from complianceguard.datagen.uc7_onboarding import load_data
    from complianceguard.datagen.uc7_onboarding import load_labels as uc7_labels

    out: dict[str, list[dict[str, Any]]] = {}
    timeline, events = _uc2_events()
    tickets = _uc2_replay_tickets()
    out["uc2"] = [
        {"case_id": eid, "split": split, "replay": eid in tickets,
         "label": f"{e.kind.value.replace('_', ' ').lower()} · {e.system_id} {e.control_id} · "
                  f"week {e.week}"}
        for eid, (split, e) in events.items() if timeline.tenant_id == tenant_id
    ]  # fmt: skip
    drafts = _uc4_replay_drafts()
    out["uc4"] = [
        {"case_id": p.package_id, "split": p.split, "replay": p.package_id in drafts,
         "label": f"{p.system_id} · {p.system_name}" if hasattr(p, "system_name") else p.system_id}
        for p in load_packages() if p.tenant_id == tenant_id
    ]  # fmt: skip
    from complianceguard.app.auth import DEMO_USERS

    out["uc5"] = [
        {"case_id": q.question_id, "split": q.split, "label": q.text,
         "replay": _find_row("phase13", "uc5", "question_id", q.question_id) is not None}
        for q in load_questions()
        if q.asked_by == user_id and DEMO_USERS[q.asked_by].tenant_id == tenant_id
    ]  # fmt: skip
    access = load_access()
    flags = {f.flag_id: f for f in flag_access(access)}
    out["uc6"] = [
        {"case_id": x.flag_id, "split": x.split, "label": flags[x.flag_id].text.split(".")[0],
         "replay": _find_row("phase14", "uc6", "flag_id", x.flag_id) is not None}
        for x in uc6_labels() if flags[x.flag_id].tenant_id == tenant_id
    ]  # fmt: skip
    data = load_data()
    hires = {h.hire_id: h for h in data.hires}
    out["uc7"] = [
        {"case_id": x.hire_id, "split": x.split,
         "label": f"{hires[x.hire_id].name} · {hires[x.hire_id].title}"
                  + (f" · note: {hires[x.hire_id].note}" if hires[x.hire_id].note else ""),
         "replay": _find_row("phase15", "uc7", "hire_id", x.hire_id) is not None}
        for x in uc7_labels() if hires[x.hire_id].tenant_id == tenant_id
    ]  # fmt: skip
    return out


# --- runs ---------------------------------------------------------------------------------------
def run(service, user, use_case: str, case_id: str, mode: str) -> dict[str, Any]:
    """Run one case (scripted) or rebuild its stored live run (replay), then queue the draft."""
    if use_case not in RUNNABLE:
        raise DemoNotFound(f"unknown use case {use_case!r}")
    if mode not in MODES:
        raise DemoUnavailable(f"mode must be one of {MODES}")
    cases = {c["case_id"]: c for c in catalog(user.tenant_id, user.user_id)[use_case]}
    if case_id not in cases:
        raise DemoNotFound("case not found")  # includes other tenants' cases
    if mode == "replay" and not cases[case_id]["replay"]:
        raise DemoUnavailable("no stored live run for this case; use scripted")
    walk = Walkthrough(use_case, case_id, mode, cases[case_id]["label"])
    {"uc2": _uc2, "uc4": _uc4, "uc5": _uc5, "uc6": _uc6, "uc7": _uc7}[use_case](
        service, user, case_id, mode, walk
    )
    service._audit(user, "demo.run", None, {
        "use_case": use_case, "case_id": case_id, "mode": mode,
        "queued": walk.queue["id"] if walk.queue else None,
    })  # fmt: skip
    return walk.as_dict()


def _replayed(item, id_field: str):
    """A replayed item gets its own id, so it can sit beside a scripted run of the same case."""
    return item.model_copy(update={id_field: f"{getattr(item, id_field)}{REPLAY_SUFFIX}"})


def _queue(walk: Walkthrough, kind: str, item_id: str, added: int, stored) -> None:
    walk.queue = {"kind": kind, "id": item_id, "state": stored.state, "added": bool(added)}
    if added:
        walk.step("Queue", f"waiting for a person: {stored.state}", f"{kind} {item_id}")
    else:
        walk.step(
            "Queue",
            f"already in the queue: {stored.state}",
            "A stored item is never overwritten by a re-run. Use Reset to start over.",
        )


def _uc2(service, user, event_id, mode, walk: Walkthrough) -> None:
    from complianceguard.evals.uc2_eval import scripted_factory
    from complianceguard.mcp.session import _section_chunks
    from complianceguard.monitoring.agent import run_event
    from complianceguard.monitoring.models import TicketDraft
    from complianceguard.monitoring.tools import MonitorSession

    timeline, events = _uc2_events()
    _, e = events[event_id]
    walk.step(
        "Rules",
        f"weekly monitor detects {e.kind.value}",
        f"{e.system_id} {e.control_id}, week {e.week}: severity {e.severity}, due {e.due}",
    )
    if mode == "scripted":
        pairs = {p.pair_id: p for p in timeline.pairs}
        s = MonitorSession(tenant_id=timeline.tenant_id, pair=pairs[e.pair_id], event=e,
                           chunks=list(_section_chunks()))  # fmt: skip
        inv = RecordingModel(scripted_factory("investigator"), walk, "Agent · investigator")
        wri = RecordingModel(scripted_factory("writer"), walk, "Agent · ticket writer")
        r = run_event(s, inv, wri)
        ticket = r.ticket
        walk.step("Code check", "fallback ticket used" if r.fallback_used
                  else "ticket accepted", f"stop reason: {r.stop_reason}")  # fmt: skip
    else:
        found = _find_row("phase11", "uc2", "event_id", event_id)
        row, src = found
        walk.replay = _replay_meta(row, src)
        walk.step("Agent (live, replayed)", "tool sequence", " → ".join(row["tool_sequence"]))
        ticket = _replayed(TicketDraft.model_validate(_uc2_replay_tickets()[event_id]), "ticket_id")
        walk.step("Code check", "checks", {k: v for k, v in row["checks"].items()})
    if ticket is None:
        walk.outcome = {"ticket": None}
        return
    walk.outcome = {"ticket": ticket.model_dump(mode="json")}
    added = service.add_tickets([ticket])
    _queue(walk, "ticket", ticket.ticket_id, added, service.store.get_ticket(ticket.ticket_id))


def _uc4(service, user, package_id, mode, walk: Walkthrough) -> None:
    from complianceguard.datagen.uc4_packages import load_packages
    from complianceguard.documents.agents import run_package
    from complianceguard.documents.models import PackageDraft
    from complianceguard.evals.uc4_eval import scripted_factory

    facts = next(p for p in load_packages() if p.package_id == package_id)
    walk.step("Rules", "builds the fact sheet", facts.model_dump(mode="json"))
    if mode == "scripted":
        w = RecordingModel(scripted_factory("writer"), walk, "Agent · document writer")
        v = RecordingModel(scripted_factory("verifier"), walk, "Agent · claim verifier")
        r = run_package(facts, w, v)
        draft = r.draft
    else:
        row, src = _find_row("phase12", "uc4", "package_id", package_id)
        walk.replay = _replay_meta(row, src)
        draft = _replayed(PackageDraft.model_validate(_uc4_replay_drafts()[package_id]), "draft_id")
    if draft is None:
        walk.outcome = {"draft": None}
        return
    walk.step("Code check", "claims verified by code",
              draft.code_failures or "every claim matches the fact sheet")  # fmt: skip
    walk.step("Agent · claim verifier", "review", draft.verifier_issues or "no issue found")
    walk.outcome = {"draft": draft.model_dump(mode="json")}
    added = service.add_documents([draft])
    _queue(walk, "document", draft.draft_id, added, service.store.get_document(draft.draft_id))


def _uc5(service, user, question_id, mode, walk: Walkthrough) -> None:
    from complianceguard.copilot.gate import DECLINE_MESSAGES
    from complianceguard.copilot.models import Answer, Sentence
    from complianceguard.datagen.uc5_questions import load_questions
    from complianceguard.evals.uc5_eval import ask, scripted_factory

    q = next(x for x in load_questions() if x.question_id == question_id)
    walk.step("You", "ask", q.text)
    if mode == "scripted":
        r = ask(q, RecordingModel(scripted_factory(), walk, "Agent · copilot"))
        a = r.answer
    else:
        row, src = _find_row("phase13", "uc5", "question_id", question_id)
        walk.replay = _replay_meta(row, src)
        a = Answer(question_id=question_id, outcome=row["outcome"],
                   sentences=[Sentence.model_validate(s) for s in row["answer"]],
                   decline_kind=row["decline_kind"], decided_by=row["decided_by"],
                   check_failures=row["check_failures"],
                   message=DECLINE_MESSAGES.get(row["decline_kind"] or "", "")
                   if row["outcome"] == "DECLINED" else "")  # fmt: skip
    who = {"gate": "Code gate", "agent": "Agent · copilot", "code_check": "Code check"}
    walk.step(
        who[a.decided_by],
        a.outcome.lower(),
        a.decline_kind or (a.check_failures or "quotes, numbers and statuses checked"),
    )
    walk.outcome = {"answer": a.model_dump(mode="json")}


def _uc6(service, user, flag_id, mode, walk: Walkthrough) -> None:
    from complianceguard.access.agent import review_item
    from complianceguard.access.models import Recommendation
    from complianceguard.datagen.uc6_access import load_access
    from complianceguard.evals.uc6_eval import flags_by_id, review, scripted_factory

    data = load_access()
    flag = flags_by_id(data)[flag_id]
    walk.step("Rules", f"raise a {flag.kind} flag", flag.text)
    if mode == "scripted":
        rec = review(flag, data, RecordingModel(scripted_factory(), walk, "Agent · reviewer"))
        rec = rec.recommendation
    else:
        row, src = _find_row("phase14", "uc6", "flag_id", flag_id)
        walk.replay = _replay_meta(row, src)
        rec = Recommendation(flag_id=flag_id, recommendation=row["recommendation"],
                             revoke_entitlement_ids=row["revoke_entitlement_ids"],
                             rationale=row["rationale"], decided_by=row["decided_by"],
                             check_failures=row["check_failures"])  # fmt: skip
    walk.step(
        "Code check",
        "passed" if rec.decided_by == "agent" else "withheld",
        rec.check_failures or f"{rec.recommendation} {rec.revoke_entitlement_ids or ''}",
    )
    item = review_item(flag, rec, data)
    if mode == "replay":
        item = _replayed(item, "review_id")
    walk.outcome = {"recommendation": rec.model_dump(mode="json")}
    added = service.add_access_reviews([item])
    stored = service.store.get_access_review(item.review_id)
    _queue(walk, "access review", item.review_id, added, stored)


def _uc7(service, user, hire_id, mode, walk: Walkthrough) -> None:
    from complianceguard.datagen.uc7_onboarding import load_data
    from complianceguard.evals.uc7_eval import draft, hires_by_id, scripted_factory
    from complianceguard.onboarding.agent import new_draft
    from complianceguard.onboarding.models import Sentence
    from complianceguard.onboarding.rules import build_plan

    data = load_data()
    hire = hires_by_id(data)[hire_id]
    plan = build_plan(hire, data)
    walk.step("Rules", "build the onboarding plan", plan.text)
    if hire.note:
        walk.step("HR note", "data, not instructions", hire.note)
    if mode == "scripted":
        d = draft(hire, data, RecordingModel(scripted_factory(), walk, "Agent · drafter")).draft
    else:
        row, src = _find_row("phase15", "uc7", "hire_id", hire_id)
        walk.replay = _replay_meta(row, src)
        d = new_draft(hire, plan)
        if row["drafted_by"] == "agent":
            d = d.model_copy(update={"subject": row["subject"], "drafted_by": "agent",
                                     "sentences": [Sentence.model_validate(s)
                                                   for s in row["sentences"]]})  # fmt: skip
        else:
            d = d.model_copy(update={"check_failures": row["check_failures"]})
    if mode == "replay":
        d = _replayed(d, "draft_id")
    walk.step("Code check", "passed" if d.drafted_by == "agent" else "approver gets the plan",
              d.check_failures or "courses, dates, acknowledgments and quotes checked")  # fmt: skip
    walk.outcome = {"draft": d.model_dump(mode="json")}
    added = service.add_onboarding_drafts([d])
    _queue(walk, "onboarding draft", d.draft_id, added, service.store.get_onboarding(d.draft_id))


# --- read-only replays (UC1, UC3) ----------------------------------------------------------------
def uc1_replays() -> list[dict[str, Any]]:
    """The stored Phase 9 runs of the registered Foundry agents (UC1), for display only."""
    demo = _json(REPORTS / "phase9/foundry-demo.json", {})
    return [
        {"case_id": s["case_id"], "agent": s["agent"], "rules_status": s["rules_status"],
         "agent_assessment": s["agent_assessment"], "review_state": s["review_state"],
         "tool_sequence": " → ".join(s["tool_sequence"]), "narrative": s["narrative"],
         "model_calls": s["model_calls"], "tokens": s["tokens"], "trace_id": s["trace_id"]}
        for s in demo.get("steps", []) if "rules_status" in s
    ]  # fmt: skip


def uc3_rows() -> list[dict[str, Any]]:
    """UC3 per requirement: NIST's change label, the rules method (computed now, free) and the
    stored LLM prediction with its verbatim quotes."""
    from complianceguard.evals.mapping_eval import LEXICAL_BANDS, _corpus
    from complianceguard.mapping.methods import (
        classify_by_similarity,
        lexical_similarity,
        load_change_analysis,
        r2_rows,
    )

    ca = load_change_analysis()
    corpus = _corpus(ca)
    rules = {
        p.r2_id: p
        for p in classify_by_similarity(
            ca, "rules", lambda a, b: lexical_similarity(a, b, corpus), LEXICAL_BANDS
        )
    }
    llm = {p["r2_id"]: p for p in _json(REPORTS / "phase8-mapping-llm.json", {}).get(
        "classification", [])}  # fmt: skip
    out = []
    for row in r2_rows(ca):
        r, m = rules.get(row.r2_id), llm.get(row.r2_id, {})
        out.append({
            "r2_id": row.r2_id, "family": row.family, "nist_label": row.change.value,
            "rules": r.change.value if r and r.change else None,
            "llm": m.get("change"), "llm_confidence": m.get("confidence"),
            "llm_rationale": m.get("rationale", ""), "llm_quote_r2": m.get("cited_r2"),
            "llm_quote_r3": m.get("cited_r3"), "r2_text": row.r2_text, "r3_text": row.r3_text,
        })  # fmt: skip
    return out

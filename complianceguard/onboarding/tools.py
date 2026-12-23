"""UC7 drafter tools. Read-only, scoped by a trusted session (tenant from the app), never by model
arguments. One terminal tool, submit_draft; there is no send, assign or acknowledge tool."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import Field, ValidationError

from complianceguard.agents.prompt import _inline_refs
from complianceguard.monitoring.tools import expand_query
from complianceguard.onboarding.models import Hire, OnboardingData, Plan, Sentence, Source
from complianceguard.rag.retrievers import Bm25Retriever
from complianceguard.schemas.tools import ToolCallArgs

POLICY_K = 3


class GetCourseArgs(ToolCallArgs):
    course_id: str = Field(min_length=3, max_length=20)


class SearchPolicyArgs(ToolCallArgs):
    query: str = Field(min_length=2, max_length=300)


class SubmitDraftArgs(ToolCallArgs):
    subject: str = Field(min_length=3, max_length=150)
    sentences: list[Sentence] = Field(min_length=1, max_length=14)


ARGS: dict[str, type[ToolCallArgs]] = {
    "get_course": GetCourseArgs,
    "search_policy": SearchPolicyArgs,
    "submit_draft": SubmitDraftArgs,
}
DESCRIPTIONS = {
    "get_course": "One course from the training catalog: what it covers. Returns a citable source.",
    "search_policy": "Search your organization's approved policies. Returns passages with ids.",
    "submit_draft": "Submit the welcome message and training plan: a subject and sentences, each "
    "citing returned sources with verbatim quotes. Code checks every course, date, number and "
    "quote; a GRC leader approves it. Nothing is sent by the application.",
}
TERMINAL = frozenset({"submit_draft"})


def tool_specs() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "name": n,
            "description": DESCRIPTIONS[n],
            "parameters": _inline_refs(ARGS[n].model_json_schema()),
            "strict": False,
        }
        for n in ARGS
    ]


@dataclass
class DraftSession:
    """Trusted scope for one person: tenant, their plan and the policy index, fixed by the app."""

    tenant_id: str
    data: OnboardingData
    retriever: Bm25Retriever
    hire: Hire
    plan: Plan
    retrieved: dict[str, Source] = field(default_factory=dict)
    final: SubmitDraftArgs | None = None

    def __post_init__(self) -> None:
        if self.hire.tenant_id != self.tenant_id or self.plan.tenant_id != self.tenant_id:
            raise ValueError("hire belongs to another tenant")
        src = Source(source_id=f"plan:{self.hire.hire_id}", kind="plan",
                     tenant_id=self.tenant_id, text=self.plan.text)  # fmt: skip
        self.retrieved[src.source_id] = src


def _out(status: str, **kw: Any) -> str:
    return json.dumps({"status": status, **kw})


def course_text(c) -> str:
    return f"Course {c.course_id} ({c.title}): {c.summary}"


def execute(session: DraftSession, name: str, raw_args: str) -> str:
    if name not in ARGS:
        return _out("UNKNOWN_TOOL", error=f"no tool {name!r}")
    if session.final is not None:
        return _out("PRECONDITION", error="the run has already ended")
    try:
        args = ARGS[name].model_validate(json.loads(raw_args or "{}"))
    except (ValidationError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return _out("INVALID_ARGUMENTS", error=str(exc)[:500])
    if name == "get_course":
        c = next((c for c in session.data.courses if c.course_id == args.course_id.strip()), None)
        if c is None:
            return _out("NOT_FOUND", error=f"no course {args.course_id!r} in the catalog")
        src = Source(source_id=f"course:{c.course_id}", kind="course", text=course_text(c))
        session.retrieved[src.source_id] = src
        return _out("OK", course={"source_id": src.source_id, "text": src.text})
    if name == "search_policy":
        hits = session.retriever.search(expand_query(args.query), session.tenant_id, k=POLICY_K)
        found = []
        for h in hits:
            src = Source(source_id=h.chunk.chunk_id, kind="policy",
                         tenant_id=h.chunk.tenant_id, text=h.chunk.text)  # fmt: skip
            session.retrieved[src.source_id] = src
            found.append({"source_id": src.source_id, "text": src.text})
        return _out("OK", passages=found)
    session.final = args
    return _out("OK", note="received; code checks run next")


_RETRIEVER: Bm25Retriever | None = None


def policy_retriever() -> Bm25Retriever:
    global _RETRIEVER
    if _RETRIEVER is None:
        from complianceguard.mcp.session import _section_chunks

        _RETRIEVER = Bm25Retriever([c for c in _section_chunks() if c.citable])
    return _RETRIEVER


def build_session(hire: Hire, plan: Plan, data: OnboardingData) -> DraftSession:
    return DraftSession(hire.tenant_id, data, policy_retriever(), hire, plan)

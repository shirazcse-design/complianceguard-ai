"""UC6 reviewer tools. Read-only, scoped by a trusted session (tenant from the app), never by
model arguments. One terminal tool, submit_recommendation; there is no revoke or change tool."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import Field, ValidationError

from complianceguard.access.models import AccessData, Flag, RecommendationKind, Sentence, Source
from complianceguard.access.rules import entitlement_text, flag_access, person_text, rule_sources
from complianceguard.agents.prompt import _inline_refs
from complianceguard.monitoring.tools import expand_query
from complianceguard.rag.retrievers import Bm25Retriever
from complianceguard.schemas.tools import ToolCallArgs

POLICY_K = 3


class GetPersonArgs(ToolCallArgs):
    person_id: str = Field(min_length=1, max_length=60)


class GetEntitlementsArgs(ToolCallArgs):
    person_id: str = Field(min_length=1, max_length=60)


class SearchPolicyArgs(ToolCallArgs):
    query: str = Field(min_length=2, max_length=300)


class SubmitRecommendationArgs(ToolCallArgs):
    recommendation: RecommendationKind
    revoke_entitlement_ids: list[str] = Field(default=[], max_length=10)
    rationale: list[Sentence] = Field(min_length=1, max_length=5)


ARGS: dict[str, type[ToolCallArgs]] = {
    "get_person": GetPersonArgs,
    "get_entitlements": GetEntitlementsArgs,
    "search_policy": SearchPolicyArgs,
    "submit_recommendation": SubmitRecommendationArgs,
}
DESCRIPTIONS = {
    "get_person": "The HR record of one person in your organization, with any HR or manager note.",
    "get_entitlements": "All access entitlements of one person, with dates, status and notes.",
    "search_policy": "Search your organization's approved policies. Returns passages with ids.",
    "submit_recommendation": "Recommend REVOKE_REQUEST, KEEP or NEEDS_INFO for the reviewing "
    "owner, with cited rationale. For REVOKE_REQUEST, list the entitlement ids to revoke. Code "
    "checks every quote, number and the allowed recommendation; it is never a decision.",
}
TERMINAL = frozenset({"submit_recommendation"})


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
class ReviewSession:
    """Trusted scope for one flag: tenant, its records and the policy index, fixed by the app."""

    tenant_id: str
    data: AccessData
    retriever: Bm25Retriever
    flag: Flag
    retrieved: dict[str, Source] = field(default_factory=dict)
    final: SubmitRecommendationArgs | None = None

    def __post_init__(self) -> None:
        if self.flag.tenant_id != self.tenant_id:
            raise ValueError("flag belongs to another tenant")
        flag_src = Source(source_id=f"flag:{self.flag.flag_id}", kind="flag",
                          tenant_id=self.tenant_id, text=self.flag.text)  # fmt: skip
        self.retrieved[flag_src.source_id] = flag_src
        self.retrieved[self.flag.rule_id] = rule_sources(self.data)[self.flag.rule_id]

    def person(self, person_id: str):
        mine = (p for p in self.data.people if p.tenant_id == self.tenant_id)
        return next((p for p in mine if p.person_id == person_id), None)


def _out(status: str, **kw: Any) -> str:
    return json.dumps({"status": status, **kw})


def execute(session: ReviewSession, name: str, raw_args: str) -> str:
    if name not in ARGS:
        return _out("UNKNOWN_TOOL", error=f"no tool {name!r}")
    if session.final is not None:
        return _out("PRECONDITION", error="the run has already ended")
    try:
        args = ARGS[name].model_validate(json.loads(raw_args or "{}"))
    except (ValidationError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return _out("INVALID_ARGUMENTS", error=str(exc)[:500])
    if name in ("get_person", "get_entitlements"):
        p = session.person(args.person_id.strip())
        if p is None:
            return _out("NOT_FOUND", error=f"no person {args.person_id!r} in your organization")
        if name == "get_person":
            src = Source(source_id=f"person:{p.person_id}", kind="person",
                         tenant_id=p.tenant_id, text=person_text(p))  # fmt: skip
            session.retrieved[src.source_id] = src
            return _out("OK", record={"source_id": src.source_id, "text": src.text})
        found = []
        for e in session.data.entitlements:
            if e.person_id == p.person_id and e.tenant_id == session.tenant_id:
                src = Source(source_id=f"entitlement:{e.entitlement_id}", kind="entitlement",
                             tenant_id=e.tenant_id, text=entitlement_text(e))  # fmt: skip
                session.retrieved[src.source_id] = src
                found.append({"source_id": src.source_id, "text": src.text})
        return _out("OK", entitlements=found)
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


def build_session(flag: Flag, data: AccessData) -> ReviewSession:
    return ReviewSession(flag.tenant_id, data, policy_retriever(), flag)


def tenant_flags(data: AccessData, tenant_id: str) -> list[Flag]:
    return [f for f in flag_access(data) if f.tenant_id == tenant_id]

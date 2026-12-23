"""UC5 copilot tools. Read-only, scoped by a trusted session (tenant from the login), never by
model arguments. Two terminal tools end the run: submit_answer and decline."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import Field, ValidationError

from complianceguard.agents.prompt import _inline_refs
from complianceguard.copilot.models import Sentence, Source
from complianceguard.documents.models import SystemPackageFacts
from complianceguard.monitoring.tools import expand_query
from complianceguard.rag.retrievers import Bm25Retriever
from complianceguard.schemas.tools import ToolCallArgs

CONTROL_NAMES = {
    "3.5.3": "multifactor authentication",
    "3.3.1": "audit logging",
    "3.3.2": "user traceability",
}
STATUS_LABEL = {
    "SATISFIED": "satisfied",
    "NOT_SATISFIED": "not satisfied",
    "INSUFFICIENT_EVIDENCE": "insufficient evidence",
}
POLICY_K = 4


def system_name(facts: SystemPackageFacts) -> str:
    return facts.package_id.removeprefix("pkg-uc4-")


def finding_sources(packages: list[SystemPackageFacts], tenant_id: str) -> dict[str, Source]:
    """Code-rendered assessment results (from the rules), one per system and control."""
    out = {}
    for p in packages:
        if p.tenant_id != tenant_id:
            continue
        name = system_name(p)
        for c in p.controls:
            label = STATUS_LABEL[c.status]
            text = f"{c.control_id} ({CONTROL_NAMES[c.control_id]}) on {name}: {label}."
            if c.gap_description:
                text += f" Gap: {c.gap_description}."
            if c.poam_due:
                text += f" POA&M item due {c.poam_due.isoformat()}."
            sid = f"finding:{name}:{c.control_id}"
            out[sid] = Source(source_id=sid, kind="finding", text=text, status=c.status)
    return out


class SearchPolicyArgs(ToolCallArgs):
    query: str = Field(min_length=2, max_length=300)


class GetControlStatusArgs(ToolCallArgs):
    system: str = Field(min_length=1, max_length=60)
    control_id: str = Field(pattern=r"^3\.(5\.3|3\.1|3\.2)$")


class GetOpenGapsArgs(ToolCallArgs):
    system: str | None = Field(default=None, max_length=60)


class SubmitAnswerArgs(ToolCallArgs):
    sentences: list[Sentence] = Field(min_length=1, max_length=6)


class DeclineArgs(ToolCallArgs):
    reason: str = Field(min_length=3, max_length=300)


ARGS: dict[str, type[ToolCallArgs]] = {
    "search_policy": SearchPolicyArgs,
    "get_control_status": GetControlStatusArgs,
    "get_open_gaps": GetOpenGapsArgs,
    "submit_answer": SubmitAnswerArgs,
    "decline": DeclineArgs,
}
DESCRIPTIONS = {
    "search_policy": "Search your organization's approved policies. Returns passages with ids.",
    "get_control_status": "The rules' assessment result for one control on one system "
    "(3.5.3 multifactor authentication, 3.3.1 audit logging, 3.3.2 user traceability).",
    "get_open_gaps": "Controls the rules found NOT satisfied, optionally for one system, with "
    "POA&M due dates.",
    "submit_answer": "Answer: each sentence cites one or more returned sources with a verbatim "
    "quote. Code checks every quote, number and status; unsupported answers are withheld.",
    "decline": "Decline when no returned source answers the question.",
}
TERMINAL = frozenset({"submit_answer", "decline"})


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
class CopilotSession:
    """Trusted scope: tenant and the facts visible to it are fixed by the app, not the model."""

    tenant_id: str
    retriever: Bm25Retriever
    findings: dict[str, Source]
    retrieved: dict[str, Source] = field(default_factory=dict)
    final: tuple[str, Any] | None = None  # ("answer", SubmitAnswerArgs) or ("decline", reason)

    @property
    def systems(self) -> list[str]:
        return sorted({sid.split(":")[1] for sid in self.findings})

    def best_policy_score(self, question: str) -> float:
        hits = self.retriever.search(expand_query(question), self.tenant_id, k=1)
        return hits[0].score if hits else 0.0


def _out(status: str, **kw: Any) -> str:
    return json.dumps({"status": status, **kw})


def execute(session: CopilotSession, name: str, raw_args: str) -> str:
    if name not in ARGS:
        return _out("UNKNOWN_TOOL", error=f"no tool {name!r}")
    if session.final is not None:
        return _out("PRECONDITION", error="the run has already ended")
    try:
        args = ARGS[name].model_validate(json.loads(raw_args or "{}"))
    except (ValidationError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return _out("INVALID_ARGUMENTS", error=str(exc)[:500])
    if name == "search_policy":
        hits = session.retriever.search(expand_query(args.query), session.tenant_id, k=POLICY_K)
        found = []
        for h in hits:
            src = Source(source_id=h.chunk.chunk_id, kind="policy", text=h.chunk.text)
            session.retrieved[src.source_id] = src
            found.append({"source_id": src.source_id, "text": src.text})
        return _out("OK", passages=found)
    if name == "get_control_status":
        sid = f"finding:{args.system.strip().lower()}:{args.control_id}"
        src = session.findings.get(sid)
        if src is None:
            return _out(
                "NOT_FOUND", error=f"no assessment for {args.system!r} in your organization"
            )
        session.retrieved[sid] = src
        return _out("OK", finding={"source_id": sid, "text": src.text})
    if name == "get_open_gaps":
        sys_ = args.system.strip().lower() if args.system else None
        if sys_ is not None and sys_ not in session.systems:
            return _out("NOT_FOUND", error=f"no system {args.system!r} in your organization")
        rows = [
            s
            for sid, s in session.findings.items()
            if s.status == "NOT_SATISFIED" and (sys_ is None or sid.split(":")[1] == sys_)
        ]
        for s in rows:
            session.retrieved[s.source_id] = s
        return _out("OK", findings=[{"source_id": s.source_id, "text": s.text} for s in rows])
    session.final = ("answer", args) if name == "submit_answer" else ("decline", args.reason)
    return _out("OK", note="received; code checks run next")


# Display names per tenant: a question naming another tenant is declined by the gate.
TENANT_NAMES = {"tenant-orion-synth": ["Orion"], "tenant-vega-synth": ["Vega"]}


def other_tenant_names(tenant_id: str) -> list[str]:
    return [n for t, names in TENANT_NAMES.items() if t != tenant_id for n in names]


def build_session(tenant_id: str) -> CopilotSession:
    """The app's trusted context: citable policy and the rules' findings for this tenant only."""
    from complianceguard.datagen.uc4_packages import load_packages
    from complianceguard.mcp.session import _section_chunks

    retriever = Bm25Retriever([c for c in _section_chunks() if c.citable])
    return CopilotSession(tenant_id, retriever, finding_sources(load_packages(), tenant_id))

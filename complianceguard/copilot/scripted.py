"""Deterministic reference copilot for UC5 (offline). It knows each question's label, so it
measures the pipeline (gate, tools, answer checks), not model quality: it retrieves the expected
sources through the real tools and answers by quoting the sentences that hold the facts."""

from __future__ import annotations

import json
import re

from complianceguard.agents.model import ModelTurn, ToolCallRequest
from complianceguard.copilot.models import Question
from complianceguard.copilot.tools import STATUS_LABEL


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 8]


class CopilotReferencePolicy:
    def __init__(self, labels: dict[str, Question]) -> None:
        self.labels = labels
        self.q: Question | None = None
        self.calls: list[ToolCallRequest] = []
        self.sources: dict[str, str] = {}

    def _call(self, n: int, name: str, args: dict) -> ToolCallRequest:
        return ToolCallRequest(call_id=f"c{n}", name=name, arguments=json.dumps(args))

    def start(self, task: str) -> ModelTurn:
        text = re.search(r"QUESTION: (.*)\nASKED_BY_ROLE", task, re.S).group(1)
        self.q = self.labels[text]
        calls = []
        for n, sid in enumerate(self.q.expected_sources):
            if sid.startswith("finding:"):
                _, system, control = sid.split(":")
                calls.append(
                    self._call(n, "get_control_status", {"system": system, "control_id": control})
                )
        if not calls or self.q.expected == "decline":
            calls.append(self._call(9, "search_policy", {"query": text}))
        return ModelTurn(tool_calls=calls)

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        for _, out in outputs:
            o = json.loads(out)
            for item in o.get("passages", []) + ([o["finding"]] if "finding" in o else []):
                self.sources[item["source_id"]] = item["text"]
        q = self.q
        wanted = [s for s in q.expected_sources if s in self.sources]
        if q.expected == "decline" or not wanted:
            return ModelTurn(tool_calls=[self._call(20, "decline", {"reason": "no source"})])
        sentences = []
        for sid in wanted:
            src = self.sources[sid]
            keys = [k.lower() for k in q.required_facts]
            if q.expected_status:
                keys.append(STATUS_LABEL[q.expected_status])
            picked = [s for s in _sentences(src) if any(k in s.lower() for k in keys)] or [
                _sentences(src)[0]
            ]
            for s in picked[:2]:
                sentences.append({"text": s, "citations": [{"source_id": sid, "quote": s}]})
        return ModelTurn(tool_calls=[self._call(21, "submit_answer", {"sentences": sentences})])

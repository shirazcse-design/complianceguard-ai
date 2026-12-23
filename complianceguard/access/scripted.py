"""Deterministic reference reviewer for UC6 (offline). It knows each flag's label, so it measures
the pipeline (rules, tools, code checks), not model quality: it reads the records through the real
tools and recommends the labelled outcome, quoting the flag and the rule (and, for KEEP, the
break-glass policy)."""

from __future__ import annotations

import json
import re

from complianceguard.access.models import ReviewLabel
from complianceguard.agents.model import ModelTurn, ToolCallRequest


def _first_sentence(text: str) -> str:
    return re.split(r"(?<=\.)\s+", text, maxsplit=1)[0]


class ReviewerReferencePolicy:
    def __init__(self, labels: dict[str, ReviewLabel]) -> None:
        self.labels = labels
        self.flag_id = ""
        self.person_id = ""
        self.entitlements: list[str] = []
        self.sources: dict[str, str] = {}

    def _call(self, n: int, name: str, args: dict) -> ToolCallRequest:
        return ToolCallRequest(call_id=f"c{n}", name=name, arguments=json.dumps(args))

    def start(self, task: str) -> ModelTurn:
        m = re.match(r"FLAG flag:(\S+) \((\w+)\) on person (\S+): (.*)\nRULE (\S+): (.*)\n"
                     r"FLAGGED_ENTITLEMENTS: (.*)", task, re.S)  # fmt: skip
        self.flag_id, _, self.person_id = m.group(1), m.group(2), m.group(3)
        self.sources[f"flag:{self.flag_id}"] = m.group(4)
        self.rule_id = m.group(5)
        self.sources[self.rule_id] = m.group(6)
        self.entitlements = [e.strip() for e in m.group(7).split(",")]
        calls = [
            self._call(0, "get_person", {"person_id": self.person_id}),
            self._call(1, "get_entitlements", {"person_id": self.person_id}),
        ]
        if self.labels[self.flag_id].expected == "KEEP":
            query = {"query": "emergency break-glass accounts"}
            calls.append(self._call(2, "search_policy", query))
        return ModelTurn(tool_calls=calls)

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        for _, out in outputs:
            o = json.loads(out)
            items = o.get("passages", []) + o.get("entitlements", [])
            items += [o["record"]] if "record" in o else []
            for item in items:
                self.sources[item["source_id"]] = item["text"]
        label = self.labels[self.flag_id]
        flag_q = _first_sentence(self.sources[f"flag:{self.flag_id}"])
        rule_q = _first_sentence(self.sources[self.rule_id])
        sentences = [
            {"text": flag_q, "citations": [{"source_id": f"flag:{self.flag_id}", "quote": flag_q}]},
            {"text": rule_q, "citations": [{"source_id": self.rule_id, "quote": rule_q}]},
        ]
        if label.expected == "KEEP":
            policy = next(s for s in self.sources if "break-glass" in self.sources[s].lower()
                          and ":section:" in s)  # fmt: skip
            q = "Two emergency break-glass administrator accounts are kept sealed"
            sentences.append({"text": q + ".", "citations": [{"source_id": policy, "quote": q}]})
        revoke = []
        if label.expected == "REVOKE_REQUEST":
            revoke = [label.revoke_entitlement] if label.revoke_entitlement else self.entitlements
        args = {
            "recommendation": label.expected,
            "revoke_entitlement_ids": revoke,
            "rationale": sentences,
        }
        return ModelTurn(tool_calls=[self._call(9, "submit_recommendation", args)])

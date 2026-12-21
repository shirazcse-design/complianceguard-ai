"""Deterministic reference policies for UC2 (offline). They follow the prompt contracts exactly,
so they measure the monitor, tools and harness, not model intelligence."""

from __future__ import annotations

import json
import re

from complianceguard.agents.model import ModelTurn, ToolCallRequest

POLICY_QUERY = {
    "EVIDENCE_EXPIRING": "{control} standard",
    "EVIDENCE_EXPIRED": "{control} standard",
    "STATUS_DRIFT": "{control} requirement standard",
    "EXEMPTION_VIOLATION": "multifactor authentication exemption CISO approval 90 days",
}
CONTROL_WORDS = {
    "3.5.3": "multifactor authentication privileged accounts network access",
    "3.3.1": "audit logging retention",
    "3.3.2": "unique user identifier shared accounts",
}


class _Base:
    def __init__(self) -> None:
        self.n = 0

    def _calls(self, *calls: tuple[str, dict]) -> ModelTurn:
        out = []
        for name, args in calls:
            self.n += 1
            out.append(ToolCallRequest(call_id=f"u{self.n}", name=name, arguments=json.dumps(args)))
        return ModelTurn(tool_calls=out)


class MonitorReferencePolicy(_Base):
    def start(self, task: str) -> ModelTurn:
        self.kind = re.search(r": (\w+) on system", task).group(1)
        self.control = re.search(r"control ([\d.]+)", task).group(1)
        self.stage = 0
        return self._calls(("get_event_details", {}), ("get_evidence_history", {"weeks_back": 4}))

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        self.stage += 1
        if self.stage == 1:
            query = POLICY_QUERY[self.kind].format(control=CONTROL_WORDS.get(self.control, ""))
            calls = [("search_policy", {"query": query})]
            if self.kind == "EXEMPTION_VIOLATION":
                calls.insert(0, ("get_exemptions", {}))
            return self._calls(*calls)
        return ModelTurn(
            text=f"Rules detected {self.kind} on control {self.control}. Facts gathered."
        )


class WriterReferencePolicy(_Base):
    def start(self, task: str) -> ModelTurn:
        h = json.loads(re.search(r"HANDOFF_JSON: (\{.*?\})\n", task, re.S).group(1))
        e = h["event"]
        ev_ids = [x["evidence_id"] for x in h["evidence"]][:3]
        chunk_ids = [c["chunk_id"] for c in h["citable_chunks"]][:2]
        what = e["kind"].replace("_", " ").lower()
        return self._calls(
            (
                "create_ticket_draft",
                {
                    "title": f"{what.capitalize()} on {e['system_id']} ({e['control_id']})"[:120],
                    "summary": f"The monitor detected {what} on {e['system_id']} for control "
                    f"{e['control_id']}: {e['detail']}. A reviewer should confirm and assign.",
                    "steps": [
                        "Confirm the finding with the system owner",
                        "Restore compliance or collect current authoritative evidence",
                        "Re-run the assessment and attach the result",
                    ],
                    "cited_evidence_ids": ev_ids,
                    "cited_chunk_ids": chunk_ids,
                },
            )
        )

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        return ModelTurn(text="Ticket drafted.")

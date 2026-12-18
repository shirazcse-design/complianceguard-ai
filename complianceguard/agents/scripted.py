"""Deterministic reference policy for offline harness evaluation.

It follows the prompt contract exactly (requirements + evidence → validate → one gap
investigation if insufficient → cited draft → remediation draft if NOT_SATISFIED → summary).
It measures the harness and tool layer, not model intelligence.
"""

from __future__ import annotations

import json
import re

from complianceguard.agents.model import ModelTurn, ToolCallRequest


class ReferencePolicy:
    def __init__(self) -> None:
        self.control = ""
        self.case = ""
        self.n = 0
        self.collected: list[str] = []
        self.citable: list[str] = []
        self.validation: dict | None = None
        self.investigated = False
        self.drafted = False
        self.remediated = False
        self.pending: list[str] = []

    def _calls(self, *calls: tuple[str, dict]) -> ModelTurn:
        out = []
        for name, args in calls:
            self.n += 1
            out.append(ToolCallRequest(call_id=f"c{self.n}", name=name, arguments=json.dumps(args)))
        self.pending = [name for name, _ in calls]
        return ModelTurn(tool_calls=out)

    def start(self, task: str) -> ModelTurn:
        self.control = re.search(r"^Control: (\d+(?:\.\d+)*)$", task, re.M).group(1)
        self.case = re.search(r"^Assessment case: (\S+)$", task, re.M).group(1)
        c = {"control_id": self.control}
        return self._calls(("get_control_requirements", c), ("collect_evidence", c))

    def _absorb(self, outputs: list[tuple[str, str]]) -> None:
        for _, raw in outputs:
            result = json.loads(raw)
            data = result.get("data") or {}
            for chunk in data.get("framework", []) + data.get("tenant_policies", []):
                if chunk["citable"] and chunk["chunk_id"] not in self.citable:
                    self.citable.append(chunk["chunk_id"])
            for item in data.get("evidence", []) + data.get("configuration_exports", []):
                if item["evidence_id"] not in self.collected:
                    self.collected.append(item["evidence_id"])
            if "objective_results" in data:
                self.validation = data

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        self._absorb(outputs)
        c = {"control_id": self.control}
        last = self.pending
        if "collect_evidence" in last or "get_system_configuration" in last:
            return self._calls(("validate_evidence", c))
        if "validate_evidence" in last:
            v = self.validation or {}
            if v.get("status") == "INSUFFICIENT_EVIDENCE" and not self.investigated:
                self.investigated = True
                return self._calls(("get_system_configuration", c))
            self.drafted = True
            status = v.get("status")
            narrative = (
                f"Deterministic validation found {status} for control {self.control} "
                f"(sufficiency {v.get('sufficiency')}). "
                + (f"Gap: {v.get('gap_description')}. " if v.get("gap_description") else "")
                + "Reviewer should confirm the cited evidence reflects current configuration."
            )
            draft = (
                "create_assessment_draft",
                {
                    **c,
                    "narrative": narrative,
                    "cited_evidence_ids": v.get("supporting_evidence_ids") or [],
                    "cited_chunk_ids": self.citable[:2],
                    "agent_assessment": status,
                    "idempotency_key": f"{self.case}-{self.control}",
                },
            )
            if status == "NOT_SATISFIED":  # prompt v2: remediation in the same turn
                self.remediated = True
                remediation = (
                    "create_remediation_draft",
                    {**c, "steps": ["Close the gaps listed in the assessment draft",
                                    "Re-export configuration evidence after the change"],
                     "idempotency_key": f"{self.case}-{self.control}-rem"},
                )  # fmt: skip
                return self._calls(draft, remediation)
            return self._calls(draft)
        if "create_assessment_draft" in last:
            if (self.validation or {}).get("status") == "NOT_SATISFIED" and not self.remediated:
                self.remediated = True
                return self._calls(
                    (
                        "create_remediation_draft",
                        {**c, "steps": ["Close the gaps listed in the assessment draft",
                                        "Re-export configuration evidence after the change"],
                         "idempotency_key": f"{self.case}-{self.control}-rem"},
                    )
                )  # fmt: skip
        return ModelTurn(text=f"Draft submitted for {self.control}.")


class InvestigatorReferencePolicy(ReferencePolicy):
    """Reference investigator: the reference workflow up to final validation, then a summary."""

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        self._absorb(outputs)
        c = {"control_id": self.control}
        last = self.pending
        if "collect_evidence" in last or "get_system_configuration" in last:
            return self._calls(("validate_evidence", c))
        if "validate_evidence" in last:
            v = self.validation or {}
            if v.get("status") == "INSUFFICIENT_EVIDENCE" and not self.investigated:
                self.investigated = True
                return self._calls(("get_system_configuration", c))
        return ModelTurn(text=f"Validation complete for {self.control}.")


class WriterReferencePolicy:
    """Reference writer: drafts from the structured handoff only."""

    def __init__(self) -> None:
        self.n = 0
        self.done = False

    def start(self, task: str) -> ModelTurn:
        handoff = json.loads(task)
        v = handoff["validation"]
        c = {"control_id": handoff["control_id"]}
        status = v.get("status")
        narrative = (
            f"Deterministic validation found {status} for control {handoff['control_id']} "
            f"(sufficiency {v.get('sufficiency')}). "
            + (f"Gap: {v.get('gap_description')}. " if v.get("gap_description") else "")
            + "Reviewer should confirm the cited evidence reflects current configuration."
        )
        calls = [
            (
                "create_assessment_draft",
                {**c, "narrative": narrative,
                 "cited_evidence_ids": v.get("supporting_evidence_ids") or [],
                 "cited_chunk_ids": [x["chunk_id"] for x in handoff["citable_chunks"][:2]],
                 "agent_assessment": status, "idempotency_key": handoff["idempotency_key"]},
            )
        ]  # fmt: skip
        if status == "NOT_SATISFIED":
            calls.append(
                ("create_remediation_draft",
                 {**c, "steps": ["Close the gaps listed in the assessment draft"],
                  "idempotency_key": handoff["idempotency_key"] + "-rem"})
            )  # fmt: skip
        out = []
        for name, args in calls:
            self.n += 1
            out.append(ToolCallRequest(call_id=f"w{self.n}", name=name, arguments=json.dumps(args)))
        return ModelTurn(tool_calls=out)

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        return ModelTurn(text="Draft written.")

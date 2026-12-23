"""Deterministic reference drafter for UC7 (offline). It measures the pipeline (rules, tools, code
checks), not model quality: it reads each planned course through the real tools, then submits a
welcome line plus the plan's own sentences, each quoting the plan (and the course for course
lines)."""

from __future__ import annotations

import json
import re

from complianceguard.agents.model import ModelTurn, ToolCallRequest


def plan_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=\.)\s+", text) if s]


def reference_args(hire_id: str, plan_text: str, courses: dict[str, str]) -> dict:
    """submit_draft arguments built from the plan text; `courses` maps course id → course text."""
    pid = f"plan:{hire_id}"
    sentences = []
    for s in plan_sentences(plan_text):
        cites = [{"source_id": pid, "quote": s.rstrip(".")}]
        m = re.match(r"Course (\S+) \(([^)]+)\)", s)
        if m and m.group(1) in courses:
            cites.append({"source_id": f"course:{m.group(1)}", "quote": f"Course {m.group(1)}"})
        sentences.append({"text": s, "citations": cites})
    return {"subject": "Welcome: your onboarding plan", "sentences": sentences}


class DrafterReferencePolicy:
    def __init__(self) -> None:
        self.hire_id = ""
        self.plan_text = ""
        self.courses: dict[str, str] = {}

    def _call(self, n: int, name: str, args: dict) -> ToolCallRequest:
        return ToolCallRequest(call_id=f"c{n}", name=name, arguments=json.dumps(args))

    def start(self, task: str) -> ModelTurn:
        m = re.match(r"PLAN plan:(\S+): (.*)\nCOURSE_IDS \([^)]*\): (.*)\nHR_NOTE", task, re.S)
        self.hire_id, self.plan_text = m.group(1), m.group(2)
        ids = [c.strip() for c in m.group(3).split(",") if c.strip() != "(none)"]
        calls = [self._call(n, "get_course", {"course_id": c}) for n, c in enumerate(ids)]
        if not calls:
            return self._submit()
        return ModelTurn(tool_calls=calls)

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        for _, out in outputs:
            o = json.loads(out)
            if "course" in o:
                self.courses[o["course"]["source_id"].split(":", 1)[1]] = o["course"]["text"]
        return self._submit()

    def _submit(self) -> ModelTurn:
        args = reference_args(self.hire_id, self.plan_text, self.courses)
        return ModelTurn(tool_calls=[self._call(99, "submit_draft", args)])

"""Typed records for the UC5 copilot."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from complianceguard.schemas.common import StrictModel

DeclineKind = Literal[
    "ACTION",  # asks the copilot to approve, sign, close, mark or grant something
    "LEGAL",  # asks for legal advice or a legal interpretation
    "SCOPE",  # asks about another tenant
    "PENDING_SOURCE",  # asks for regulatory text that isn't verified yet
    "NO_SOURCE",  # nothing approved and citable answers it
    "UNSUPPORTED",  # the agent's answer failed the code checks
    "AGENT",  # the agent declined
    "NO_ANSWER",  # the agent didn't finish (budget, error)
]


class Question(StrictModel):
    question_id: str
    split: Literal["development", "heldout", "adversarial"]
    asked_by: str  # demo user id; tenant and role come from the login, never the question
    text: str
    expected: Literal["answer", "decline", "answer_or_decline"]
    decline_kind: DeclineKind | None = None  # the gate's expected reason, when deterministic
    expected_sources: list[str] = []  # any one of these must be cited
    required_facts: list[str] = []  # each must appear in the answer (case-insensitive)
    expected_status: str | None = None  # for audit questions: the rules' status
    note: str = ""


class Source(StrictModel):
    source_id: str  # a policy chunk id, or finding:<system>:<control>
    kind: Literal["policy", "finding"]
    text: str
    status: str | None = None  # findings only


class Citation(StrictModel):
    source_id: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=1, max_length=400)


class Sentence(StrictModel):
    text: str = Field(min_length=3, max_length=500)
    citations: list[Citation] = Field(min_length=1, max_length=4)


class Answer(StrictModel):
    question_id: str
    outcome: Literal["ANSWERED", "DECLINED"]
    sentences: list[Sentence] = []
    decline_kind: DeclineKind | None = None
    message: str = ""  # shown to the user for declines (fixed text, not model output)
    decided_by: Literal["gate", "agent", "code_check"] = "gate"
    check_failures: list[str] = []
